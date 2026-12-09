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
    def test_revoked_pledge_grant_clears_reused_snapshot_without_database(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        item={"isin":ISIN,"exchange":"NSE","independent_pledge_evidence":{"old":True}}
        snapshot={"enabled":True,"sections":[{"section":"NSE","status":"READY",
            "result":{"horizons":{"SWING":{"candidates":[item]}}}}]}
        with patch.object(p,"permitted",return_value=False):
            p.attach(snapshot,lambda:self.fail("Revoked source must not read cache"),
                     datetime(2026,11,27,5,tzinfo=timezone.utc))
        self.assertNotIn("independent_pledge_evidence",item)

    def test_cached_pledge_requires_exact_quarter_and_document_hash(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        import json,sqlite3,tempfile
        from pathlib import Path
        now=datetime(2026,11,27,5,tzinfo=timezone.utc)
        item={"isin":ISIN,"exchange":"NSE"}
        snap={"enabled":True,"sections":[{"section":"NSE","status":"READY",
            "result":{"horizons":{"SWING":{"candidates":[item]}}}}]}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"pledge.db");db.row_factory=sqlite3.Row;return db
            with connect() as db:
                p._table(db)
                def save(period,digest):
                    db.execute("INSERT OR REPLACE INTO nse_pledge_filings VALUES(?,?,?,'AVAILABLE',?)",
                        (ISIN,now.isoformat(),now.isoformat(),json.dumps(
                            {"isin":ISIN,"period":period,"source_url":URL,"source_sha256":digest})))
                    db.commit()
                with patch.object(p,"permitted",return_value=True):
                    for period,digest,accepted in (("2026-09-30","a"*64,True),
                            ("2026-09-29","a"*64,False),("2026-09-30","invalid",False)):
                        save(period,digest)
                        p.attach(snap,connect,now)
                        self.assertEqual("independent_pledge_evidence" in item,accepted)

    def test_native_xml_declares_risk_without_creating_encumbrance_amounts(self):
        group="ShareholdingOfPromoterAndPromoterGroup_ContextI"
        entity='<xbrli:entity><xbrli:identifier scheme="issuer">123</xbrli:identifier></xbrli:entity>'
        instant='<xbrli:period><xbrli:instant>2026-09-30</xbrli:instant></xbrli:period>'
        duration='<xbrli:period><xbrli:startDate>2026-07-01</xbrli:startDate><xbrli:endDate>2026-09-30</xbrli:endDate></xbrli:period>'
        scenario='<xbrli:scenario><d:explicitMember dimension="in-bse-shp:CategoryOfShareholdersAxis">in-bse-shp:ShareholdingOfPromoterAndPromoterGroupMember</d:explicitMember></xbrli:scenario>'
        fields={"ISIN":ISIN,"Symbol":"TEST","TypeOfReport":"Quarterly","ClassOfSecurity":"Equity","ShareholdingPatternFiledUnder":"Regulation 31 (1)(b)"}
        facts="".join(f'<t:{k} contextRef="MainD">{v}</t:{k}>' for k,v in fields.items())
        flags={"UnderPledged":"true","UnderNonDisposalUndertaking":"false","OtherThanByWayOfPledgeOrNDU":"false"}
        for suffix,value in flags.items():
            k="WhetherAnySharesHeldByPromotersAreEncumbered"+suffix
            facts+=f'<t:{k} contextRef="MainI">{value}</t:{k}>'
        ns="http://www.bseindia.com/xbrl/shp/2025-10-31/in-bse-shp"
        raw=(f'<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:t="{ns}" xmlns:in-bse-shp="{ns}" xmlns:d="http://xbrl.org/2006/xbrldi">'
             f'<xbrli:context id="MainD">{entity}{duration}</xbrli:context><xbrli:context id="MainI">{entity}{instant}</xbrli:context>'
             f'<xbrli:context id="{group}">{entity}{instant}{scenario}</xbrli:context>'
             f'<xbrli:unit id="s"><xbrli:measure>xbrli:shares</xbrli:measure></xbrli:unit>{facts}'
             f'<t:DateOfReport contextRef="MainI">2026-09-30</t:DateOfReport><t:NumberOfShares contextRef="{group}" unitRef="s">100</t:NumberOfShares></xbrli:xbrl>').encode()
        result=p.parse_native(raw,ISIN,"TEST",PERIOD,TODAY)
        self.assertTrue(result["reported_declarations"]["pledged"])
        self.assertEqual(result["promoter_shares"],100)
        self.assertNotIn("pledged_shares",result)
        self.assertNotIn("share_capital",result)
        with self.assertRaisesRegex(ValueError,"FILING_REQUIRED_FIELDS_MASKED"):
            p.parse_native(raw.replace(b">Equity<",b">******<"),ISIN,"TEST",PERIOD,TODAY)
        for bad in (raw.replace(b"xbrli:shares",b"xbrli:pure"), raw.replace(b">TEST<",b">OTHER<"),
                    raw.replace(b">2026-07-01",b">2026-06-01")):
            with self.assertRaises(ValueError):p.parse_native(bad,ISIN,"TEST",PERIOD,TODAY)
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

    def test_complementary_turn_preserves_oldest_watch_and_broad_slots(self):
        old="INE009A01021";ready=ISIN
        dates={old:"2026-11-20",ready:"2026-11-25"}
        priority={old,ready}
        def pick(streak,watch=priority):
            return min(dates,key=lambda i:p.issuer_queue_key(i,dates[i],watch,streak,{ready},{ready}))
        self.assertEqual(pick(0),old)
        self.assertEqual(pick(1),ready)
        self.assertEqual(pick(2),old)
        self.assertEqual(pick(1,set()),old)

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

    def test_annual_receipt_stays_eligible_only_with_unique_current_public_venue(self):
        from unittest.mock import patch
        from datetime import datetime,timezone
        now=datetime(2026,11,27,5,tzinfo=timezone.utc)
        row={"isin":ISIN,"id":1,"symbol":"TEST","exchange":"NSE","as_of":"2026-11-26"}
        public={"scope":"PUBLIC_MARKET_RESEARCH_ONLY"}
        with patch.object(p,"identify_priority",return_value=[]),patch.object(p,"identify_sample",return_value=[]),patch.object(p,"collect") as observed:
            observed.return_value={ISIN:[row]}
            self.assertEqual(p.targets_for(public,now,{ISIN}),({ISIN:"TEST"},set()))
            self.assertEqual(p.targets_for({"scope":"OWNER_LOCAL"},now,{ISIN}),({},set()))
            observed.return_value={ISIN:[row,row]}
            self.assertEqual(p.targets_for(public,now,{ISIN}),({},set()))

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
