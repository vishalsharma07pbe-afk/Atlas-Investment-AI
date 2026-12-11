import unittest
from datetime import date,datetime,timezone
from unittest.mock import patch
from app import issuer_fiscal_pdf as f,trusted_publisher_recovery as p,publisher_integration as pi

TODAY=date(2026,12,11)
NOW=datetime(2026,12,11,3,tzinfo=timezone.utc)
# Numerical layout transcription of published FY26 pages 198 and 202;
# not a downloaded PDF or live receipt.
AUDIT="Independent Auditor's Report. We have audited consolidated financial statements of Reliance Industries Limited as at 31st March, 2026. true and fair view."
INCOME="""Reliance Industries Limited
Consolidated Statement of Profit and Loss
For the year ended 31st March, 2026
(₹ in crore) 2025-26 2024-25
Revenue from Operations 25 10,75,675 9,80,136
Other Income 26 28,962 17,978
Total Income 11,04,637 9,98,114
Finance Costs 29 27,061 24,269
Depreciation / Amortisation and Depletion Expense 1 57,688 53,136
Total Expenses 9,81,475 8,92,097
Profit Before Share of Profit / (Loss) of Associates / Joint Ventures and Tax 1,23,162 1,06,017
Current Tax 13 9,736 12,758
Deferred Tax 13 17,816 12,472
Profit After Tax 95,610 80,787
Share of Profit / (Loss) of Associate and Joint Ventures 144 522
Profit for the year 95,754 81,309
"""
CASH="""Reliance Industries Limited
Consolidated Statement of Cash Flows
For the year ended 31st March, 2026
(₹ in crore) 2025-26 2024-25
Depreciation / Amortisation and Depletion Expense 57,688 53,136
Finance Costs 27,061 24,269
Sub-Total 66,062 60,887
Operating Profit before Working Capital Changes 1,89,224 1,66,904
Adjusted for:
Trade and Other Receivables (53,322) (17,837)
Inventories (20,790) 3,134
Trade and Other Payables 86,609 38,427
Sub-Total 12,497 23,724
Cash Generated from Operations 2,01,721 1,90,628
Taxes Paid (Net) (9,608) (11,925)
Net Cash Flow from Operating Activities * 1,92,113 1,78,703
Expenditure for Property, Plant and Equipment, Spectrum and Other Intangible Assets (1,22,916) (1,39,967)
"""

class IssuerFiscalPdfTests(unittest.TestCase):
    def test_actual_report_arithmetic(self):
        value=f.fiscal_reliance(AUDIT,INCOME,CASH,TODAY)
        self.assertEqual(value["facts"]["wc_total"],12497)
        self.assertEqual(value["prior_year_facts"]["wc_total"],23724)
        self.assertEqual(value["facts"]["operating_ebit_arithmetic_cr"],121261)
        self.assertFalse(value["qualified"])
        with patch("app.publisher_formats.extract_document",return_value=value):
            receipt=p.receipt(b"%PDF-fixture",{"publisher":"RELIANCE","identity":f.ISIN,"objective":"ANNUAL_AUDITED","url":f.URL},NOW,{})
        result=f.sensitivity(receipt,TODAY)
        self.assertGreater(result["models"]["FCFF"]["cash_base_cr"],0)
        self.assertFalse(result["qualified"])
        self.assertFalse(result["independently_reviewed"])
        self.assertIsNone(pi.statement(receipt,TODAY))
        self.assertIsNone(f.sensitivity(receipt,TODAY,[{"period":"2026-03-31","year_to_date":{"revenue":1}}]))
        self.assertIsNone(f.sensitivity({**receipt,"url":"https://www.ril.com/other.pdf"},TODAY))
        self.assertIsNone(f.sensitivity(receipt,TODAY,[{"period":"2027-03-31"}]))

    def test_missing_mismatched_or_wrong_scope_withheld(self):
        for data in (CASH.replace("12,497","12,498"),CASH.replace("86,609",""),CASH.replace("1,22,916","0"),
                     CASH.replace("23,724","23,725"),CASH.replace("Consolidated Statement","Standalone Statement")):
            with self.assertRaises(ValueError):f.fiscal_reliance(AUDIT,INCOME,data,TODAY)
        with self.assertRaises(ValueError):f.fiscal_reliance(AUDIT+" Qualified opinion",INCOME,CASH,TODAY)

    def test_exact_publisher_grant_discovery(self):
        root={"publisher":"RELIANCE","objective":"ANNUAL_AUDITED","identity":f.ISIN,"url":"https://www.ril.com/investors/financial-reporting","kind":"INDEX"}
        raw=('<a href="'+f.URL+'">Consolidated Financial Statements</a>').encode()
        self.assertEqual(p.discover(raw,root),[f.URL])
        self.assertFalse(p.discover(raw,{**root,"identity":"INE009A01021"}))
        self.assertFalse(p.active({**root,"root_url":root["url"],"url":f.URL,"kind":"DOCUMENT"},[]))

    def test_explicit_promoter_encumbrance_columns_only(self):
        from app.publisher_formats import reliance_aggregate_capital
        cover="L17110MH1973PLC019786 500325 RELIANCE Reliance Industries Limited Shareholding Pattern as on September 30, 2026"
        identity="Regulation 31(1)(b) September 30, 2026"
        header="Reliance Industries Limited Table I Summary Statement holding of specified securities fully paid up partly depository receipts outstanding convertible fully diluted promoter pledged non-disposal other encumbrance total number of shares encumbered"
        values=["47","671 54 96 096","0","0","671 54 96 096","50.44","671 54 96 096.00","0","671 54 96 096.00","49.62","0","671 54 96 096","50.44","0","0.00","0","0.00","0","0.00","0","0.00","0","0.00","671 54 96 096"]
        total=["Total","50 72 457","1331 27 48 854","0","21 97 89 868","1353 25 38 722","100.00","1353 25 38 722.00","0","1353 25 38 722.00","100.00","9 93 949","1353 35 32 671","100.00"]
        def parse(cells):
            return reliance_aggregate_capital([cover,identity,header+"\n(A)  Promoter & Promoter Group  "+"  ".join(cells)+"\n"+"  ".join(total)],TODAY)
        v=parse(values)
        self.assertEqual(v["promoter_shares"],6715496096)
        self.assertEqual(v["total_encumbered_shares"],0)
        self.assertIsNotNone(pi.pledge_fields(v))
        values[15]="***"
        self.assertNotIn("total_encumbered_shares",parse(values))

    def test_cross_source_working_capital_never_writes_native_packet(self):
        from app import provider_fiscal_cash as cross, automatic_company_evidence as cache, integrated_valuation as iv,nse_financial_filings as filings
        from copy import deepcopy
        values={"profit before tax":123162,"income before wc changes":189224,"change in assets":-74112,"change in liabilities":86609,"change in wc":12497,"cash flow from operations":192113}
        def points(v):return [{"period":"Mar 2025","value":v},{"period":"Mar 2026","value":v}]
        source={"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+f.ISIN+"/cash-flow","retrieved_at":NOW.isoformat()}
        report={"isin":f.ISIN,"retrieved_at":NOW.isoformat(),"sections":{"cash_flow":{"status":"AVAILABLE","source":source,"data":{"units":"crore","statement_type":"consolidated","time_period":"yearly","detail_rows":[{"name":k,"history":points(v)} for k,v in values.items()],"rows":[{"name":"operating","history":points(192113)}]}}}}
        annual={"isin":f.ISIN,"period":"2026-03-31","retrieved_at":NOW.isoformat(),"source_sha256":"a"*64,"source_url":"https://nsearchives.nseindia.com/fixture.html"}
        packet={"reported_annual_cash_inputs":{"operating_cash_cr":192113,"depreciation_cr":57688,"capex_cr":122916},"reported_annual_income":{"profit_before_tax":123162,"total_tax":27552},"reported_operating_candidates":{"operating_ebit_arithmetic_candidate_cr":121261}}
        original=deepcopy(packet)
        with patch.object(cache,"permitted",return_value=True) as allowed,patch.object(filings,"permitted",return_value=True),patch("app.qsa_financial_reconciliation.valid_annual",return_value=True),patch.object(iv,"source_bound_input_packet",return_value=packet):
            result=cross.sensitivity(annual,report,f.ISIN,NOW)
            self.assertIsNotNone(result)
            self.assertEqual(result["provider_working_capital"]["reported_cash_adjustment_cr"],12497)
            self.assertEqual(packet,original)
            self.assertFalse(result["qualified"])
            bad=deepcopy(report)
            next(x for x in bad["sections"]["cash_flow"]["data"]["detail_rows"] if x["name"]=="change in wc")["history"][1]["value"]=12498+10
            self.assertIsNone(cross.sensitivity(annual,bad,f.ISIN,NOW))
            allowed.return_value=False
            self.assertIsNone(cross.sensitivity(annual,report,f.ISIN,NOW))

    def test_cash_recovery_uses_exact_section_and_retained_annual_vintage(self):
        from app import provider_fiscal_cash as cross, automatic_company_evidence as cache
        from datetime import timedelta
        import json
        import sqlite3
        import tempfile
        from pathlib import Path
        isin=f.ISIN
        def report(stamp, value):
            return {"isin":isin,"retrieved_at":stamp.isoformat(),
                "sections":{"cash_flow":{"status":"AVAILABLE",
                    "source":{"provider":"UPSTOX","endpoint":"/v2/fundamentals/"+isin+"/cash-flow","retrieved_at":stamp.isoformat()},
                    "data":{"units":"crore","statement_type":"consolidated","time_period":"yearly",
                        "rows":[{"name":"operating","history":[{"period":"Mar 2026","value":value}]}]}}}}
        older=NOW-timedelta(days=3)
        current=report(NOW,192113)
        current["retrieved_at"]=(NOW-timedelta(hours=25)).isoformat()
        current["last_refresh_at"]=NOW.isoformat()
        with patch.object(cache,"permitted",return_value=True) as allowed:
            self.assertEqual(cross.cash_report(current,isin,NOW)["retrieved_at"],NOW.isoformat())
            self.assertIsNone(cross.cash_report(report(older,192113),isin,NOW))
            archive=cache.annual_capture(report(older,192113),isin,NOW)
            self.assertIsNotNone(archive)
            self.assertTrue(cross.cash_report(archive,isin,NOW)["historical_cache_only"])
            with tempfile.TemporaryDirectory() as folder:
                def connect():
                    db=sqlite3.connect(Path(folder)/"cache.sqlite")
                    db.row_factory=sqlite3.Row
                    return db
                from contextlib import closing
                with closing(connect()) as db, db:
                    cache._table(db)
                    db.execute("INSERT INTO automatic_company_annual_archive VALUES(?,?,?)",
                        (isin,archive["retrieved_at"],json.dumps(archive)))
                self.assertEqual(cross.cached_reports(connect,[isin],NOW)[isin]["retrieved_at"],older.isoformat())
                with closing(connect()) as db, db:
                    db.execute("INSERT INTO automatic_company_evidence VALUES(?,?,?,?,?)",
                        (isin,NOW.isoformat(),NOW.isoformat(),"PARTIAL",json.dumps(current)))
                selected=cross.cached_reports(connect,[isin],NOW)[isin]
                self.assertEqual(selected["retrieved_at"],NOW.isoformat())
                self.assertFalse(selected["historical_cache_only"])
                # Equal timestamp with contradictory content must not be selected.
                conflicting=cache.annual_capture(report(NOW,1),isin,NOW)
                with closing(connect()) as db, db:
                    db.execute("UPDATE automatic_company_annual_archive SET retrieved_at=?,payload=? WHERE isin=?",
                        (NOW.isoformat(),json.dumps(conflicting),isin))
                self.assertNotIn(isin,cross.cached_reports(connect,[isin],NOW))
                allowed.return_value=False
                self.assertEqual(cross.cached_reports(connect,[isin],NOW),{})
        stale=NOW-timedelta(days=cache.ANNUAL_HISTORY_CACHE_DAYS+1)
        with patch.object(cache,"permitted",return_value=True):
            self.assertIsNone(cache.annual_capture(report(stale,192113),isin,NOW))

    def test_fcff_cash_inputs_do_not_require_fcfe_financing_components(self):
        from app import provider_fiscal_cash as cross, integrated_valuation as iv
        from copy import deepcopy
        leaves={k:0 for k in iv.CAPEX}
        leaves.update(ppe_purchases_cr=-50,investing_cash_cr=-70,financing_cash_cr=-10,
            fx_cash_effect_cr=0,cash_open_cr=100,cash_close_cr=120,cash_movement_cr=20,
            depreciation_amortisation_cr=25)
        annual={"cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR",
            "component_sign_basis":"AS_REPORTED","operating_cash_flow_cr":100,
            "reported_components_cr":leaves}}
        self.assertIsNone(iv.reported_cash_inputs(annual))
        self.assertEqual(cross.operating_cash_inputs(annual),
            {"operating_cash_cr":100,"capex_cr":50,"depreciation_cr":25})
        for key in ("cash_close_cr","financing_cash_cr","ppe_purchases_cr"):
            bad=deepcopy(annual)
            bad["cash_flow_ytd"]["reported_components_cr"].pop(key)
            self.assertIsNone(cross.operating_cash_inputs(bad))
        bad=deepcopy(annual)
        bad["cash_flow_ytd"]["reported_components_cr"]["cash_close_cr"]=121
        self.assertIsNone(cross.operating_cash_inputs(bad))
        bad=deepcopy(annual)
        bad["cash_flow_ytd"]["reported_components_cr"]["intangible_purchases_cr"]=1
        self.assertIsNone(cross.operating_cash_inputs(bad))
