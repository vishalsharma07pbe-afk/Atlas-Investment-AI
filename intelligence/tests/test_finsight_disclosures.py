import unittest
from datetime import date
from app import finsight_disclosures as d
ISIN="INE009A01021"
TODAY=date(2026,12,10)

def html(row):
    meta=[["ISIN Code",ISIN],["NSE Symbol","INFY"],["Date of Filing","08-12-2026"],
          ["Disclosure under Regulation","Regulation 7 (2)"],["Revised Filing","No"]]
    head=["Type of instrument","Category of person","Securities acquired / disposed","Transaction type","Date of intimation to company"]
    def table(rows):return "<table>"+"".join("<tr>"+"".join("<td>"+v+"</td>" for v in r)+"</tr>" for r in rows)+"</table>"
    return (table(meta)+table([head,row])).encode()
def row(instrument="Equity",post="90"):
    return ["1",instrument,"","Designated Person","PRIVATE NAME","","100","0.01%","10","10000","Sell",post,"0.01%","07-12-2026","07-12-2026","Market Sale","08-12-2026","","","","","","NSE",""]

class DisclosureTests(unittest.TestCase):
    def test_pit_explicit_identity_and_reconciliation(self):
        result=d.pit_html(html(row()),ISIN,TODAY)
        self.assertTrue(result["rows"][0]["market_transaction"])
        self.assertNotIn("PRIVATE NAME",str(result))
        self.assertEqual(d.pit_html(html(row("ADR")),ISIN,TODAY)["rows"],[])
        with self.assertRaises(ValueError):d.pit_html(html(row(post="100")),ISIN,TODAY)
        with self.assertRaises(ValueError):d.pit_html(html(row()),"INE002A01018",TODAY)
    def test_bse_cover_isin_and_no_broadcast_inference(self):
        cover="BSE Limited\n08 December 2026\nISIN: "+ISIN+"\nSubject: Auditor resignation"
        result=d.bse_pdf_text(cover,ISIN,TODAY)
        self.assertEqual(result["topics"],["AUDITOR"])
        self.assertIsNone(result["publication_time"])
        multiline="Dated: 08.12.2026\nBSE Limited\nEquity ISIN "+ISIN+"\nSubject: Resignation of Statutory Auditor of\nMaterial Subsidiary of the Company\nDear Sir,\nLetter dated 07-12-2026"
        parsed=d.bse_pdf_text(multiline,ISIN,TODAY)
        self.assertEqual(parsed["document_date"],"2026-12-08")
        self.assertEqual(parsed["semantic_leads"],[{"kind":"AUDITOR_RESIGNATION_SUBJECT","scope":"SUBSIDIARY"}])
        with self.assertRaises(ValueError):d.bse_pdf_text(cover.replace(ISIN,""),ISIN,TODAY)
    def test_deal_exact_identity(self):
        header="Date of Trade,Symbol,Scrip Name,Client Name,Buy (B) / Sell (S),Quantity Traded,Trade Price / Weighted average trade price"
        values="08-Dec-2026,INFY,Infosys,Client,B,100,1000"
        self.assertEqual(d.deals_csv((header+"\n"+values).encode(),ISIN,TODAY,"BULK")["unattributed_count"],1)
        result=d.deals_csv((header+",ISIN\n"+values+","+ISIN).encode(),ISIN,TODAY,"BULK")
        self.assertEqual(result["rows"][0]["reported_value_inr"],"100000")
        self.assertNotIn("Client",str(result))
