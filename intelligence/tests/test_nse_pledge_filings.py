import unittest
from datetime import date
from app import nse_pledge_filings as p
ISIN="INE002A01018"
TODAY=date(2026,11,27)
PERIOD=date(2026,9,30)
URL="https://nsearchives.nseindia.com/corporate/ixbrl/SHP_SDD_123_17102026230154_iXBRL_WEB.html"
def html(count="20",pct="20"):
    fields={"ISIN":ISIN,"Class of Security":"Equity","Type of report":"Quarterly","Quarter Ended / Half year ended/Date of Report (For Prelisting / Allotment)":"30-Sep-2026","SEBI Regulation under which Shareholding pattern is filed":"Regulation 31 (1)(b)"}
    def row(cells):return "<tr>"+"".join("<td>"+v+"</td>" for v in cells)+"</tr>"
    header=["Category (I)","Category of shareholder (II)"]+["f"]*13+["Number of Locked in shares (XIII)","Number of Shares pledged (XIV)","Non-Disposal Undertaking (XV)","Other encumbrances, if any (XVI)","Total Number of Shares encumbered (XVII)"]
    r=["A","Promoter &amp; Promoter Group","3","100","0","0","100","50","100","0","100","50","0","0","0","0","100","50","0","0",count,pct,"10","10","0","0","30","30","100","0","0","0"]
    return ("<table>"+"".join(row([k,v]) for k,v in fields.items())+"</table><table>"+row(header)+row(r)+"</table>").encode()
class PledgeFilingTests(unittest.TestCase):
    def test_filing_aggregate_and_reconciliation(self):
        result=p.parse(html(),ISIN,PERIOD,TODAY)
        self.assertEqual(result["pledged_percent_of_promoter_shares"],20)
        self.assertEqual(result["total_encumbered_percent_of_promoter_shares"],30)
        self.assertEqual(result["promoter_shares"],100)
        for payload in (html("21","20"),html("0","0"),html().replace(b"INE002A01018",b"INE009A01021"),html().replace(b"30-Sep-2026",b"30-Jun-2026")):
            with self.assertRaises(ValueError):p.parse(payload,ISIN,PERIOD,TODAY)
    def test_latest_period_only_no_guessed_links_or_revisions(self):
        self.assertEqual(p.choose_index([{"date":"30-SEP-2026","xbrl":URL}],"TEST",TODAY),(PERIOD,URL))
        for u in ("https://example.org/"+URL.split("/")[-1],URL+"?token=x",URL.replace(".html",".xml")):
            with self.assertRaises(ValueError):p.choose_index([{"date":"30-SEP-2026","xbrl":u},{"date":"30-JUN-2026","xbrl":URL}],"TEST",TODAY)
        with self.assertRaises(ValueError):p.choose_index([{"date":"30-SEP-2026","xbrl":URL},{"date":"30-SEP-2026","xbrl":URL.replace("_123_","_124_")}],"TEST",TODAY)

    def test_broad_shareholding_rotation_without_shortlist_and_cooldown(self):
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        import sqlite3,tempfile,httpx
        now=datetime(2026,11,27,5,tzinfo=timezone.utc)
        item={"id":1,"isin":ISIN,"symbol":"TEST","exchange":"NSE","as_of":"2026-11-26"}
        snap={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"NSE","status":"READY","result":{
            "discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":TODAY.isoformat(),"expected_session":item["as_of"]},
            "eligible_count":1,"company_research_universe":[item],"venue_observations":[item],"horizons":{}}}]}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(d+"/pledge.sqlite");db.row_factory=sqlite3.Row;return db
            calls=[]
            def denied(symbol,isin,today):
                calls.append((symbol,isin))
                httpx.Response(429,request=httpx.Request("GET",p.INDEX),headers={"Retry-After":"86400"}).raise_for_status()
            with patch.object(p,"permitted",return_value=True):
                self.assertFalse(p.refresh(snap,connect,now,denied))
                self.assertEqual(calls,[("TEST",ISIN)])
                self.assertFalse(p.refresh(snap,connect,now+timedelta(hours=7),lambda *a:self.fail("cooldown")))
                snap["scope"]="PRIVATE"
                self.assertEqual(p.targets_for(snap,now),({},set()))

    def test_complementary_hint_uses_only_current_available_cache(self):
        import sqlite3
        from datetime import datetime,timezone,timedelta
        now=datetime(2026,11,27,5,tzinfo=timezone.utc)
        with sqlite3.connect(":memory:") as db:
            db.row_factory=sqlite3.Row
            self.assertEqual(p.complementary_available(db,"nse_annual_financial_filings",now,timedelta(days=7)),set())
            db.execute("CREATE TABLE nse_annual_financial_filings(isin TEXT,status TEXT,attempted_at TEXT)")
            db.executemany("INSERT INTO nse_annual_financial_filings VALUES(?,?,?)",[(ISIN,"AVAILABLE",now.isoformat()),("INE009A01021","AVAILABLE",(now-timedelta(days=8)).isoformat()),("INE003A01024","UNAVAILABLE",now.isoformat())])
            self.assertEqual(p.complementary_available(db,"nse_annual_financial_filings",now,timedelta(days=7)),{ISIN})

    def test_individual_invalid_document_does_not_freeze_all_issuers(self):
        import sqlite3,tempfile
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        now=datetime(2026,11,27,5,tzinfo=timezone.utc)
        other="INE009A01021";calls=[]
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(d+"/filings.sqlite");db.row_factory=sqlite3.Row;return db
            def loader(symbol,isin,today):
                calls.append(isin);raise ValueError("FILING_SUMMARY_LAYOUT")
            with patch.object(p,"permitted",return_value=True),patch.object(p,"targets_for",return_value=({ISIN:"TEST",other:"OTHER"},set())):
                snap={"enabled":True}
                self.assertFalse(p.refresh(snap,connect,now,loader))
                self.assertFalse(p.refresh(snap,connect,now+timedelta(minutes=1),loader))
                self.assertFalse(p.refresh(snap,connect,now+timedelta(minutes=15),loader))
                self.assertEqual(calls,[ISIN,other])
                diag=p.acquisition_diagnostics(connect,now+timedelta(minutes=15))
                self.assertEqual(diag["lanes"]["shareholding"]["failure_counts"],{"DOCUMENT_SCOPE_OR_RECONCILIATION_INVALID":2})
