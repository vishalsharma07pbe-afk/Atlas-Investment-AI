import unittest
from datetime import date,datetime,timezone,timedelta
from app import finsight_governance as g,finsight_disclosures as d,publisher_scope as p,publisher_integration as i
from unittest.mock import patch
ISIN="INE368U01029"
NOW=datetime(2026,12,10,12,tzinfo=timezone.utc)
TODAY=NOW.date()
def html(rows):
    return ("<table>"+"".join("<tr>"+"".join("<td>"+v+"</td>" for v in r)+"</tr>" for r in rows)+"</table>").encode()
def fixture():
    return [["ISIN",ISIN],["Type of company","Equity"],["Date of Quarter Ending","30-Sep-2026"],["Type of Submission","Original"],
            [g.APPLICABILITY["compliance_report"],"Yes"],[g.APPLICABILITY["grievances"],"Yes"],[g.APPLICABILITY["penalties"],"Yes"],
            [g.CYBER,"Yes"],["1",g.BOARD,"No"],*[ [k,v] for k,v in zip(g.GRIEVANCES,("1","3","2","2"))]]
class GovernanceTests(unittest.TestCase):
    def test_reported_fields_and_identity(self):
        out=g.parse(html(fixture()),ISIN,TODAY)
        self.assertEqual(out["grievance_counts"]["unresolved"],2)
        self.assertIn("REPORTED_CYBER_INCIDENT_REVIEW",out["review_codes"])
        self.assertIn("PENALTY_ANNEXURE_REVIEW",out["review_codes"])
        self.assertIn("REPORTED_BOARD_COMPOSITION_REVIEW",out["review_codes"])
        self.assertFalse(out["qualified"])
        with self.assertRaises(ValueError):g.parse(html(fixture()),"INE002A01018",TODAY)
    def test_modern_csv(self):
        raw=b"Date,Symbol,Security Name,Client Name,Buy / Sell,Quantity Traded,Trade Price / Wght. Avg. Price,Remarks\n08-Dec-2026,UNITEDPOLY,Company,Client,BUY,100,10.25,-"
        out=d.deals_csv(raw,ISIN,TODAY,"BULK",{("2026-12-08","UNITEDPOLY"):"a"*64})
        self.assertEqual(out["rows"][0]["reported_value_inr"],"1025.00")
    def test_shared_file_requires_exact_grant_and_identity(self):
        url="https://nsearchives.nseindia.com/content/equities/bulk.csv"
        grant={"publisher":"NSE","objective":"BULK_DEALS","identity":p.WATCH_SCOPE,"url":url,"kind":"DOCUMENT","valid_until":(NOW+timedelta(days=1)).isoformat(),"permission_reference":"test only"}
        self.assertTrue(p.validate_manifest({"schema":p.VERSION,"sources":[grant]},NOW)[0])
        with self.assertRaises(ValueError):p.validate_manifest({"schema":p.VERSION,"sources":[{**grant,"url":url.replace("bulk","block")}]},NOW)
        receipt={**grant,"root_url":url,"retrieved_at":NOW.isoformat(),"status":d.SHARED_DEALS,"qualified":False,"sha256":"b"*64,"observation":{"by_isin":{ISIN:{"isin":ISIN,"qualified":False,"rows":[]}}}}
        with patch.object(i.p,"manifest",return_value=[grant]):
            self.assertEqual(i.select({"receipts":[receipt]},ISIN,"BULK_DEALS",NOW)[0]["status"],d.DEALS)
            self.assertEqual(i.select({"receipts":[receipt]},"INE002A01018","BULK_DEALS",NOW),[])
        with patch.object(i.p,"manifest",return_value=[]):
            self.assertEqual(i.select({"receipts":[receipt]},ISIN,"BULK_DEALS",NOW),[])
