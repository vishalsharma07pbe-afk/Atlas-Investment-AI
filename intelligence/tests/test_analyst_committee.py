import unittest
from app import analyst_committee as c
from app import investment_analyst as a
from datetime import date
class CommitteeTest(unittest.TestCase):
    def test_scheduled_local_reviewer_uses_exact_reason_choices_on_same_packet(self):
        from datetime import datetime,timezone
        import json,sqlite3,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from app import ai_failover
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28","funds":[],
                "stocks":[{"isin":"INE002A01018","tier":"TECHNICAL_LEAD","qualified":False,"as_of":"2026-11-27"}]}
        now=datetime(2026,11,28,5,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.ai,"providers",return_value=["OLLAMA"]),\
             patch.object(ai_failover,"_order",return_value=["OLLAMA"]),patch.object(ai_failover,"_enabled",return_value=True),\
             patch.object(ai_failover.ai_budgets,"reserve",return_value=True) as reserve:
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            def generate(provider,prompt,schema,name):
                self.assertEqual((provider,name),("OLLAMA","atlas_local_committee_selection"))
                self.assertIn('"identity":"INE002A01018"',prompt)
                self.assertEqual(schema["properties"]["choices"]["items"]["enum"],["S1:LIMITED_EVIDENCE"])
                return json.dumps({"choices":["S1:LIMITED_EVIDENCE"]})
            with patch.object(ai_failover,"_generate",side_effect=generate):
                self.assertTrue(c.refresh(report,connect,now))
                self.assertEqual(c.attach(report,connect,now)["committee"]["reviewed_provider_ids"],["OLLAMA"])
            reserve.assert_called_once_with("OLLAMA")
            with patch.object(ai_failover,"_generate",return_value='{"choices":["S1:JOINT_SCREEN"]}'):
                result=ai_failover.local_committee_selection("Review evidence",{"S1:LIMITED_EVIDENCE":{}})
            self.assertEqual(result["attempts"][0]["reason"],"UNSUPPORTED_CITATION")

    def test_model_change_invalidates_cached_committee_identity(self):
        import os
        from unittest.mock import patch
        evidence={"S1":{"tier":"TECHNICAL_LEAD"}}
        providers=["GROQ"]
        with patch.dict(os.environ,{"ATLAS_GROQ_MODEL":"first-model"}):
            first=c.key(evidence,providers,"2026-12-10")
            self.assertEqual(first,c.key(evidence,providers,"2026-12-10"))
        with patch.dict(os.environ,{"ATLAS_GROQ_MODEL":"second-model"}):
            self.assertNotEqual(first,c.key(evidence,providers,"2026-12-10"))

    def test_model_cannot_invent_evidence_or_promote_adverse_fund(self):
        e={"S1":{"tier":"ADJUSTED_JOINT","allowed_reasons":["JOINT_SCREEN","LIMITED_EVIDENCE"]},
           "F1":{"tier":"DRIVER_REVIEW","allowed_reasons":["HISTORICAL_PEERS","DRIVER_RISK"]}}
        import json
        def row(k,decision,reason):
            return {"statement":json.dumps({"candidate":k,"decision":decision,"reason":reason}),"evidence_ids":[k]}
        r=c.validate({"findings":[row("S1","PRIORITIZE_REVIEW","JOINT_SCREEN"),row("F1","PRIORITIZE_REVIEW","HISTORICAL_PEERS"),row("S2","PRIORITIZE_REVIEW","JOINT_SCREEN")]},e)
        self.assertEqual(set(r),{"S1"})
        self.assertEqual(c.validate({"findings":[row("S1","PRIORITIZE_REVIEW","POSITIVE_SCENARIO")]},e),{})
        self.assertEqual(c.validate({"findings":[row("S1","PRIORITIZE_REVIEW","JOINT_SCREEN"),row("S1","DEFER_REVIEW","LIMITED_EVIDENCE")]},e),{})
    def test_fund_growth_is_original_weight_scenario_not_nav_forecast(self):
        d={"quarter":"2026-09-30","experimental_forward":{"status":"UNCALIBRATED_PERSISTENCE_EXPERIMENT","qualified":False,
          "observed_quarter":"2026-09-30","target_quarter":"2026-12-31","covered_weight_percent":80,
          "positive_joint_growth_weight_percent":65,"covered_subset_revenue_persistence_percent":10,"covered_subset_profit_persistence_percent":15}}
        v=a.fund_growth(d,date(2026,11,28))
        self.assertEqual(v["coverage_percent"],80)
        self.assertEqual(v["profit_yoy_percent"],15)
        self.assertIsNone(a.fund_growth(d,date(2027,1,1)))

    def test_scheduler_cache_disagreement_and_permission_revocation(self):
        import tempfile,sqlite3,json
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from pathlib import Path
        now=datetime(2026,11,28,5,tzinfo=timezone.utc)
        def report():
            return {"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28","stocks":[{"isin":"INE002A01018","tier":"ADJUSTED_JOINT",
              "as_of":"2026-11-27","qualified":False,"score":80,"risk":"MEDIUM","action":"RESEARCH_FOR_ENTRY",
              "observed_facts":{"earnings_growth_percent":20,"reported_pe":15,"reported_sector_pe":20,"private_balance":987654321}}],
              "funds":[],"private_notes":"do not transmit"}
        with tempfile.TemporaryDirectory() as tmp:
            def connect():
                return sqlite3.connect(Path(tmp)/"cache.sqlite")
            calls=[]
            def run(prompt,ids,providers):
                p=providers[0];calls.append(p)
                self.assertNotIn("987654321",prompt)
                self.assertNotIn("do not transmit",prompt)
                self.assertIn("GROWTH_AND_VALUATION",prompt)
                self.assertIn('"GROWTH_AND_VALUATION":"PRIORITIZE_REVIEW"',prompt)
                v={"candidate":"S1","decision":"PRIORITIZE_REVIEW" if p=="OLLAMA" else "DEFER_REVIEW",
                   "reason":"GROWTH_AND_VALUATION" if p=="OLLAMA" else "LIMITED_EVIDENCE"}
                return {"status":"MODEL_GROUNDED","provider":p,"response":{"findings":[{"statement":json.dumps(v),"evidence_ids":["S1"]}]}}
            with patch.object(c.ai,"providers",return_value=["OLLAMA","GEMINI"]):
                self.assertTrue(c.refresh(report(),connect,now,run))
                self.assertFalse(c.refresh(report(),connect,now+timedelta(minutes=15),run))
                self.assertEqual(calls,["GEMINI","OLLAMA"])
                r=c.attach(report(),connect,now+timedelta(minutes=16))
                self.assertEqual(r["stocks"][0]["action"],"WATCH_FOR_CONFIRMATION")
                self.assertEqual(r["stocks"][0]["ai_review"]["state"],"DISAGREEMENT")
                self.assertFalse(r["stocks"][0]["qualified"])
                changed=report();changed["stocks"][0]["observed_facts"]["earnings_growth_percent"]=21
                self.assertEqual(c.attach(changed,connect,now+timedelta(minutes=17))["committee"]["reviewed_providers"],0)
                self.assertEqual(c.attach(report(),connect,now+timedelta(days=2))["committee"]["reviewed_providers"],0)
            with patch.object(c.ai,"providers",return_value=[]):
                self.assertEqual(c.attach(report(),connect,now+timedelta(minutes=17))["committee"]["reviewed_providers"],0)

    def test_new_fund_cost_conflict_blocks_positive_model_decision(self):
        import json
        report={"status":"RESEARCH_AVAILABLE","stocks":[],"funds":[{"category":"MID_CAP","items":[
            {"identifier":"123456","qualified":False,"tier":"DRIVER_SUPPORTED","nav_date":"2026-11-27",
             "fund_evidence":{"ter_status":"CONFLICTING_SAME_DATE_TER","reported_metadata":{"fund_managers":"private test text"}}}]}]}
        e=c.pack(report);key="MID_CAP1"
        self.assertIn("CONFLICTING_TER",e[key]["allowed_reasons"])
        self.assertNotIn("private test text",json.dumps(e))
        def row(decision,reason):
            return {"statement":json.dumps({"candidate":key,"decision":decision,"reason":reason}),"evidence_ids":[key]}
        self.assertEqual(c.validate({"findings":[row("PRIORITIZE_REVIEW","GROWTH_DRIVERS")]},e),{})
        self.assertEqual(c.validate({"findings":[row("DEFER_REVIEW","CONFLICTING_TER")]},e)[key]["reason"],"CONFLICTING_TER")

    def test_four_reviewers_share_one_snapshot_and_retry_only_missing(self):
        import tempfile,sqlite3,json
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from pathlib import Path
        instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
            "stocks":[{"isin":"INE002A01018","tier":"ADJUSTED_JOINT","qualified":False,
                "as_of":"2026-11-27","score":80}],"funds":[]}
        providers=["CHATGPT_PLAN","GEMINI","OLLAMA","GROQ"]
        calls=[]
        def runner(prompt,ids,providers):
            p=providers[0];calls.append(p)
            if p=="GROQ" and calls.count(p)==1:
                return {"status":"MODEL_UNAVAILABLE","attempts":[{"provider":p,"status":"FAILED","reason":"RATE_LIMITED"}]}
            return {"status":"MODEL_GROUNDED","provider":p,"response":{"findings":[
                {"statement":json.dumps({"candidate":"S1","decision":"DEFER_REVIEW","reason":"LIMITED_EVIDENCE"}),"evidence_ids":["S1"]}]}}
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.ai,"providers",return_value=providers):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertTrue(c.refresh(report,connect,instant,runner))
            self.assertEqual(calls,providers)
            summary=c.attach(report,connect,instant)["committee"]
            self.assertEqual(summary["reviewed_providers"],3)
            self.assertEqual(summary["provider_diagnostics"]["GROQ"],"RATE_LIMITED")
            self.assertFalse(c.refresh(report,connect,instant+timedelta(minutes=15),runner))
            self.assertTrue(c.refresh(report,connect,instant+timedelta(hours=6),runner))
            self.assertEqual(calls,providers+["GROQ"])
            summary=c.attach(report,connect,instant+timedelta(hours=6))["committee"]
            self.assertEqual(summary["reviewed_providers"],4)
            self.assertEqual(summary["provider_diagnostics"]["GROQ"],"REVIEW_VALIDATED")

    def test_budget_blocked_committee_retries_only_when_budget_reopens(self):
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        instant=datetime(2026,12,10,23,45,tzinfo=timezone.utc)
        previous={"attempted":["GEMINI","GROQ"],"provider_diagnostics":{
            "GEMINI":"BUDGET_EXHAUSTED","GROQ":"REVIEW_VALIDATED"},
            "decisions":{"GROQ":{"S1":{}}},"packet_candidates":1}
        usage={"cooldown_until":None,"minute_used":0,"rpm_limit":2,
               "day_used":30,"rpd_limit":30}
        with patch.object(c.ai.ai_failover.ai_budgets,"usage",return_value=usage) as budget:
            self.assertEqual(c.ai._committee_retry(previous,instant.isoformat(),
                instant+timedelta(minutes=29)),[])
            budget.assert_not_called()
            self.assertEqual(c.ai._committee_retry(previous,instant.isoformat(),
                instant+timedelta(minutes=30)),[])
            usage["day_used"]=0
            self.assertEqual(c.ai._committee_retry(previous,instant.isoformat(),
                instant+timedelta(minutes=45)),["GEMINI"])
            usage["cooldown_until"]="2026-12-11T01:00:00Z"
            self.assertEqual(c.ai._committee_retry(previous,instant.isoformat(),
                instant+timedelta(minutes=46)),[])

    def test_transient_committee_failure_retries_only_missing_member(self):
        import tempfile,sqlite3,json
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from pathlib import Path
        instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
            "stocks":[{"isin":"INE002A01018","tier":"ADJUSTED_JOINT","qualified":False,
                "as_of":"2026-11-27","score":80}],"funds":[]}
        calls=[]
        def runner(prompt,ids,providers):
            p=providers[0];calls.append(p)
            if p in ("OLLAMA","GROQ") and calls.count(p)==1:
                reason="PROVIDER_TIMEOUT" if p=="OLLAMA" else "RATE_LIMITED"
                return {"status":"MODEL_UNAVAILABLE","attempts":[{"provider":p,"status":"FAILED","reason":reason}]}
            return {"status":"MODEL_GROUNDED","provider":p,"response":{"findings":[
                {"statement":json.dumps({"candidate":"S1","decision":"DEFER_REVIEW","reason":"LIMITED_EVIDENCE"}),"evidence_ids":["S1"]}]}}
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.ai,"providers",return_value=["GEMINI","OLLAMA","GROQ"]):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertTrue(c.refresh(report,connect,instant,runner))
            self.assertFalse(c.refresh(report,connect,instant+timedelta(minutes=29),runner))
            self.assertTrue(c.refresh(report,connect,instant+timedelta(minutes=30),runner))
            self.assertEqual(calls,["GEMINI","OLLAMA","GROQ","OLLAMA"])
            self.assertEqual(c.attach(report,connect,instant+timedelta(minutes=30))["committee"]["reviewed_providers"],2)
            self.assertFalse(c.refresh(report,connect,instant+timedelta(hours=5,minutes=59),runner))
            self.assertTrue(c.refresh(report,connect,instant+timedelta(hours=6),runner))
            self.assertEqual(calls,["GEMINI","OLLAMA","GROQ","OLLAMA","GROQ"])

    def test_authorized_website_tri_is_in_committee_evidence(self):
        report={"status":"RESEARCH_AVAILABLE","stocks":[],"funds":[{"category":"SMALL_CAP","items":[
            {"identifier":"123456","tier":"HISTORICAL_ONLY","qualified":False,
             "fund_evidence":{"benchmark_context":{"basis":"MATCHED_AUTHORIZED_WEBSITE_TRI","three_year_difference_pp":-3}}}]}]}
        item=c.pack(report)["SMALL_CAP1"]
        self.assertEqual(item["facts"]["matched_tri_difference_pp"],-3)
        self.assertIn("BENCHMARK_LAG",item["allowed_reasons"])

    def test_parallel_committee_one_request_per_distinct_provider(self):
        import tempfile,sqlite3,json
        from datetime import datetime,timezone
        from pathlib import Path
        from unittest.mock import patch
        from threading import Barrier
        instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28",
            "stocks":[{"isin":"INE002A01018","tier":"ADJUSTED_JOINT","qualified":False,"as_of":"2026-11-27","score":80}],"funds":[]}
        providers=["CHATGPT_PLAN","GEMINI","OLLAMA","GROQ"]
        barrier=Barrier(4);calls=[]
        def runner(prompt,ids,providers):
            p=providers[0];calls.append(p);barrier.wait(timeout=5)
            return {"status":"MODEL_GROUNDED","provider":p,"response":{"findings":[{"statement":json.dumps({"candidate":"S1","decision":"DEFER_REVIEW","reason":"LIMITED_EVIDENCE"}),"evidence_ids":["S1"]}]}}
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.ai,"providers",return_value=providers):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertTrue(c.refresh(report,connect,instant,runner,parallel=True))
            self.assertCountEqual(calls,providers)
            self.assertEqual(c.attach(report,connect,instant)["committee"]["reviewed_providers"],4)

    def test_same_exact_selected_identities_are_order_independent(self):
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28","stocks":[{"isin":"INE002A01018","tier":"ADJUSTED_JOINT","qualified":False,"score":80},{"isin":"INE009A01021","tier":"ADJUSTED_JOINT","qualified":False,"score":70}],"funds":[]}
        first=c.pack(report)
        report["stocks"].reverse()
        self.assertEqual(first,c.pack(report))
        report["stocks"][0]["score"]=71
        self.assertNotEqual(first,c.pack(report))

    def test_provider_success_is_not_full_candidate_coverage(self):
        import tempfile,sqlite3,json
        from datetime import datetime,timezone
        from unittest.mock import patch
        from pathlib import Path
        instant=datetime(2026,11,28,5,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-11-28","funds":[],
            "stocks":[{"isin":isin,"tier":"ADJUSTED_JOINT","qualified":False,"as_of":"2026-11-27"}
                      for isin in ("INE002A01018","INE009A01021")]}
        def runner(prompt,ids,providers):
            return {"status":"MODEL_GROUNDED","provider":providers[0],"response":{"findings":[
                {"statement":json.dumps({"candidate":"S1","decision":"DEFER_REVIEW","reason":"LIMITED_EVIDENCE"}),"evidence_ids":["S1"]}]}}
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.ai,"providers",return_value=["GEMINI","OLLAMA"]):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertTrue(c.refresh(report,connect,instant,runner))
            summary=c.attach(report,connect,instant)["committee"]
            self.assertEqual(summary["reviewed_providers"],2)
            self.assertEqual(summary["coverage"]["packet_candidates"],2)
            self.assertEqual(summary["coverage"]["all_configured_review_candidates"],1)
            self.assertEqual(summary["coverage"]["local_risk_review_candidates"],1)
            self.assertEqual(summary["coverage"]["deferred_candidates"],1)
            self.assertEqual(len(summary["evidence_packet_sha256"]),64)

    def test_full_fifteen_candidate_packet_and_partial_member_recovery(self):
        import tempfile,sqlite3
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from pathlib import Path
        instant=datetime(2026,12,9,5,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-12-09",
            "stocks":[{"isin":"INE"+str(i).zfill(9),"tier":"TECHNICAL_LEAD",
                       "qualified":False,"as_of":"2026-12-08"} for i in range(1,7)],
            "funds":[{"category":cat,"items":[{"identifier":str(123450+3*j+i),
                "tier":"HISTORICAL_ONLY","qualified":False,"nav_date":"2026-12-08"}
                for i in range(3)]} for j,cat in enumerate(("LARGE_CAP","MID_CAP","SMALL_CAP"))]}
        providers=["CHATGPT_PLAN","GEMINI","OLLAMA","GROQ"]
        calls=[]
        def runner(prompt,ids,providers):
            p=providers[0];calls.append((p,len(ids)))
            chosen=ids[:4] if p=="CHATGPT_PLAN" and len(ids)==15 else ids
            return {"status":"MODEL_GROUNDED","provider":p,"response":{"decisions":[
                {"candidate":k,"evidence_id":k,"decision":"DEFER_REVIEW",
                 "reason":"LIMITED_EVIDENCE"} for k in chosen]}}
        with tempfile.TemporaryDirectory() as tmp,patch.object(c.ai,"providers",return_value=providers):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertEqual(len(c.pack(report)),15)
            self.assertTrue(c.refresh(report,connect,instant,runner))
            self.assertEqual(calls,[(p,15) for p in providers])
            summary=c.attach(report,connect,instant)["committee"]
            self.assertEqual(summary["coverage"]["all_configured_review_candidates"],4)
            self.assertEqual(summary["provider_diagnostics"]["CHATGPT_PLAN"],"REVIEW_PARTIAL")
            self.assertFalse(c.refresh(report,connect,instant+timedelta(minutes=15),runner))
            self.assertTrue(c.refresh(report,connect,instant+timedelta(hours=6),runner))
            self.assertEqual(calls[-1],("CHATGPT_PLAN",11))
            self.assertEqual(len(calls),5)
            summary=c.attach(report,connect,instant+timedelta(hours=6))["committee"]
            self.assertEqual(summary["coverage"]["all_configured_review_candidates"],15)
            self.assertEqual(summary["coverage"]["local_risk_review_candidates"],15)
            self.assertEqual(summary["coverage"]["provider_candidate_counts"],{p:15 for p in providers})
            self.assertFalse(c.refresh(report,connect,instant+timedelta(hours=7),runner))

    def test_oversized_packet_recovers_in_bounded_missing_subsets(self):
        import tempfile, sqlite3
        from datetime import datetime, timezone, timedelta
        from pathlib import Path
        from unittest.mock import patch
        instant=datetime(2026,12,9,5,tzinfo=timezone.utc)
        report={"status":"RESEARCH_AVAILABLE","research_date":"2026-12-09",
                "stocks":[],"funds":[]}
        evidence={f"S{i}":{"identity":f"INE{i:09d}","group":"EQUITY",
                  "tier":"TECHNICAL_LEAD","allowed_reasons":["LIMITED_EVIDENCE"],
                  "facts":{"fixture_padding":"x"*4000}} for i in range(1,5)}
        calls=[]
        def runner(prompt,ids,providers):
            self.assertLessEqual(len(prompt),12000)
            self.assertEqual(providers,["GEMINI"])
            calls.append(list(ids))
            return {"status":"MODEL_GROUNDED","provider":"GEMINI","response":{
                "decisions":[{"candidate":k,"evidence_id":k,
                              "decision":"DEFER_REVIEW","reason":"LIMITED_EVIDENCE"} for k in ids]}}
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(c,"pack",return_value=evidence), \
             patch.object(c.ai,"providers",return_value=["GEMINI"]):
            def connect():return sqlite3.connect(Path(tmp)/"cache.sqlite")
            self.assertTrue(c.refresh(report,connect,instant,runner))
            first=c.attach(report,connect,instant)["committee"]
            self.assertEqual(first["provider_diagnostics"]["GEMINI"],"REVIEW_PARTIAL")
            self.assertLess(first["coverage"]["reviewed_candidates"],4)
            self.assertTrue(c.refresh(report,connect,instant+timedelta(hours=6),runner))
            final=c.attach(report,connect,instant+timedelta(hours=6))["committee"]
            self.assertEqual(final["coverage"]["all_configured_review_candidates"],4)
            self.assertEqual(final["provider_diagnostics"]["GEMINI"],"REVIEW_VALIDATED")
            self.assertEqual(len(calls),2)
            self.assertFalse(set(calls[0]) & set(calls[1]))
            self.assertEqual(set(calls[0]+calls[1]),set(evidence))
