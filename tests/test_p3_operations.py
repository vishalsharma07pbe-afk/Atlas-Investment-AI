import hashlib
import importlib.util
import io
import json
import sqlite3
import os
import subprocess
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


smoke = load("p3_smoke", "scripts/p3_smoke.py")
acceptance = load("local_research_acceptance", "scripts/local_research_acceptance.py")
verify_backup = load("verify_backup", "scripts/verify-production-backup.py")
ops_snapshot = load("ops_snapshot", "intelligence/app/ops_snapshot.py")
recovery = load("ci_recovery_drill", "scripts/ci_recovery_drill.py")


class P3SmokeTests(unittest.TestCase):
    def test_production_intelligence_route_requires_application_session(self):
        nginx = (ROOT / "frontend/trading-dashboard/nginx.production.conf").read_text(
            encoding="utf-8")
        self.assertIn("location /intelligence/ {\n    auth_request /_atlas_auth;", nginx)
        self.assertIn("location = /_atlas_auth {", nginx)
        self.assertIn("proxy_pass http://backend:8080/api/v1/auth/me;", nginx)

    def test_production_gateway_preserves_security_headers_and_strips_service_token(self):
        nginx=(ROOT/"frontend/trading-dashboard/nginx.production.conf").read_text(encoding="utf-8")
        for location in ("location /api/v1/live/ {","location /assets/ {","location / {"):
            block=nginx.split(location,1)[1].split("}",1)[0]
            for header in ("X-Content-Type-Options","X-Frame-Options","Referrer-Policy","Permissions-Policy","Content-Security-Policy"):
                self.assertIn("add_header "+header+" ",block)
        for location in ("location /api/v1/live/ {","location /api/ {","location /intelligence/ {","location = /_atlas_auth {"):
            block=nginx.split(location,1)[1].split("}",1)[0]
            self.assertIn('proxy_set_header X-Atlas-Service-Token "";',block)

    def test_remote_target_requires_explicit_operator_consent(self):
        with self.assertRaisesRegex(ValueError, "REMOTE_TARGET"):
            smoke.validate_base_url("https://example.com")
        self.assertEqual(smoke.validate_base_url("https://example.com", True),
                         "https://example.com")

    def test_load_thresholds_pass_and_fail(self):
        with patch.object(smoke, "request_once", return_value=(True, 12.0, 200)):
            result = smoke.run("http://localhost:8088", 10, 2, 1, 50, 0)
        self.assertEqual(result["status"], "PASS")
        with patch.object(smoke, "request_once", return_value=(False, 80.0, 503)):
            result = smoke.run("http://localhost:8088", 5, 1, 1, 50, 1)
        self.assertEqual(result["status"], "FAIL")


class LocalAcceptanceTests(unittest.TestCase):
    def test_tri_release_gate_requires_exact_scheme_mandate(self):
        benchmark = {"basis":"MATCHED_AUTHORIZED_WEBSITE_TRI", "benchmark_scope":"CATEGORY_PROXY_NOT_FUND_MANDATE"}
        row = {"identifier":"123456", "isin_growth":"INF179K01BB2", "nav_date":"2026-11-27",
               "fund_evidence":{"benchmark_context":benchmark}}
        overview = {"investment_analyst":{"funds":[{"category":"LARGE_CAP","items":[row]}]}}
        self.assertEqual(acceptance.advanced_engine_acceptance(overview,{})["fund_matched_tri_counts"]["LARGE_CAP"],0)
        benchmark.update(basis="MATCHED_MANDATE_TRI", benchmark_scope="MANDATE_EFFECTIVE_HISTORY",
                         mandate_scheme_code=row["identifier"], mandate_isin=row["isin_growth"],
                         mandate_series_id="a"*64, mandate_segments=[{"through_close":row["nav_date"]}])
        self.assertEqual(acceptance.advanced_engine_acceptance(overview,{})["fund_matched_tri_counts"]["LARGE_CAP"],1)
        benchmark["mandate_isin"]="INF179K01ZZ2"
        self.assertEqual(acceptance.advanced_engine_acceptance(overview,{})["fund_matched_tri_counts"]["LARGE_CAP"],0)

    def fixture(self):
        readiness = {"automatic_research_enabled": True, "actionable_recommendations_enabled": False,
                     "provider_mode": "UPSTOX", "blockers": [], "live_market_data_connected": False,
                     "backend_evidence": [{"code": c, "status": "RECENT_LOCAL_EVIDENCE", "records": 1}
                                          for c in acceptance.SOURCES]}
        overview = {"enabled": True, "scope": "PUBLIC_MARKET_RESEARCH_ONLY", "sections": [
            {"section": key, "status": "READY", "result": {"eligible_count": 1} if key in ("NSE","BSE")
             else {"historical_coverage": {"status": "HISTORICAL_WATCH_ONLY", "items": [{"private": "never-printed"}]}}}
            for key in sorted(acceptance.SECTIONS)]}
        review = {"holding_count": 1, "holdings": [{"symbol": "PRIVATE_MARKER"}],
                  "diversification": {}, "opportunity_context": {"status": "NO_CURRENT_WATCH_EVIDENCE",
                  "equities": [], "funds": [], "held_excluded_count": 0}}
        return readiness, overview, review

    def test_stored_data_and_live_status_are_independent(self):
        r, o, p = self.fixture()
        result = acceptance.assess(r, o, p)
        self.assertEqual(result["runtime"], "PASS")
        self.assertEqual(result["stored_provider_evidence"], "PASS")
        self.assertEqual(result["live_feed"], "NOT_OBSERVED")
        self.assertNotIn("PRIVATE_MARKER", str(result))
        self.assertNotIn("never-printed", str(result))

    def test_portfolio_acceptance_validates_owner_local_watch_projection(self):
        r,o,p=self.fixture()
        ctx=p["opportunity_context"]
        ctx.update(status="WATCH_CONTEXT_AVAILABLE",funds=[{"evidence_type":"HISTORICAL_WATCH_ONLY","name":"PRIVATE_MARKER"}])
        result=acceptance.assess(r,o,p)
        self.assertEqual(result["checks"]["portfolio_review_contract"],"PASS")
        self.assertNotIn("PRIVATE_MARKER",str(result))
        ctx["funds"][0]["evidence_type"]="RECOMMENDATION"
        self.assertEqual(acceptance.assess(r,o,p)["checks"]["portfolio_review_contract"],"BLOCKED")
        ctx.update(funds=[],status="WATCH_CONTEXT_AVAILABLE")
        self.assertEqual(acceptance.assess(r,o,p)["checks"]["portfolio_review_contract"],"BLOCKED")
        ctx.update(status="NO_NEW_EXACT_IDENTITY_WATCHES",held_excluded_count=1)
        self.assertEqual(acceptance.assess(r,o,p)["checks"]["portfolio_review_contract"],"PASS")
        for invalid in ("WATCH_EVIDENCE_AVAILABLE","UNAVAILABLE","UNKNOWN"):
            ctx["status"]=invalid
            self.assertEqual(acceptance.assess(r,o,p)["checks"]["portfolio_review_contract"],"BLOCKED")
        ctx.update(status="DISABLED",held_excluded_count=-1)
        self.assertEqual(acceptance.assess(r,o,p)["checks"]["portfolio_review_contract"],"BLOCKED")

    def test_qualification_audit_counts_only_fixed_public_evidence_labels(self):
        r,o,p,n=self.workflow_fixture()
        nse=next(x for x in o["sections"] if x["section"]=="NSE")["result"]
        item={"id":1,"exchange":"NSE","isin":"INE009A01021","symbol":"PRIVATE_MARKER",
              "stock_qualification":{"gates":[{"domain":"FUNDAMENTALS","status":"PARTIAL_CONTEXT"},
                  {"domain":"VALUATION","status":"PRIVATE_MARKER"}]}}
        nse["horizons"]["SWING"]["candidates"]=[item,item]
        fund=next(x for x in o["sections"] if x["section"]=="LARGE_CAP")["result"]
        fund["qualification_counts"]={"evaluated_count":1,"top_eligible_count":0,"growth_eligible_count":0,
            "top_missing_gate_counts":{"EXPENSE_RATIO":1,"UNKNOWN_GATE":1},
            "growth_missing_gate_counts":{"OFFICIAL_RISKOMETER":1}}
        result=acceptance.qualification_audit(o)
        swing=result["stocks"]["SWING"]
        self.assertEqual(swing["domain_counts"]["FUNDAMENTALS"]["PARTIAL_CONTEXT"],1)
        self.assertEqual(swing["domain_counts"]["VALUATION"]["UNKNOWN"],1)
        self.assertIsNone(swing["prospective_observed_outcomes"])
        self.assertEqual(result["funds"]["LARGE_CAP"]["top_missing_gate_counts"],{"EXPENSE_RATIO":1,"UNKNOWN_GATE":1})
        self.assertEqual(result["funds"]["LARGE_CAP"]["growth_missing_gate_counts"],{"OFFICIAL_RISKOMETER":1})
        self.assertIsNone(result["funds"]["SMALL_CAP"]["evaluated_count"])
        self.assertNotIn("PRIVATE_MARKER",str(result))
        self.assertNotIn("INE009A01021",str(result))
        fund["qualification_counts"]["top_missing_gate_counts"]["PRIVATE_MARKER"]=1
        self.assertIsNone(acceptance.qualification_audit(o)["funds"]["LARGE_CAP"]["top_missing_gate_counts"])

    def test_empty_and_stale_sources_cannot_pass(self):
        r, o, p = self.fixture()
        r["backend_evidence"][0]["records"] = 0
        o["sections"][0]["status"] = "STALE"
        self.assertEqual(acceptance.assess(r, o, p)["runtime"], "BLOCKED")
        self.assertEqual(acceptance.assess(r, o, p)["stored_provider_evidence"], "BLOCKED")

    def workflow_fixture(self):
        r,o,p=self.fixture()
        r["research_jobs"]={"status":"PERSISTED_LOCAL_JOB_LEDGER","jobs":[{"job":"PUBLIC_RESEARCH_ALERTS","status":"PENDING"}]}
        for row in o["sections"]:
            if row["section"] in ("NSE","BSE"):
                row["result"]["horizons"]={h:{"candidates":[]} for h in acceptance.DAILY_HORIZONS}
            else:
                row["result"].update(top_performers=[],growth_outlook=[])
        reports={h:{"selection":{"watch_refs":[]},"qualified_count":0,"recommendations":[]} for h in acceptance.DAILY_HORIZONS}
        reports["INTRADAY"]={"status":"SEPARATE_INTRADAY_WORKFLOW"}
        o["stock_qualification"]={"horizons":reports}
        o["daily_briefing"]={"status":"CURRENT_SECTIONS","ready_sections":len(acceptance.SECTIONS),"total_sections":len(acceptance.SECTIONS),
            "pending_sections":[],"funds":{"ready_categories":len(acceptance.SECTIONS)-2},
            "decision_context":{"review_company_count":0,"review_companies":[],
                "horizons":{h:{"selected_watches":[],"qualified_count":0} for h in acceptance.DAILY_HORIZONS}}}
        p["portfolio_level_risk"]={"attention":[]}
        n={"ids":[],"revision_keys":[],"total":0,"research_history_status":"AVAILABLE","live_feed_connected":False}
        return r,o,p,n

    def test_current_workflow_contract_does_not_certify_investments(self):
        r,o,p,n=self.workflow_fixture()
        result=acceptance.assess_workflows(r,o,p,n)
        self.assertEqual(result["workflow_runtime"],"PASS")
        self.assertEqual(result["investment_qualification"],"NOT_CERTIFIED")
        self.assertNotIn("PRIVATE_MARKER",str(result))
        n["research_history_status"]="UNAVAILABLE"
        self.assertEqual(acceptance.assess_workflows(r,o,p,n)["workflow_runtime"],"BLOCKED")

    def test_canonical_report_identity_mismatch_and_duplicate_revisions_block(self):
        r,o,p,n=self.workflow_fixture()
        ref={"exchange":"NSE","id":1,"isin":"INE009A01021"}
        selected=o["stock_qualification"]["horizons"]["SWING"]["selection"]["watch_refs"]
        selected.append(ref)
        row={**ref,"as_of":"2026-11-25","stock_qualification":{"status":"WITHHELD_EVIDENCE_GAPS","blockers":["SOURCE_REQUIRED"]}}
        next(x for x in o["sections"] if x["section"]=="NSE")["result"]["horizons"]["SWING"]["candidates"].append(row)
        displayed=o["daily_briefing"]["decision_context"]["horizons"]["SWING"]["selected_watches"]
        displayed.append({**ref,"as_of":row["as_of"]})
        self.assertEqual(acceptance.assess_workflows(r,o,p,n)["workflow_runtime"],"PASS")
        displayed[0]["exchange"]="BSE"
        self.assertEqual(acceptance.assess_workflows(r,o,p,n)["checks"]["canonical_stock_report_contract"],"BLOCKED")
        n.update(ids=["a","b"],revision_keys=["same","same"],total=2)
        self.assertEqual(acceptance.assess_workflows(r,o,p,n)["checks"]["notification_summary_contract"],"BLOCKED")

    def test_final_contracts_separate_observation_from_product_acceptance(self):
        intraday={"status":"NOT_AUTHORIZED","examined":0,"eligible":0,"open_exchanges":[],"candidates":[],"warnings":[],"qualification":{"status":"AWAITING_RESEARCH","reviewed_count":0,"review_required_count":0,"qualified_count":None,"unidentified_listing_count":0,"cross_venue_company_count":0,"conflicting_company_count":0,"recommendations":[]}}
        review={"holding_count":1,"holdings":[{"symbol":"PRIVATE_MARKER"}]}
        journal={"entries":[{"id":"PRIVATE_ID","status":"IDEA","thesis":"PRIVATE_THESIS"}]}
        result=acceptance.assess_final_contracts(intraday,{"unread_count":0},journal,review)
        self.assertEqual(result["final_runtime"],"PASS")
        self.assertEqual(result["intraday_evidence"],"NOT_OBSERVED")
        self.assertEqual(result["populated_portfolio"],"OBSERVED")
        self.assertEqual(result["product_acceptance"],"NOT_CERTIFIED")
        self.assertNotIn("PRIVATE_",str(result))
        intraday.update(status="RESEARCH_ONLY",examined=1,eligible=1,open_exchanges=["NSE"],
            candidates=[{"id":1,"exchange":"NSE","isin":"INE002A01018","pattern":"VOLUME_BREAKOUT_WATCH","bar_end":"2026-11-26T05:00:00Z",
                         "observed_pattern_venues":["NSE"],"stock_qualification":{"horizon":"INTRADAY","status":"WITHHELD_EVIDENCE_GAPS",
                             "blockers":["FINAL_QUALIFICATION_VALIDATION_REQUIRED"],"review_findings":[]}}])
        intraday["qualification"].update(status="NO_QUALIFIED_IN_REVIEWED_SAMPLE",reviewed_count=1,qualified_count=0)
        self.assertEqual(acceptance.assess_final_contracts(intraday,{"unread_count":0},journal,review)["intraday_evidence"],"OBSERVED")
        intraday["qualification"]["qualified_count"]=1
        self.assertEqual(acceptance.assess_final_contracts(intraday,{"unread_count":0},journal,review)["final_runtime"],"BLOCKED")
        intraday["qualification"]["qualified_count"]=0
        intraday["candidates"][0]["target"]=100
        self.assertEqual(acceptance.assess_final_contracts(intraday,{"unread_count":0},journal,review)["final_runtime"],"BLOCKED")
        journal["entries"].append(dict(journal["entries"][0]))
        self.assertEqual(acceptance.assess_final_contracts(intraday,{"unread_count":False},journal,review)["checks"]["private_research_journal_contract"],"BLOCKED")

    def test_collection_uses_existing_read_routes_and_fails_closed(self):
        r,o,p,n=self.workflow_fixture()
        values={"/intelligence/api/v1/intelligence/data-readiness":r,
                "/intelligence/api/v1/intelligence/research/overview":o,
                "/api/v1/portfolio/review":p,
                "/intelligence/api/v1/intelligence/notifications/summary":n,
                "/api/v1/market-data/intraday-research":{"status":"NOT_AUTHORIZED","examined":0,"eligible":0,"open_exchanges":[],"candidates":[],"warnings":[],"qualification":{"status":"AWAITING_RESEARCH","reviewed_count":0,"review_required_count":0,"qualified_count":None,"unidentified_listing_count":0,"cross_venue_company_count":0,"conflicting_company_count":0,"recommendations":[]}},
                "/api/v1/research-workspace/notifications/summary":{"unread_count":0},
                "/intelligence/api/v1/intelligence/journal":{"entries":[]}}
        result=acceptance.collect(values.__getitem__)
        self.assertEqual(result["runtime"],"PASS")
        self.assertEqual(result["investment_qualification"],"NOT_CERTIFIED")
        self.assertEqual(result["final_runtime"],"PASS")
        self.assertEqual(result["product_acceptance"],"NOT_CERTIFIED")
        values["/api/v1/research-workspace/notifications/summary"]={"unread_count":-1}
        self.assertEqual(acceptance.collect(values.__getitem__)["runtime"],"BLOCKED")
        del o["daily_briefing"]
        self.assertEqual(acceptance.collect(values.__getitem__)["runtime"],"BLOCKED")

    def test_final_coverage_audit_is_redacted_and_distinguishes_unknown_from_zero(self):
        readiness={"research_jobs":{"company_acquisition":{"sample_identities":200,"due_sample":180,
          "annual_archive_companies":12,"counts":{"fresh_reports":20,"never_attempted":180,"PRIVATE_MARKER":100},
          "fresh_sections":{"profile":20,"ratios":19,"PRIVATE_MARKER":100}}}}
        overview={"research_reliability":{"horizons":{"SWING":{"benchmark_summary":{"matched_outcomes":2},
          "risk_path_summary":{"observed_paths":3}}}},"strategy_validation":{"horizons":{"SWING":{"observed_instruments":5}}}}
        result=acceptance.qualification_audit(overview,readiness,{"qualification":{"reviewed_count":0,"qualified_count":None}})
        self.assertEqual(result["company_acquisition"]["counts"]["fresh_reports"],20)
        self.assertIsNone(result["company_acquisition"]["fresh_sections"]["competitors"])
        self.assertEqual(result["stocks"]["SWING"]["prospective_matched_benchmark_outcomes"],2)
        self.assertEqual(result["stocks"]["SWING"]["historical_replay_observed_instruments"],5)
        self.assertIsNone(result["stocks"]["INTRADAY"]["qualified_count"])
        self.assertNotIn("PRIVATE_MARKER",str(result))

    def test_remote_gateway_rejected_before_network_request(self):
        with self.assertRaisesRegex(ValueError, "LOOPBACK"):
            acceptance.LocalSession("https://example.com")
        self.assertIsNone(acceptance.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com"))


class BackupVerificationTests(unittest.TestCase):
    def test_local_backup_argument_guard_and_journal_gitignore(self):
        script=ROOT/"scripts/backup-production.sh"
        subprocess.run(["bash","-n",str(script)],check=True)
        result=subprocess.run(["bash",str(script),"--unknown"],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(result.returncode,2)
        self.assertIn("Usage:",result.stderr)
        self.assertIn("data/research-journal/",(ROOT/".gitignore").read_text(encoding="utf-8"))

    def test_backup_refuses_stopped_source_before_mutating(self):
        # Fake only docker; no actual services or credentials are used.
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            docker=root/"docker"
            log=root/"calls"
            docker.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$ATLAS_FAKE_LOG"\ncase "$*" in *"config --quiet"*) exit 0;; *"ps --status running -q"*) exit 0;; *) exit 99;; esac\n')
            docker.chmod(0o700)
            env=dict(os.environ,PATH=str(root)+os.pathsep+os.environ["PATH"],ATLAS_FAKE_LOG=str(log),
                     ATLAS_BACKUP_DIR=str(root/"backups"),ATLAS_PRODUCTION_ENV_FILE="",
                     ATLAS_PRODUCTION_COMPOSE_FILE=str(ROOT/"docker-compose.production.yml"))
            result=subprocess.run(["bash",str(ROOT/"scripts/backup-production.sh")],cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,1)
            self.assertIn("is not running",result.stderr)
            self.assertFalse((root/"backups").exists())
            self.assertNotIn(" stop ",log.read_text())
            self.assertNotIn(" run ",log.read_text())


    def test_backup_archives_exact_installed_image_and_read_only_mounts(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            docker=root/"docker"
            log=root/"calls"
            image="sha256:"+"a"*64
            container="b"*64
            archive=root/"fixture.tar.gz"
            with tarfile.open(archive,"w:gz") as tar:
                info=tarfile.TarInfo("journal/owners/test.json")
                payload=b"[]"
                info.size=len(payload)
                tar.addfile(info,io.BytesIO(payload))
            docker.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> "$ATLAS_FAKE_LOG"
case "$*" in
  *"config --quiet"*) exit 0;;
  *"ps --status running -q"*) printf '%s\\n' "$ATLAS_FAKE_CONTAINER";;
  "inspect --format "*) printf '%s\\n' "$ATLAS_FAKE_IMAGE";;
  "image inspect "*) exit 0;;
  *"exec -T postgres "*) printf 'synthetic dump';;
  *"stop intelligence"*|*"start intelligence"*) exit 0;;
  "run --rm --pull never --network none --volumes-from "*) cat "$ATLAS_FAKE_ARCHIVE";;
  *) exit 99;;
esac
""")
            docker.chmod(0o700)
            env=dict(os.environ,PATH=str(root)+os.pathsep+os.environ["PATH"],ATLAS_FAKE_LOG=str(log),
                     ATLAS_FAKE_IMAGE=image,ATLAS_FAKE_CONTAINER=container,ATLAS_FAKE_ARCHIVE=str(archive),
                     ATLAS_BACKUP_DIR=str(root/"backups"),ATLAS_PRODUCTION_ENV_FILE="",
                     ATLAS_PRODUCTION_COMPOSE_FILE=str(ROOT/"docker-compose.production.yml"))
            result=subprocess.run(["bash",str(ROOT/"scripts/backup-production.sh")],cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("run --rm --pull never --network none --volumes-from "+container+":ro --entrypoint python "+image+" -m app.ops_snapshot",log.read_text())
            self.assertNotIn("--no-build",log.read_text())
            backups=list((root/"backups").iterdir())
            self.assertEqual(len(backups),1)
            self.assertEqual(verify_backup.verify(backups[0])["status"],"VERIFIED")

    def test_missing_installed_image_rebuilds_only_local_helper_before_stopping(self):
        import shutil
        for local in (False, True):
            with self.subTest(local=local), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                scripts=root/"scripts"
                scripts.mkdir()
                for name in ("backup-production.sh","verify-production-backup.py"):
                    shutil.copyfile(ROOT/"scripts"/name,scripts/name)
                (root/".env").touch()
                (root/"docker-compose.yml").touch()
                docker=root/"docker"
                log=root/"calls"
                old="sha256:"+"a"*64
                new="sha256:"+"c"*64
                container="b"*64
                archive=root/"fixture.tar.gz"
                with tarfile.open(archive,"w:gz") as tar:
                    info=tarfile.TarInfo("journal/owners/test.json")
                    info.size=2
                    tar.addfile(info,io.BytesIO(b"[]"))
                docker.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> "$ATLAS_FAKE_LOG"
case "$*" in
  *"config --quiet"*) exit 0;;
  *"ps --status running -q"*) printf '%s\\n' "$ATLAS_FAKE_CONTAINER";;
  "inspect --format "*com.docker.compose.project*) printf 'atlas-local\\n';;
  "inspect --format "*) printf '%s\\n' "$ATLAS_FAKE_OLD";;
  "image inspect $ATLAS_FAKE_OLD") exit 1;;
  "image inspect --format "*atlas-local-intelligence:latest) printf '%s\\n' "$ATLAS_FAKE_NEW";;
  "image inspect $ATLAS_FAKE_NEW") exit 0;;
  *"build intelligence") exit 0;;
  *"exec -T postgres "*) printf 'synthetic dump';;
  *"stop intelligence"*|*"start intelligence"*) exit 0;;
  "run --rm --pull never --network none --volumes-from "*) cat "$ATLAS_FAKE_ARCHIVE";;
  *) exit 99;;
esac
""")
                docker.chmod(0o700)
                env=dict(os.environ,PATH=str(root)+os.pathsep+os.environ["PATH"],ATLAS_FAKE_LOG=str(log),
                    ATLAS_FAKE_OLD=old,ATLAS_FAKE_NEW=new,ATLAS_FAKE_CONTAINER=container,
                    ATLAS_FAKE_ARCHIVE=str(archive),ATLAS_BACKUP_DIR=str(root/"backups"),
                    ATLAS_PRODUCTION_ENV_FILE="",ATLAS_PRODUCTION_COMPOSE_FILE=str(root/"docker-compose.yml"))
                args=["bash",str(scripts/"backup-production.sh")]+(["--local"] if local else [])
                result=subprocess.run(args,cwd=root,env=env,capture_output=True,text=True)
                calls=log.read_text()
                if local:
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertLess(calls.index("build intelligence"),calls.index("stop intelligence"))
                    self.assertIn("--volumes-from "+container+":ro --entrypoint python "+new,calls)
                    self.assertNotIn(" up ",calls)
                    backup=next((root/"backups").iterdir())
                    self.assertEqual(verify_backup.verify(backup)["status"],"VERIFIED")
                    self.assertIn("intelligence_snapshot_helper=local_rebuilt",(backup/"MANIFEST.txt").read_text())
                else:
                    self.assertEqual(result.returncode,1,result.stderr)
                    self.assertIn("installed production intelligence image unavailable",result.stderr)
                    self.assertNotIn("build intelligence",calls)
                    self.assertNotIn("stop intelligence",calls)
                    self.assertNotIn("exec -T postgres",calls)

    def test_recovery_checks_exact_alert_and_scheduler_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"research.sqlite3"
            payload=json.dumps({"id":"research-test","category":"RISK_WARNING",
                "source_url":None,"event_date":"2026-11-25"})
            expected={"id":"research-test","first_recorded":1.0,"payload":payload}
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE public_market_alert_history(id TEXT PRIMARY KEY, first_recorded REAL, payload TEXT)")
                db.execute("INSERT INTO public_market_alert_history VALUES(?,?,?)",tuple(expected.values()))
                db.execute("CREATE TABLE research_job_state(job TEXT PRIMARY KEY,status TEXT)")
                db.execute("INSERT INTO research_job_state VALUES('PUBLIC_RESEARCH_ALERTS','PASS_COMPLETED')")
            recovery.verify_research_state(path,expected)
            with self.assertRaisesRegex(AssertionError,"timestamp or payload differs"):
                recovery.verify_research_state(path,{**expected,"first_recorded":2.0})
            with sqlite3.connect(path) as db:
                db.execute("DELETE FROM research_job_state")
            with self.assertRaisesRegex(AssertionError,"scheduler state missing"):
                recovery.verify_research_state(path,expected)

    def test_recovery_rejects_archive_links_and_parent_paths(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            link = tarfile.TarInfo("ingestion-data/link")
            link.type = tarfile.SYMTYPE
            link.linkname = "../elsewhere"
            for index, member in enumerate((tarfile.TarInfo("../outside"), link)):
                archive_path = directory / f"backup-{index}.tar.gz"
                with tarfile.open(archive_path, "w:gz") as archive:
                    archive.addfile(member)
                with self.assertRaisesRegex(ValueError, "UNSAFE_RESTORE_MEMBER"):
                    recovery.verify_sqlite(archive_path, directory / f"restored-{index}", {})
            self.assertFalse((directory / "outside").exists())

    def test_recovery_drill_refuses_non_ci_before_docker(self):
        with patch.dict("os.environ",{"GITHUB_ACTIONS":"false","COMPOSE_PROJECT_NAME":"atlas-ci-production"}), \
             patch.object(recovery,"output") as command:
            with self.assertRaisesRegex(RuntimeError,"DISPOSABLE_CI_ONLY"):
                recovery.run()
            command.assert_not_called()


    def test_verifies_checksums_and_safe_archive_members(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "postgres.dump").write_bytes(b"pg-data")
            with tarfile.open(root / "intelligence-state.tar.gz", "w:gz") as archive:
                content = b"state"
                info = tarfile.TarInfo("nav-data/catalog.sqlite3")
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
            lines = []
            for name in verify_backup.EXPECTED:
                lines.append(f"{hashlib.sha256((root/name).read_bytes()).hexdigest()}  {name}")
            (root / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
            result = verify_backup.verify(root)
            self.assertEqual(result["status"], "VERIFIED")
            self.assertEqual(result["intelligence_state_members"], 1)

    def test_rejects_archive_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "postgres.dump").write_bytes(b"pg-data")
            with tarfile.open(root / "intelligence-state.tar.gz", "w:gz") as archive:
                info = tarfile.TarInfo("../escape")
                info.size = 1
                archive.addfile(info, io.BytesIO(b"x"))
            lines = [f"{hashlib.sha256((root/name).read_bytes()).hexdigest()}  {name}"
                     for name in verify_backup.EXPECTED]
            (root / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "UNSAFE_ARCHIVE"):
                verify_backup.verify(root)

    def test_rejects_unexpected_root_and_duplicate_archive_members(self):
        for names in (["unexpected/file.sqlite3"], ["nav-data/a.sqlite3", "nav-data/a.sqlite3"]):
            with self.subTest(names=names), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "postgres.dump").write_bytes(b"pg-data")
                with tarfile.open(root / "intelligence-state.tar.gz", "w:gz") as archive:
                    for name in names:
                        info = tarfile.TarInfo(name)
                        info.size = 1
                        archive.addfile(info, io.BytesIO(b"x"))
                lines = [f"{hashlib.sha256((root/name).read_bytes()).hexdigest()}  {name}"
                         for name in verify_backup.EXPECTED]
                (root / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "UNSAFE_ARCHIVE"):
                    verify_backup.verify(root)

    def test_rejects_empty_backup_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "postgres.dump").write_bytes(b"")
            with tarfile.open(root / "intelligence-state.tar.gz", "w:gz"):
                pass
            lines = [f"{hashlib.sha256((root/name).read_bytes()).hexdigest()}  {name}"
                     for name in verify_backup.EXPECTED]
            (root / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "CHECKSUM_MISMATCH"):
                verify_backup.verify(root)

    def test_snapshot_skips_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "nav-data"
            root.mkdir()
            (root / "catalog.sqlite3").write_bytes(b"state")
            (root / "outside-link").symlink_to(Path(directory) / "outside")
            with patch.object(ops_snapshot, "ROOTS", (root,)):
                members = list(ops_snapshot.safe_members())
            self.assertEqual([name.as_posix() for _, name in members],
                             ["nav-data/catalog.sqlite3"])


if __name__ == "__main__":
    unittest.main()

