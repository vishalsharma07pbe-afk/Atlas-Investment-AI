import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import autonomous_research as research, research_jobs as jobs


class DurableResearchJobsTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        env=patch.dict(os.environ,{"ATLAS_RESEARCH_SNAPSHOT_DB":root.name+"/research.sqlite",
                                   "ATLAS_AUTONOMOUS_RESEARCH_ENABLED":"true"})
        env.start()
        self.addCleanup(env.stop)
        self.connect=research._connect
        self.clock=1800000000.0

    def states(self,definitions,instant=None):
        return {r["job"]:r for r in jobs.status(self.connect,definitions,self.clock if instant is None else instant)["jobs"]}

    def test_stalled_source_does_not_block_equity_scan_or_duplicate_source_work(self):
        definitions = {"COMPANY_EVIDENCE": 0, "SECTION:NSE": 1, "SECTION:BSE": 2}
        first = jobs.claim(self.connect, definitions, self.clock, "RESEARCH")
        scan = jobs.claim(self.connect, definitions, self.clock+1, "LOCAL_SCANS")
        self.assertEqual(first[0], "COMPANY_EVIDENCE")
        self.assertEqual(scan[0], "SECTION:NSE")
        self.assertIsNone(jobs.claim(self.connect, definitions, self.clock+2, "LOCAL_SCANS"))
        self.assertIsNone(jobs.claim(self.connect, definitions, self.clock+2, "RESEARCH"))
        self.assertTrue(jobs.finish(self.connect, *scan, self.clock+3, 900, "PASS_COMPLETED"))
        self.assertEqual(jobs.claim(self.connect, definitions, self.clock+4, "LOCAL_SCANS")[0], "SECTION:BSE")

    def test_slow_private_portfolio_review_does_not_block_public_research(self):
        definitions={"PORTFOLIO_REVIEW":0,"OFFICIAL_AMFI_TER":1,"SECTION:LARGE_CAP":2,"SECTION:NSE":3}
        private=jobs.claim(self.connect,definitions,self.clock,"PRIVATE_REVIEW")
        public=jobs.claim(self.connect,definitions,self.clock+1,"RESEARCH")
        local=jobs.claim(self.connect,definitions,self.clock+2,"LOCAL_SCANS")
        self.assertEqual(private[0],"PORTFOLIO_REVIEW")
        self.assertEqual(public[0],"OFFICIAL_AMFI_TER")
        self.assertEqual(local[0],"SECTION:NSE")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+3,"PRIVATE_REVIEW"))
        self.assertTrue(jobs.finish(self.connect,*public,self.clock+4,900,"PASS_COMPLETED"))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+5,"RESEARCH")[0],"SECTION:LARGE_CAP")

    def test_slow_ai_review_does_not_block_official_sources_or_private_review(self):
        definitions={"INVESTMENT_ANALYST_AI":0,"FUND_AI_REVIEW":1,"INVESTMENT_ANALYST_SOURCES":2,
                     "NSE_FINANCIAL_FILINGS":3,"OFFICIAL_AMFI_TER":4,"PORTFOLIO_REVIEW":5}
        ai=jobs.claim(self.connect,definitions,self.clock,"AI_WORK")
        self.assertEqual(ai[0],"INVESTMENT_ANALYST_AI")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+1,"AI_WORK"))
        source=jobs.claim(self.connect,definitions,self.clock+2,"RESEARCH")
        private=jobs.claim(self.connect,definitions,self.clock+3,"PRIVATE_REVIEW")
        self.assertEqual(source[0],"NSE_FINANCIAL_FILINGS")
        self.assertEqual(private[0],"PORTFOLIO_REVIEW")
        state=self.states(definitions,self.clock+3)
        self.assertEqual(state["INVESTMENT_ANALYST_SOURCES"]["processing_group"],"AI_WORK")
        self.assertEqual(state["NSE_FINANCIAL_FILINGS"]["processing_group"],"RESEARCH")
        self.assertTrue(jobs.finish(self.connect,*source,self.clock+4,900,"PASS_COMPLETED"))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+5,"RESEARCH")[0],"OFFICIAL_AMFI_TER")

    def test_priority_claim_and_persisted_cadence(self):
        definitions={"LOW":20,"HIGH":0}
        job,token=jobs.claim(self.connect,definitions,self.clock)
        self.assertEqual(job,"HIGH")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+1))
        self.assertTrue(jobs.finish(self.connect,job,token,self.clock+2,300,"PASS_COMPLETED"))
        job,token=jobs.claim(self.connect,definitions,self.clock+3)
        self.assertEqual(job,"LOW")
        jobs.finish(self.connect,job,token,self.clock+4,300,"PASS_COMPLETED")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+299))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+302)[0],"HIGH")

    def test_expired_lease_recovery_and_late_finish_rejection(self):
        definitions={"ONLY":1}
        job,old=jobs.claim(self.connect,definitions,self.clock)
        expiry=self.clock+jobs.LEASE_SECONDS
        self.assertEqual(self.states(definitions,expiry)["ONLY"]["status"],"INTERRUPTED")
        new_job,new=jobs.claim(self.connect,definitions,expiry)
        self.assertEqual(new_job,job)
        self.assertNotEqual(old,new)
        self.assertFalse(jobs.finish(self.connect,job,old,expiry,300,"PASS_COMPLETED"))
        self.assertTrue(jobs.finish(self.connect,job,new,expiry+1,300,"PASS_COMPLETED"))
        self.assertEqual(self.states(definitions,expiry+1)["ONLY"]["interrupted_attempts"],1)

    def test_local_scan_restart_recovers_only_orphaned_local_claim(self):
        from pathlib import Path
        path=Path(os.environ["ATLAS_RESEARCH_SNAPSHOT_DB"])
        defs={"SECTION:NSE":1,"SECTION:BSE":2,"COMPANY_EVIDENCE":3}
        with jobs.local_scan_guard(path) as locked:
            if locked is None:self.skipTest("POSIX local scan guard unavailable")
            self.assertTrue(locked)
            job,old=jobs.claim(self.connect,defs,self.clock,"LOCAL_SCANS")
            self.assertEqual(job,"SECTION:NSE")
            provider=jobs.claim(self.connect,defs,self.clock,"RESEARCH")
            with jobs.local_scan_guard(path) as duplicate:
                self.assertFalse(duplicate)
            with patch.object(research,"_execute_job") as execute:
                self.assertFalse(research.run_one_job(900,"LOCAL_SCANS"))
                execute.assert_not_called()
            self.assertEqual(self.states(defs)["SECTION:NSE"]["status"],"RUNNING")
        # Simulate process exit: OS lock is gone, durable claim remains.
        with patch.object(research,"now",return_value=datetime.fromtimestamp(self.clock+10,timezone.utc)), \
             patch.object(research,"_execute_job",return_value="PASS_COMPLETED") as execute:
            self.assertTrue(research.run_one_job(900,"LOCAL_SCANS"))
            execute.assert_called_once_with("SECTION:BSE")
            state=self.states(defs,self.clock+10)
            self.assertEqual(state["SECTION:NSE"]["status"],"INTERRUPTED")
            self.assertEqual(state["SECTION:NSE"]["interrupted_attempts"],1)
            self.assertEqual(state["SECTION:NSE"]["error_code"],"LOCAL_SCAN_OWNER_EXITED")
            self.assertEqual(state["COMPANY_EVIDENCE"]["status"],"RUNNING")
            self.assertFalse(jobs.finish(self.connect,"SECTION:NSE",old,self.clock+10,900,"PASS_COMPLETED"))
            self.assertTrue(research.run_one_job(900,"LOCAL_SCANS"))
            self.assertEqual(execute.call_args.args,("SECTION:NSE",))
        self.assertTrue(jobs.finish(self.connect,*provider,self.clock+11,900,"PASS_COMPLETED"))

    def test_local_scan_guard_does_not_change_failure_backoff(self):
        defs={"SECTION:NSE":1}
        job,token=jobs.claim(self.connect,defs,self.clock,"LOCAL_SCANS")
        jobs.finish(self.connect,job,token,self.clock,900,"FAILED")
        with jobs.local_scan_guard(os.environ["ATLAS_RESEARCH_SNAPSHOT_DB"]) as locked:
            if locked is None:self.skipTest("POSIX local scan guard unavailable")
            self.assertEqual(jobs.recover_local_scan_claims(self.connect,self.clock+1),0)
        state=self.states(defs,self.clock+1)["SECTION:NSE"]
        self.assertEqual(state["status"],"FAILED")
        self.assertEqual(state["consecutive_failures"],1)
        self.assertIsNone(jobs.claim(self.connect,defs,self.clock+59,"LOCAL_SCANS"))

    def test_failure_backoff_and_independent_jobs(self):
        definitions={"A":0,"B":1}
        job,token=jobs.claim(self.connect,definitions,self.clock)
        jobs.finish(self.connect,job,token,self.clock,300,"FAILED")
        failed=self.states(definitions)["A"]
        self.assertEqual(failed["consecutive_failures"],1)
        self.assertEqual(failed["error_code"],"RESEARCH_JOB_FAILED")
        job,token=jobs.claim(self.connect,definitions,self.clock)
        self.assertEqual(job,"B")
        jobs.finish(self.connect,job,token,self.clock,300,"PASS_COMPLETED")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+59))
        job,token=jobs.claim(self.connect,definitions,self.clock+60)
        jobs.finish(self.connect,job,token,self.clock+60,300,"FAILED")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+179))
        job,token=jobs.claim(self.connect,definitions,self.clock+180)
        jobs.finish(self.connect,job,token,self.clock+180,300,"PASS_COMPLETED")
        self.assertEqual(self.states(definitions)["A"]["consecutive_failures"],0)

    def test_amfi_cap_missing_publication_has_bounded_slow_retry(self):
        definitions={"AMFI_EQUITY_CAP":0}
        job,token=jobs.claim(self.connect,definitions,self.clock)
        self.assertTrue(jobs.finish(self.connect,job,token,self.clock,86400,"WAITING_EVIDENCE"))
        self.assertEqual(self.states(definitions)[job]["status"],"WAITING_EVIDENCE")
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+21599))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+21600)[0],job)

    def test_scheduler_dispatch_failure_preserves_other_sections(self):
        def market(exchange):
            if exchange=="NSE":
                raise RuntimeError("private-token-never-persist")
            return {"exchange":exchange}
        with patch.object(research.fund_portfolios,"permitted",return_value=False), \
             patch.object(research.fund_disclosures,"permitted",return_value=False), \
             patch.object(research.research_calendar,"refresh"), \
             patch.object(research.portfolio_thesis,"enabled",return_value=False), \
             patch.object(research,"market_snapshot",side_effect=market), \
             patch.object(research,"fund_snapshot",side_effect=lambda c:{"category":c}), \
             patch.object(research.automatic_institutional,"permitted",return_value=False), \
             patch.object(research.automatic_company_evidence,"permitted",return_value=False), \
             patch.object(research.automatic_news,"permitted",return_value=False), \
             patch.object(research.automatic_ai_review,"enabled",return_value=False), \
             patch.object(research.watch_outcomes,"refresh"), \
             patch.object(research.automatic_strategy_validation,"refresh"), \
             patch.object(research,"now",return_value=datetime.fromtimestamp(self.clock,timezone.utc)):
            for _ in jobs.definitions(research.SECTIONS):
                self.assertTrue(research.run_one_job(300))
            self.assertFalse(research.run_one_job(300))
            snapshot=research.read_snapshot(False)
            self.assertEqual(snapshot["sections"][0]["status"],"FAILED")
            self.assertEqual(snapshot["sections"][1]["status"],"READY")
            state=research.job_status()
            self.assertNotIn("private-token",str(state))
            states={j["job"]:j["status"] for j in state["jobs"]}
            self.assertEqual(states["SECTION:NSE"],"FAILED")
            self.assertEqual(states["SECTION:BSE"],"PASS_COMPLETED")

    def test_dependencies_and_permission_gate_without_network_calls(self):
        with patch.object(research.automatic_company_evidence,"permitted",return_value=True), \
             patch.object(research.automatic_company_evidence,"refresh",return_value="AVAILABLE") as refresh:
            self.assertEqual(research._execute_job("COMPANY_EVIDENCE"),"WAITING_EVIDENCE")
            refresh.assert_not_called()
            research._save("BSE",{"exchange":"BSE"})
            self.assertEqual(research._execute_job("COMPANY_EVIDENCE"),"PASS_COMPLETED")
            refresh.assert_called_once()
        with patch.object(research.automatic_news,"permitted",return_value=False), \
             patch.object(research.automatic_news,"refresh") as refresh:
            self.assertEqual(research._execute_job("COMPANY_NEWS"),"DISABLED_OR_NOT_AUTHORIZED")
            refresh.assert_not_called()

    def test_disabled_scheduler_status_excludes_persisted_states(self):
        with patch.dict(os.environ,{"ATLAS_AUTONOMOUS_RESEARCH_ENABLED":"false"}):
            self.assertEqual(research.job_status(),{"status":"DISABLED","jobs":[]})

    def test_company_waiting_evidence_does_not_accelerate_provider_requests(self):
        definitions={"COMPANY_EVIDENCE":0}
        job,token=jobs.claim(self.connect,definitions,self.clock)
        self.assertTrue(jobs.finish(self.connect,job,token,self.clock,900,"WAITING_EVIDENCE"))
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+899))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+900)[0],job)

    def test_successful_company_acquisition_has_bounded_separate_cadence(self):
        with patch.dict(os.environ,{"ATLAS_COMPANY_RESEARCH_INTERVAL_SECONDS":"300"}):
            self.assertEqual(research.company_success_interval(900),300)
        for invalid in ("0","299","86401","bad"):
            with patch.dict(os.environ,{"ATLAS_COMPANY_RESEARCH_INTERVAL_SECONDS":invalid}):
                self.assertEqual(research.company_success_interval(900),900)
        definitions={"COMPANY_EVIDENCE":0}
        with patch.object(jobs,"definitions",return_value=definitions),patch.object(research,"now",return_value=datetime.fromtimestamp(self.clock,timezone.utc)),patch.dict(os.environ,{"ATLAS_COMPANY_RESEARCH_INTERVAL_SECONDS":"300"}),patch.object(research,"_execute_job",return_value="PASS_COMPLETED"):
            self.assertTrue(research.run_one_job(900))
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+299))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+300)[0],"COMPANY_EVIDENCE")

    def test_fund_company_success_cadence_and_waiting_keep_shared_safety_boundary(self):
        definitions={"FUND_COMPANY_EVIDENCE":0}
        with patch.object(jobs,"definitions",return_value=definitions),patch.object(research,"now",return_value=datetime.fromtimestamp(self.clock,timezone.utc)),patch.dict(os.environ,{"ATLAS_COMPANY_RESEARCH_INTERVAL_SECONDS":"300"}),patch.object(research,"_execute_job",return_value="PASS_COMPLETED"):
            self.assertTrue(research.run_one_job(900))
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+299))
        job,token=jobs.claim(self.connect,definitions,self.clock+300)
        self.assertEqual(job,"FUND_COMPANY_EVIDENCE")
        self.assertTrue(jobs.finish(self.connect,job,token,self.clock+300,900,"WAITING_EVIDENCE"))
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+1199))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+1200)[0],job)

    def test_core_recovery_is_bounded_and_other_jobs_are_not_starved(self):
        definitions={"GLOBAL_FX":0,"SECTION:NSE":10,"INVESTMENT_ANALYST_AI":68,"OFFICIAL_TRI_DOWNLOAD":64}
        observed=[]
        for n in range(4):
            job,token=jobs.claim(self.connect,definitions,self.clock+n)
            observed.append(job)
            self.assertTrue(jobs.finish(self.connect,job,token,self.clock+n,900,"PASS_COMPLETED"))
        self.assertEqual(observed,["SECTION:NSE","OFFICIAL_TRI_DOWNLOAD","GLOBAL_FX","INVESTMENT_ANALYST_AI"])
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+899))

    def test_action_rescan_advances_only_successful_market_scan_with_floor(self):
        definitions={"SECTION:NSE":0,"SECTION:BSE":1,"STRATEGY_REPLAY":2}
        for expected,status in (("SECTION:NSE","PASS_COMPLETED"),("SECTION:BSE","FAILED"),("STRATEGY_REPLAY","PASS_COMPLETED")):
            job,token=jobs.claim(self.connect,definitions,self.clock)
            self.assertEqual(job,expected)
            self.assertTrue(jobs.finish(self.connect,job,token,self.clock,900,status))
        jobs.request_action_rescan(self.connect,["NSE","BSE","STRATEGY_REPLAY"],self.clock+10)
        with closing(self.connect()) as db:
            due={r["job"]:r["next_due"] for r in db.execute("SELECT job,next_due FROM research_job_state")}
        self.assertEqual(due,{"SECTION:NSE":self.clock+120,"SECTION:BSE":self.clock+60,"STRATEGY_REPLAY":self.clock+900})
        jobs.request_action_rescan(self.connect,["NSE"],self.clock+20)
        with closing(self.connect()) as db:
            self.assertEqual(db.execute("SELECT next_due FROM research_job_state WHERE job='SECTION:NSE'").fetchone()[0],self.clock+120)

    def test_replay_waiting_preserves_configured_request_cadence(self):
        definitions={"STRATEGY_REPLAY":0}
        job,token=jobs.claim(self.connect,definitions,self.clock)
        self.assertTrue(jobs.finish(self.connect,job,token,self.clock,900,"WAITING_EVIDENCE"))
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+899))
        self.assertEqual(jobs.claim(self.connect,definitions,self.clock+900)[0],job)

    def test_new_fee_evidence_advances_successful_fund_scan_only(self):
        definitions={"SECTION:LARGE_CAP":0,"SECTION:MID_CAP":1,"OFFICIAL_AMFI_TER":2}
        for expected,status in (("SECTION:LARGE_CAP","PASS_COMPLETED"),("SECTION:MID_CAP","FAILED"),("OFFICIAL_AMFI_TER","PASS_COMPLETED")):
            job,token=jobs.claim(self.connect,definitions,self.clock)
            self.assertEqual(job,expected)
            self.assertTrue(jobs.finish(self.connect,job,token,self.clock,900,status))
        jobs.request_fund_rescan(self.connect,["LARGE_CAP","MID_CAP","OFFICIAL_AMFI_TER"],["LARGE_CAP","MID_CAP"],self.clock+10)
        with closing(self.connect()) as db:
            due={r["job"]:r["next_due"] for r in db.execute("SELECT job,next_due FROM research_job_state")}
        self.assertEqual(due,{"SECTION:LARGE_CAP":self.clock+300,"SECTION:MID_CAP":self.clock+60,"OFFICIAL_AMFI_TER":self.clock+900})

    def test_recovery_demand_prioritizes_only_due_existing_workers_and_expires(self):
        definitions={"COMPANY_EVIDENCE":0,"OFFICIAL_TRI_DOWNLOAD":1,"PORTFOLIO_REVIEW":2}
        jobs.record_recovery(self.connect,definitions,{"status":"CURRENT_REVIEW","recovery":[
            {"job":"OFFICIAL_TRI_DOWNLOAD","affected_candidates":7,"private_input":"must-not-persist"},
            {"job":"PORTFOLIO_REVIEW","affected_candidates":100},
            {"job":"UNAUTHORIZED","affected_candidates":100}]},self.clock)
        state=self.states(definitions)
        self.assertEqual(state["OFFICIAL_TRI_DOWNLOAD"]["recovery_candidate_count"],7)
        self.assertEqual(state["PORTFOLIO_REVIEW"]["recovery_candidate_count"],0)
        first=jobs.claim(self.connect,definitions,self.clock,"RESEARCH")
        self.assertEqual(first[0],"OFFICIAL_TRI_DOWNLOAD")
        self.assertTrue(jobs.finish(self.connect,*first,self.clock,900,"PASS_COMPLETED"))
        second=jobs.claim(self.connect,definitions,self.clock+1,"RESEARCH")
        self.assertEqual(second[0],"COMPANY_EVIDENCE")
        self.assertTrue(jobs.finish(self.connect,*second,self.clock+1,900,"PASS_COMPLETED"))
        self.assertIsNone(jobs.claim(self.connect,definitions,self.clock+899,"RESEARCH"))
        with closing(self.connect()) as db:
            self.assertNotIn("must-not-persist",db.execute("SELECT payload FROM research_recovery_demand").fetchone()[0])
        self.assertEqual(self.states(definitions,self.clock+jobs.RECOVERY_TTL_SECONDS)["OFFICIAL_TRI_DOWNLOAD"]["recovery_candidate_count"],0)

    def test_late_recovery_snapshot_cannot_replace_newer_demand(self):
        definitions={"COMPANY_EVIDENCE":0}
        jobs.record_recovery(self.connect,definitions,{"status":"CURRENT_REVIEW","recovery":[
            {"job":"COMPANY_EVIDENCE","affected_candidates":5}]},self.clock)
        jobs.record_recovery(self.connect,definitions,{"status":"UNAVAILABLE"},self.clock-1)
        self.assertEqual(self.states(definitions)["COMPANY_EVIDENCE"]["recovery_candidate_count"],5)
        jobs.record_recovery(self.connect,definitions,{"status":"UNAVAILABLE"},self.clock+1)
        self.assertEqual(self.states(definitions,self.clock+1)["COMPANY_EVIDENCE"]["recovery_candidate_count"],0)
