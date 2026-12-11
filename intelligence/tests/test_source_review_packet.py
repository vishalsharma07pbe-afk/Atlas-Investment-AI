import json,sys,unittest
from pathlib import Path
from datetime import date
from app import publisher_formats as f,trusted_publisher_recovery as p
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
from source_review_packet import prepare,export_local
from tempfile import TemporaryDirectory
import stat

class SourceReviewPacketTests(unittest.TestCase):
    def test_candidate_catalog_never_authorizes_and_routes_are_compatible(self):
        data=json.loads((ROOT/"docs"/"atlas-publisher-review-candidates.json").read_text())
        self.assertFalse(data["authorization_attested"])
        self.assertNotEqual(data["schema"],p.VERSION)
        for r in data["sources"]:
            self.assertIsNone(r["permission_reference"]);self.assertIsNone(r["valid_until"])
            self.assertTrue(p.valid_url(r["url"],r["publisher"]),r)
            self.assertTrue(p.compatible(r["publisher"],r["objective"],r["identity"]) or p.group_scope(r["publisher"],r["objective"],r["identity"],r["kind"]),r)

    def test_unsigned_packet_excludes_owner_data_and_missing_inputs(self):
        v={"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":"INE002A01018","annual_period":"2026-03-31",
           "sources":[{"role":"AUDITED_ANNUAL","period":"2026-03-31","sha256":"a"*64,"url":"https://www.ril.com/a.pdf"},
                {"role":"AUDITED_CAPITAL","period":"2026-03-31","sha256":"b"*64,"url":"https://www.ril.com/b.pdf"}],
           "reported_audited_capital":{"status":"RECONCILED_AUDITED_HISTORICAL_SHARE_NOTES","period":"2026-03-31",
                                       "audited_fiscal_close_shares":10000000,"source_sha256":"b"*64},
           "missing_reviews":["EXACT_SHARE_FILING_REQUIRED"],"reported_annual_cash_inputs":{"operating_cash_cr":123,"unknown_field":"DO_NOT_OUTPUT","unexpected_number":999999}}
        overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","investment_analyst":{"methodology":"INVESTMENT-ANALYST-1","stocks":[{"qualified":False,"isin":v["isin"],"automated_valuation":{"source_bound_input_packet":v}}]}}
        r=prepare(overview)
        self.assertFalse(r["signed"]);self.assertEqual(len(r["issuer_packets"]),1)
        self.assertEqual(r["issuer_packets"][0]["sources"][1]["role"],"AUDITED_CAPITAL")
        self.assertEqual(r["issuer_packets"][0]["reported_inputs"]["reported_audited_capital"]["audited_fiscal_close_shares"],10000000)
        self.assertIsNone(r["issuer_packets"][0]["reported_inputs"]["raw_close"])
        self.assertNotIn("DO_NOT_OUTPUT",json.dumps(r))
        self.assertNotIn("unexpected_number",json.dumps(r))
        self.assertEqual(r["issuer_packets"][0]["reported_inputs"]["reported_annual_cash_inputs"],{"operating_cash_cr":123})
        v["sources"][0]["url"]="https://evil.example/a.pdf"
        self.assertEqual(prepare(overview)["issuer_packets"],[])

    def test_alternate_share_review_requirement_and_financial_inputs_are_not_dropped(self):
        v={"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":"INE002A01018","annual_period":"2026-03-31",
           "sources":[{"role":"AUDITED_ANNUAL","period":"2026-03-31","sha256":"a"*64,"url":"https://www.ril.com/a.pdf"}],
           "missing_reviews":["INDEPENDENTLY_REVIEWED_ALTERNATE_SHARE_BASIS_REQUIRED"],
           "financial_sector_missing_reviews":["REVIEWED_COMMON_EQUITY_AND_REGULATORY_CAPITAL_REQUIRED","REVIEWED_COMMON_DIVIDENDS_REQUIRED"],
           "reported_parent_equity":{"parent_equity_cr":100,"noncontrolling_equity_cr":20,"total_equity_cr":120,
               "basis":"REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY","unknown":"do not output"},
           "reported_parent_dividends_cash_flow_cr":-10}
        overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","investment_analyst":{"methodology":"INVESTMENT-ANALYST-1",
            "stocks":[{"qualified":False,"isin":v["isin"],"automated_valuation":{"source_bound_input_packet":v}}]}}
        packet=prepare(overview)["issuer_packets"][0]
        self.assertEqual(len(packet["missing_reviews"]),3)
        self.assertEqual(packet["reported_inputs"]["reported_parent_equity"]["total_equity_cr"],120)
        self.assertEqual(packet["reported_inputs"]["reported_parent_equity"]["basis"],"REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY")
        self.assertEqual(packet["reported_inputs"]["reported_parent_dividends_cash_flow_cr"],-10)
        self.assertNotIn("do not output",json.dumps(packet))
        self.assertFalse(packet["qualified"])

    def test_exact_quarterly_capital_and_cash_checkpoint_arithmetic_survive_projection(self):
        from source_review_packet import project
        raw={"status":"REPORTED_FULL_CONVERSION_CAPITAL","period":"2026-09-30",
             "fully_diluted_shares":100,"outstanding_shares":90,"source_sha256":"b"*64,
             "source_url":"https://nsearchives.nseindia.com/corporate/a.html","unknown":"ignored"}
        result=project(raw)
        self.assertEqual(result["fully_diluted_shares"],100)
        self.assertEqual(result["source_sha256"],"b"*64)
        self.assertNotIn("unknown",result)
        self.assertEqual(project({"reported_cash_change_cr":-5,"tail_days":12,
            "balance_basis":"REPORTED_BORROWINGS_PLUS_LEASES"})["reported_cash_change_cr"],-5)
        self.assertEqual(project({"cash_flow_cr":10,"historical_effective_tax_percent":25})["cash_flow_cr"],10)

    def test_reliance_combined_capital_stays_research_only(self):
        cover="L17110MH1973PLC019786 500325 RELIANCE Reliance Industries Limited Shareholding Pattern as on September 30, 2026"
        identity="Regulation 31(1)(b) As on September 30, 2026"
        header="RELIANCE INDUSTRIES LIMITED Table I - Summary Statement holding of specified securities fully paid up partly depository receipts outstanding convertible fully diluted"
        table=header+"\nTotal  50 72 457  1331 27 48 854  0  21 97 89 868  1353 25 38 722  100.00  1353 25 38 722.00  0  1353 25 38 722.00  100.00  9 93 949  1353 35 32 671  100.00"
        result=f.reliance_aggregate_capital([cover,identity,table],date(2026,12,9))
        self.assertEqual(result["reported_capital"]["reported_fully_diluted_shares"],13533532671)
        self.assertEqual(result["reported_capital"]["depositary_receipt_shares"],219789868)
        self.assertFalse(result["qualified"])
        self.assertNotIn("share_capital",result)
        with self.assertRaises(ValueError):f.reliance_aggregate_capital([cover,identity,table.replace("1353 35 32 671","1353 35 32 670")],date(2026,12,9))

    def test_export_never_returns_evidence_to_console_and_refuses_overwrite(self):
        v={"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":"INE002A01018","annual_period":"2026-03-31",
           "sources":[{"role":"AUDITED_ANNUAL","period":"2026-03-31","sha256":"a"*64,"url":"https://www.ril.com/a.pdf"}],
           "missing_reviews":["EXACT_SHARE_FILING_REQUIRED"],"reported_annual_cash_inputs":{"operating_cash_cr":123}}
        overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","investment_analyst":{"methodology":"INVESTMENT-ANALYST-1","stocks":[{"qualified":False,"isin":v["isin"],"automated_valuation":{"source_bound_input_packet":v}}]}}
        with TemporaryDirectory() as d:
            root=Path(d)
            result=export_local(overview,directory=root)
            self.assertTrue(result["packet_written"])
            self.assertNotIn("INE002A01018",json.dumps(result))
            path=root/"unsigned-public-review-packet.json"
            self.assertEqual(stat.S_IMODE(path.stat().st_mode),0o600)
            saved=path.read_bytes()
            self.assertEqual(export_local(overview,directory=root)["status"],"REVIEW_PACKET_ALREADY_EXISTS")
            self.assertEqual(path.read_bytes(),saved)
        v["missing_reviews"]=["UNRECOGNIZED_CODE"]
        self.assertEqual(prepare(overview)["issuer_packets"],[])

    def test_automatic_packet_is_unsigned_idempotent_and_does_not_replace_manual(self):
        from source_review_packet import prepare_generated
        v={"status":"OFFICIAL_ISSUER_INPUT_PACKET","qualified":False,"isin":"INE002A01018","annual_period":"2026-03-31",
           "sources":[{"role":"AUDITED_ANNUAL","period":"2026-03-31","sha256":"a"*64,"url":"https://www.ril.com/a.pdf"}],"missing_reviews":["EXACT_SHARE_FILING_REQUIRED"]}
        overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","investment_analyst":{"methodology":"INVESTMENT-ANALYST-1","stocks":[{"qualified":False,"isin":v["isin"],"automated_valuation":{"source_bound_input_packet":v}}]}}
        with TemporaryDirectory() as d:
            root=Path(d)
            manual=root/"unsigned-public-review-packet.json";manual.write_text("preserve")
            assert prepare_generated(overview,directory=root)["status"]=="UNSIGNED_PACKET_PREPARED"
            assert prepare_generated(overview,directory=root)["status"]=="UNSIGNED_PACKET_ALREADY_PREPARED"
            assert manual.read_text()=="preserve"
            files=list(root.glob("unsigned-source-preparation-*.json"));assert len(files)==1
            assert json.loads(files[0].read_text())["signed"] is False
            assert stat.S_IMODE(files[0].stat().st_mode)==0o600

    def test_mandate_review_packet_contains_only_exact_public_research_targets(self):
        from source_review_packet import fund_mandate_hints,prepare_generated
        item={"identifier":"119250","isin_growth":"INF740K01PR3","nav_date":"2026-12-09","qualified":False,
              "private_field":"never export", "fund_evidence":{"benchmark_context":{
                  "benchmark":"NIFTY 100 TRI","basis":"MATCHED_LOCAL_TRI_EXPORT",
                  "tri_from_close":"2023-12-13","tri_through_close":"2026-12-09",
                  "tri_marks_sha256":"a"*64}}}
        overview={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","investment_analyst":{
            "methodology":"INVESTMENT-ANALYST-1","research_date":"2026-12-10","stocks":[],
            "funds":[{"category":"LARGE_CAP","items":[item,{**item,"identifier":"bad"}]}]}}
        hints=fund_mandate_hints(overview)
        self.assertEqual(len(hints),1)
        self.assertEqual(hints[0]["comparison_anchors"]["comparison_only_benchmark"],"NIFTY 100 TRI")
        self.assertFalse(hints[0]["signed"]);self.assertFalse(hints[0]["qualified"])
        self.assertNotIn("never export",json.dumps(hints))
        self.assertNotIn("mandate_history",hints[0])
        with TemporaryDirectory() as tmp:
            result=prepare_generated(overview,directory=Path(tmp))
            self.assertEqual(result["status"],"UNSIGNED_PACKET_PREPARED")
            self.assertEqual(result["fund_mandate_review_targets"],1)
            self.assertNotIn("119250",json.dumps(result))
        item["nav_date"]="2026-11-01"
        self.assertEqual(fund_mandate_hints(overview),[])

    def test_xbrl_hints_are_not_approved_mappings(self):
        from source_review_packet import xbrl_hints
        isin="INE002A01018"
        receipt={"identity":isin,"qualified":False,"status":"DOCUMENT_RECEIPT_ONLY","objective":"QUARTERLY_FILING","publisher":"NSE","sha256":"b"*64,"url":"https://nsearchives.nseindia.com/corporate/statement.xml",
          "structured_filing_lead":{"isin":isin,"qualified":False,"concept_candidates":[{"namespace":"urn:issuer","concept":"RevenueFromOperations","context_id":"quarter","unit_id":"money","unit_candidate":"INR_CRORE","period":{"start":"2026-07-01","end":"2026-09-30","dimensional_context":False}}]}}
        overview={"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True,"investment_analyst":{"trusted_publisher_recovery":{"status":"RESEARCH_RECEIPTS_AVAILABLE","receipts":[receipt]}}}
        hints=xbrl_hints(overview)
        self.assertEqual(len(hints),1);self.assertFalse(hints[0]["signed"]);self.assertFalse(hints[0]["qualified"])
        self.assertEqual(hints[0]["candidate_selectors"][0]["suggested_concept"],"REVENUE")
        receipt["structured_filing_lead"]["concept_candidates"][0]["unit_candidate"]="SHARES"
        self.assertEqual(xbrl_hints(overview),[])
