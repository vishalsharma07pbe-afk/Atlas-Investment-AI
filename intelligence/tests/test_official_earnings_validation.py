import unittest,sqlite3,json,tempfile
from datetime import datetime,timezone,date,timedelta
from pathlib import Path
from unittest.mock import patch
from app import official_earnings_validation as o,issuer_filing_lifecycle as life,forward_earnings as f,nse_financial_filings as filings

NOW=datetime(2026,11,27,5,tzinfo=timezone.utc)
LATER=datetime(2027,2,1,5,tzinfo=timezone.utc)
ISIN="INE002A01018"
URL="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_123_24112026053000_iXBRL_WEB.html"

def receipt(period,amount,h,observed,revision=filings.PARSER_REVISION):
    d=date.fromisoformat(period)
    return {"isin":ISIN,"period":period,"board_approval_date":(d+timedelta(days=20)).isoformat(),
            "scope":"CONSOLIDATED","units":"INR_CRORE","parser_revision":revision,
            "source_url":URL,"source_sha256":h*64,"retrieved_at":observed.isoformat(),
            "quarter":{"revenue":amount,"net_profit":amount},"audit_opinion":"NOT_ESTABLISHED"}

def seed(db):
    life.table(db)
    points=[("2025-06-30",90,"a",datetime(2025,8,1,tzinfo=timezone.utc)),
            ("2025-09-30",100,"b",datetime(2025,11,1,tzinfo=timezone.utc)),
            ("2025-12-31",120,"c",datetime(2026,2,1,tzinfo=timezone.utc)),
            ("2026-06-30",100,"d",datetime(2026,8,1,tzinfo=timezone.utc)),
            ("2026-09-30",110,"e",NOW)]
    for period,amount,h,observed in points:
        r=receipt(period,amount,h,observed)
        assert life.retain(db,r,"QUARTER",observed)
    return r

class OfficialEarningsTests(unittest.TestCase):
    def test_freeze_and_native_actuals_without_provider_or_consensus(self):
        db=sqlite3.connect(":memory:")
        try:
            r=seed(db)
            e=o.freeze(db,r,NOW)
            self.assertEqual(e["metrics"]["revenue"]["persistence_amount_cr"],132)
            self.assertEqual(len(e["anchor_hashes"]),5)
            self.assertFalse(e["qualified"])
            row={"isin":ISIN,"target_quarter":e["target_quarter"],"published_at":NOW.isoformat(),"evidence":json.dumps(e)}
            actual=receipt("2026-12-31",135,"f",LATER)
            self.assertTrue(life.retain(db,actual,"QUARTER",LATER))
            result=o.evaluate(db,row,actual,LATER)
            self.assertEqual(result["status"],"OBSERVED_OFFICIAL_QUARTER")
            self.assertEqual(result["metrics"]["revenue"]["persistence_absolute_error_pp"],2.5)
            self.assertEqual(result["source_sha256"],"f"*64)
            self.assertIsNone(o.evaluate(db,row,{**actual,"source_sha256":"0"*64},LATER))
            self.assertIsNone(o.freeze(db,{**r,"audit_opinion":"ADVERSE_OPINION"},NOW))
            # A changed original source hash is not interchangeable even when
            # reported amounts are identical.
            db.execute("UPDATE issuer_filing_versions SET source_sha256=?,payload=json_set(payload,'$.source_sha256',?) WHERE period='2025-09-30'",("0"*64,"0"*64))
            self.assertEqual(o.evaluate(db,row,actual,LATER)["status"],"REVISED_BASE_EVIDENCE")
        finally:db.close()

    def test_current_receipt_and_complete_seasonal_anchors_are_required(self):
        db=sqlite3.connect(":memory:")
        try:
            r=seed(db)
            db.execute("DELETE FROM issuer_filing_versions WHERE period='2025-12-31'")
            self.assertIsNone(o.freeze(db,r,NOW))
            self.assertIsNone(o.freeze(db,{**r,"source_sha256":"0"*64},NOW))
        finally:db.close()

    def test_current_native_projection_reuses_exact_receipt_without_publication(self):
        with tempfile.TemporaryDirectory() as d:
            def connect():
                return sqlite3.connect(Path(d)/"native.db")
            with connect() as db:r=seed(db)
            with patch.object(o,"permitted",return_value=True),patch.object(f,"current_identities",return_value=[ISIN]),patch.object(filings,"cached_current_quarters",return_value={ISIN:r}):
                result=o.current_baselines({},connect,NOW)
                self.assertEqual(result[ISIN]["official_basis"],o.VERSION)
                self.assertEqual(result[ISIN]["metrics"]["revenue"]["persistence_amount_cr"],132)
                self.assertFalse(result[ISIN]["qualified"])
            with connect() as db:
                self.assertFalse(o._exists(db,"official_earnings_experiment"))

    def test_worker_public_scope_immutable_publication_and_maturity(self):
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"native.db");db.row_factory=sqlite3.Row;return db
            with connect() as db:r=seed(db)
            item={"isin":ISIN,"id":1,"exchange":"NSE","symbol":"TEST","as_of":"2026-11-26"}
            snap={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":NOW.date().isoformat(),
                "sections":[{"section":"NSE","status":"READY","result":{"horizons":{"SWING":{"candidates":[item]}},
                    "venue_observations":[dict(item)],"discovery_coverage":{"calendar_checked_on":NOW.date().isoformat(),
                        "calendar_status":"PUBLISHED_SESSION","expected_session":item["as_of"]}}}]}
            with patch.object(o,"permitted",return_value=True),patch.object(filings,"cached_current_quarters",return_value={ISIN:r}) as cache:
                self.assertEqual(o.refresh(snap,connect,NOW),1)
                self.assertEqual(o.refresh(snap,connect,NOW),0)
                self.assertEqual(o.summary(connect,NOW)["pending_count"],1)
                self.assertEqual(o.due_identities(connect,LATER),[ISIN])
                with connect() as db:
                    with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE official_earnings_experiment SET evidence='{}'")
                    actual=receipt("2026-12-31",135,"f",LATER)
                    life.retain(db,actual,"QUARTER",LATER)
                cache.return_value={ISIN:actual}
                snap["research_date"]=LATER.date().isoformat()
                o.refresh(snap,connect,LATER)
                self.assertEqual(o.summary(connect,LATER)["pending_count"],0)
                mature=o.summary(connect,datetime(2027,6,15,tzinfo=timezone.utc))
                self.assertEqual(mature["quarter_cohorts"][0]["observed_count"],1)
                self.assertEqual(mature["quarter_cohorts"][0]["metrics"][0]["persistence_mean_error_pp"],2.5)
                snap["scope"]="PRIVATE"
                cache.reset_mock()
                self.assertEqual(o.refresh(snap,connect,LATER),0)
                cache.assert_not_called()
