import unittest,tempfile,sqlite3,json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from app import iti_amc_factsheet as iti, official_amc_factsheet as f
NOW=datetime(2026,11,27,5,tzinfo=timezone.utc)
URL="https://amc.ppfas.com/downloads/digital-factsheet/2026/october-2026/"
NAME="Parag Parikh Flexi Cap Fund"
def html():
    rows=[["Benchmark Name:","NIFTY 500 (TRI)"],["NAV as on October 30, 2026:"],["Direct Plan - Growth","89.2332"],
          ["Direct Plan:","0.53%*"],["Change in","Previous Month","Current Month"],["Scheme","Very High","Very High"],
          ["Benchmark","Very High","Very High"],["Change in","Previous Month","Current Month"],["Direct Plan:","0.53%*","0.53%*"]]
    return ("<h2>"+NAME+"</h2><p>Base Expense Ratio (As on last business day of the month)</p><table>"+"".join("<tr>"+"".join("<td>"+x+"</td>" for x in r)+"</tr>" for r in rows)+"</table>").encode()
class AMCSourceTests(unittest.TestCase):
    def test_exact_month_and_base_not_total(self):
        result=f.parse(html(),URL,NOW.date())[NAME]
        self.assertEqual(result["riskometer"],"VERY_HIGH")
        self.assertEqual(result["base_expense_percent"],.53)
        self.assertIsNone(result["ter_percent"])
        with self.assertRaises(ValueError):f.parse(html().replace(b"NIFTY 500 (TRI)",b"NIFTY 500"),URL,NOW.date())
        with self.assertRaises(ValueError):f.month("https://amc.ppfas.com.evil.test/downloads/digital-factsheet/2026/october-2026/",NOW.date())
    def test_cached_match_requires_exact_amfi_nav_and_revocable_permission(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sources.json";db=Path(d)/"db.sqlite"
            path.write_text(json.dumps({"schema":f.VERSION,"authorization_attested":True,"sources":[URL]}))
            def connect():
                c=sqlite3.connect(db);c.row_factory=sqlite3.Row;return c
            payload={"status":"LOCAL_AMFI_OBSERVATIONS","identity":{"scheme_code":123456,"isin_growth":"INF179K01BB2",
                "amfi_plan":"DIRECT","amfi_option":"GROWTH","amfi_metadata_date":"2026-11-26"},
                "rows":[{"nav_date":"2026-10-30","nav":"89.2332","source_code":"AMFI"}]}
            def local_loader(path):
                self.assertIn("schemeCode=123456&from=2026-10-30&through=2026-10-30",path)
                return payload
            candidate=SimpleNamespace(identifier="123456",name=NAME+" - Direct Plan - Growth Option",category="FLEXI_CAP",plan="DIRECT",option="GROWTH")
            rows=[{"scheme_code":123456,"isin_growth":"INF179K01BB2","amfi_plan":"DIRECT","amfi_option":"GROWTH",
                   "amfi_metadata_date":"2026-11-26"}]
            def publisher_export(day):
                self.assertEqual(str(day),"2026-10-30")
                return (f.amfi_history.HEADER+"\n123456;Fund;Direct Plan;Growth Option;INF179K01BB2;;89.2332;30-Oct-2026\n").encode()
            with patch.object(f,"permitted",return_value=True):
                self.assertTrue(f.refresh(NOW,path=path,connect=connect,loader=lambda *a:html(),history_loader=publisher_export))
                result=f.matched([candidate],rows,NOW,path=path,connect=connect,loader=local_loader)
                self.assertEqual(result["123456"]["status"],"PUBLISHER_FACTSHEET_NAV_RECONCILED")
                self.assertFalse(result["123456"]["qualified"])
                self.assertEqual(result["123456"]["nav_reconciliation"]["status"],"LOCAL_OFFICIAL_AMFI_OBSERVATION")
                payload["rows"][0]["nav"]="90"
                self.assertFalse(f.matched([candidate],rows,NOW,path=path,connect=connect,loader=local_loader))
                payload["rows"][0]["source_code"]="MFAPI"
                dated=f.matched([candidate],rows,NOW,path=path,connect=connect,loader=local_loader)["123456"]
                self.assertEqual(dated["nav_reconciliation"]["status"],"OFFICIAL_AMFI_DATED_EXPORT")
                with patch.object(f.amfi_history,"within_source_grant",return_value=False):
                    self.assertFalse(f.matched([candidate],rows,NOW,path=path,connect=connect,loader=local_loader))
            with patch.object(f,"permitted",return_value=False):
                self.assertFalse(f.matched([candidate],rows,NOW,path=path,connect=connect,loader=local_loader))

    def test_publisher_link_discovery_rejects_foreign_and_future(self):
        body=("<a href='https://evil.test/downloads/digital-factsheet/2026/october-2026/'>bad</a>"
              "<a href='/downloads/digital-factsheet/2026/december-2026/'>future</a>"
              "<a href='"+URL+"'>View Digital Factsheet</a>").encode()
        self.assertEqual(f.discover(body,NOW.date()),URL)
        with self.assertRaises(ValueError):f.discover(b"<a href='https://evil.test/abc'>bad</a>",NOW.date())
        self.assertIsNone(f.parse(html().replace(b"Base Expense Ratio (As on last business day of the month)",b"Unspecified fee"),URL,NOW.date())[NAME]["base_expense_percent"])

    def test_publisher_allocation_is_reconciled_not_a_holding_map(self):
        rows=[[k,"0%"] for k in f.ALLOCATION_LABELS]
        rows[0][1]="75%";rows[2][1]="25%"
        result=f.allocation(rows)
        self.assertEqual(result["reported_total_percent"],100)
        self.assertEqual(result["weights_percent"]["CORE_EQUITY"],75)
        self.assertNotIn("holdings",result)
        self.assertIsNone(f.allocation(rows+rows))
        rows[2][1]="20%"
        self.assertIsNone(f.allocation(rows))


class ITIMonthlySourceTests(unittest.TestCase):
    index="https://www.itiamc.com/digitalfactsheet/October2026/index.html"
    document="https://www.itiamc.com/digitalfactsheet/October2026/innerpages/Large-Cap.html"
    name="ITI Large Cap Fund"

    def html(self):
        return b"""<h1>ITI Large Cap Fund</h1><h2>Scheme Details</h2><table>
        <tr><td>Category of Scheme</td><td>Large Cap Fund</td></tr>
        <tr><td>Benchmark:</td><td>Nifty 100 TRI</td></tr>
        <tr><td>Inception Date (Date of Allotment):</td><td>24-Dec-20</td></tr>
        <tr><td>Fund Manager</td><td><p>Mr. Example One (Since 01-Jan-2022)</p><p>Ms. Example Two (Since 08 May 2026)</p></td></tr>
        <tr><td>AUM (in Rs. Cr):</td><td>352.13</td></tr>
        <tr><td>% of top 5 holdings:</td><td>25.49%</td></tr>
        <tr><td>% of top 10 holdings:</td><td>45.48 %</td></tr></table>
        <h2><button>NAV as on October 30, 2026</button></h2><table>
        <tr><td></td><td>Regular Plan (in Rs.)</td><td>Direct Plan (in Rs.)</td></tr>
        <tr><td>Growth:</td><td>16.9337</td><td>18.9961</td></tr></table>"""

    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.source=Path(folder.name)/"sources.json"
        self.db=Path(folder.name)/"db.sqlite"

    def connect(self):
        db=sqlite3.connect(self.db);db.row_factory=sqlite3.Row;return db

    def test_scheduler_publishes_only_after_exact_amfi_reconciliation(self):
        captured=[]
        def loader(url,today):
            captured.append(url)
            if url==iti.CATALOG:
                return json.dumps({"status":0,"data":{"digitalFactsheetReturnValue":[{"digitalFactsheetUrl":self.index}]}}).encode()
            if url==self.index:
                return b"<a href='innerpages/Large-Cap.html'>Large Cap</a><a href='https://evil.test/innerpages/Mid-Cap.html'>Wrong origin</a>"
            self.assertEqual(url,self.document)
            return self.html()
        identity={"scheme_code":148353,"isin_growth":"INF00XX01804","amfi_plan":"DIRECT","amfi_option":"GROWTH"}
        candidate=SimpleNamespace(identifier="148353",name=self.name+" - Direct Plan - Growth Option",category="LARGE_CAP",plan="DIRECT",option="GROWTH")
        official={"status":"LOCAL_AMFI_OBSERVATIONS","identity":{**identity,"amfi_metadata_date":"2026-11-26"},
                  "rows":[{"nav_date":"2026-10-30","nav":"18.9961","source_code":"AMFI"}]}
        def amfi(url):
            self.assertEqual(url,"/api/v1/mutual-funds/outcome-window?schemeCode=148353&from=2026-10-30&through=2026-10-30")
            return official
        with patch.object(f,"permitted",return_value=True),patch.object(f,"_refresh_ppfas",return_value=False):
            for now in (NOW,NOW+timedelta(minutes=15),NOW+timedelta(minutes=30)):
                self.assertTrue(f.refresh(now,path=self.source,connect=self.connect,iti_loader=loader,history_loader=lambda *a:b""))
            self.assertEqual(captured,[iti.CATALOG,self.index,self.document])
            evidence=f.matched([candidate],[identity],now,path=self.source,connect=self.connect,loader=amfi)["148353"]
            self.assertEqual([m["since"] for m in evidence["fund_managers"]],["2022-01-01","2026-05-08"])
            self.assertEqual(evidence["publisher_reported_concentration"]["top_10_weight_percent"],45.48)
            self.assertEqual(evidence["aum_cr_all_plans"],352.13)
            self.assertIsNone(evidence["ter_percent"])
            self.assertNotIn("mandate_history",evidence)
            official["rows"][0]["source_code"]="MFAPI"
            self.assertEqual(f.matched([candidate],[identity],now,path=self.source,connect=self.connect,loader=amfi),{})
        with patch.object(f,"permitted",return_value=False):
            self.assertEqual(f.matched([candidate],[identity],now,path=self.source,connect=self.connect,loader=amfi),{})

    def test_publisher_hold_and_official_content_scope(self):
        import httpx
        def denied(url,today):
            httpx.Response(429,headers={"Retry-After":"172800"},request=httpx.Request("POST",url)).raise_for_status()
        self.assertFalse(iti.refresh(NOW,connect=self.connect,loader=denied))
        self.assertFalse(iti.refresh(NOW+timedelta(hours=25),connect=self.connect,loader=lambda *a:self.fail("Retry-After")))
        self.assertEqual(iti.cached(NOW,self.connect),{})
        with self.assertRaises(ValueError):
            iti.parse(self.html().replace(b"NAV as on October 30, 2026",b"October 30, 2026"),self.document,NOW.date())
        with self.assertRaises(ValueError):
            iti.parse(self.html(),self.document,NOW.date()+timedelta(days=40))
