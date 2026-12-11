import unittest,json,tempfile,sqlite3
from datetime import date,datetime,timedelta,timezone
from unittest.mock import Mock,patch
from app import analyst_source_discovery,filing_recovery,nse_financial_filings as f,governance_review,research_documents

ISIN="INE002A01018"
TODAY=date(2026,11,27)
PERIOD=date(2026,9,30)
URL="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_209923_04112026211009_iXBRL_WEB.html"
def html(declaration="Statement on impact of audit qualification"):
    meta={"ISIN":ISIN,"Type of company":"Main Board","Class of security":"Equity",
      "Date of start of financial year":"01-04-2026","Date of end of financial year":"31-03-2027","Date of board meeting when results were approved":"04-11-2026",
      "Description of presentation currency":"INR","Level of rounding used in financial results":"Lakhs","Reporting Type":"Quarterly","Reporting Quarter":"Second quarter",
      f.SCOPE:"Consolidated","Whether results are audited or unaudited for the quarter ended":"Audited",
      "Whether results are audited or unaudited for the Year to date for current period ended/year ended":"Audited",f.DECLARATION:declaration}
    def row(cells):return "<tr>"+"".join("<td>"+v+"</td>" for v in cells)+"</tr>"
    vals={"revenue":["10,000","20,000"],"other_income":["100","200"],"total_income":["10,100","20,200"],"expenses":["8,000","16,000"],"profit_before_tax":["2,100","4,200"],"total_tax":["500","1,000"],"continuing_profit":["1,600","3,200"],"net_profit":["1,600","3,200"],"owners_profit":["1,500","3,000"]}
    income=[[f.PERIOD_START,"01-07-2026","01-04-2026"],[f.PERIOD_END,"30-09-2026","30-09-2026"],[f.SCOPE,"Consolidated","Consolidated"],[f.AUDITED,"Audited","Audited"]]+[[f.METRICS[k],*v] for k,v in vals.items()]
    cash=[[f.PERIOD_START,"01-04-2026"],[f.PERIOD_END,"30-09-2026"],[f.SCOPE,"Consolidated"],[f.AUDITED,"Audited"],["Net cash flows from (used in) operating activities","(1,000)"]]
    return ("<table>"+"".join(row([k,v]) for k,v in meta.items())+"</table><table>"+"".join(row(["",*r]) for r in income)+"</table><table>"+"".join(row(r) for r in cash)+"</table><table>"+row(["Auditor's opinion","Qualified opinion"])+"</table>").encode()

class FinancialFilingTests(unittest.TestCase):
    def test_held_exchange_filing_uses_exact_registry_without_public_selection(self):
        from contextlib import closing
        from pathlib import Path
        instant=datetime(2026,11,27,6,tzinfo=timezone.utc)
        exact={"id":7,"symbol":"EXAMPLE","isin":ISIN,"exchange":"NSE"}
        snapshot={"enabled":True,"scope":"HELD_STOCK_RESEARCH_ONLY","held_listings":[exact,
            {**exact,"id":8,"exchange":"BSE"},{**exact,"id":9,"isin":"INE009A01021","symbol":"UNCHECKED SPACE"}]}
        receipt={**f.parse(html(),ISIN,PERIOD,TODAY),"source_url":URL,"source_sha256":"a"*64,
            "acquisition_method":f.INDEX_METHOD,"index_source":f.INDEX,"index_sha256":"b"*64}
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"held.sqlite3");db.row_factory=sqlite3.Row;return db
            loader=Mock(return_value=receipt)
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=True):
                self.assertFalse(f.refresh(snapshot,connect,instant,index_loader=loader))
                self.assertFalse(f.refresh(snapshot,connect,instant,index_loader=loader,reserve_held=lambda:False))
                loader.assert_not_called()
                self.assertTrue(f.refresh(snapshot,connect,instant,index_loader=loader,reserve_held=lambda:True))
                loader.assert_called_once_with("EXAMPLE",ISIN,TODAY)
                with closing(connect()) as db:
                    self.assertEqual([(r[0],r[1]) for r in db.execute("SELECT isin,status FROM nse_financial_filings")],[(ISIN,"AVAILABLE")])

    def test_working_capital_requires_a_reported_unambiguous_signed_total(self):
        heading = ["Adjustments for changes in working capital:", ""]
        subtotal = ["Total Changes in Working Capital", "(625.50)"]
        self.assertEqual(f.cash_components([heading,subtotal])["working_capital_cash_adjustment_cr"],-6.255)
        for rows in ([heading,["Change in inventories","100"]], [heading,subtotal,subtotal],
                     [heading,subtotal,["Total working capital changes","(625.51)"]]):
            self.assertNotIn("working_capital_cash_adjustment_cr",f.cash_components(rows))

    def test_optional_operating_detail_is_exact_and_remains_unqualified(self):
        from decimal import Decimal
        income=[["Finance costs","100","500"]]
        reported={k:[Decimal(v),Decimal(v)] for k,v in {"total_income":20200,"expenses":16000,
            "profit_before_tax":4200,"other_income":200}.items()}
        cash_rows=[["Adjustments for changes in working capital","(150)"]]
        cash={"reported_components_cr":f.cash_components(cash_rows)}
        result=f.reported_operating_candidates(income,reported,cash)
        self.assertEqual(result["finance_cost_cr"],5)
        self.assertEqual(result["operating_ebit_arithmetic_candidate_cr"],45)
        self.assertEqual(result["working_capital_cash_adjustment_cr"],-1.5)
        self.assertEqual(result["working_capital_increase_arithmetic_candidate_cr"],1.5)
        self.assertFalse(result["qualified"])
        self.assertNotIn("operating_ebit_arithmetic_candidate_cr",
                         f.reported_operating_candidates(income,{**reported,"expenses":[Decimal(15000)]*2},cash))
        self.assertIsNone(f.reported_operating_candidates([],reported,None))
        self.assertEqual(f.cash_components(cash_rows+cash_rows),{})

    def test_failed_native_issuer_can_be_researched_with_empty_watchlist(self):
        with tempfile.TemporaryDirectory() as root:
            def connect():
                return sqlite3.connect(root+"/public-source.db")

            instant=datetime(2026,11,27,10,tzinfo=timezone.utc)
            with connect() as db:
                f._table(db)
                db.execute("INSERT INTO nse_financial_filings VALUES (?,?,?,?,?,'UNAVAILABLE',NULL)",
                           (ISIN,PERIOD.isoformat(),URL,instant.isoformat(),instant.isoformat()))
            report={"status":"NO_SUPPORTED_CANDIDATES","research_date":TODAY.isoformat()}
            snapshot={"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True}
            runner=Mock()
            with patch.object(f,"permitted",return_value=True),patch.object(f,"_targets",return_value=({ISIN:"EXACT"},set())),patch.object(analyst_source_discovery,"enabled",return_value=True),patch("app.ai_budgets.reserve",return_value=True):
                self.assertFalse(analyst_source_discovery.refresh(report,connect,instant,runner=runner,snapshot=snapshot))
                runner.assert_called_once()
                self.assertIn(ISIN,runner.call_args.args[0])
                self.assertFalse(analyst_source_discovery.refresh(report,connect,instant+timedelta(days=1),runner=runner))

    def test_search_lead_is_reparsed_with_exact_identity_and_shared_publisher_slot(self):
        with tempfile.TemporaryDirectory() as root:
            def connect():
                return sqlite3.connect(root+"/public-source.db")

            instant=datetime(2026,11,27,10,tzinfo=timezone.utc)
            objective="QUARTERLY_FILING"
            other="INE467B01029"
            work=research_documents.claim_search(connect,{(ISIN,objective):0,(other,objective):1},instant)
            self.assertEqual(work[:2],(ISIN,objective))
            self.assertTrue(research_documents.finish_search(connect,work,instant,"LEADS_FOUND",[URL],[URL]))
            self.assertFalse(research_documents.current(connect,[other],instant))
            next_work=research_documents.claim_search(connect,{(ISIN,objective):0,(other,objective):1},instant)
            self.assertEqual(next_work[:2],(other,objective))
            with connect() as db:
                f._table(db)
                db.execute("INSERT INTO nse_financial_filing_cooldown VALUES (1,?)",((instant+timedelta(minutes=5)).isoformat(),))
            snapshot={"scope":"PUBLIC_MARKET_RESEARCH_ONLY","enabled":True}
            loader=Mock(return_value=html())
            venues={ISIN:[{"exchange":"NSE"}]}
            with patch.object(f,"permitted",return_value=True),patch.object(analyst_source_discovery,"enabled",return_value=True),patch("app.company_venues.collect",return_value=venues):
                self.assertEqual(filing_recovery.refresh(snapshot,connect,instant,loader),(False,False))
                loader.assert_not_called()
                retry=instant+timedelta(minutes=15)
                self.assertEqual(filing_recovery.refresh(snapshot,connect,retry,loader),(True,True))
                loader.assert_called_once_with(URL)
                stored=json.loads(research_documents.current(connect,[ISIN],retry)[0][5])
                statements,conflicts=filing_recovery.current_statements(connect,{ISIN},retry)
                self.assertEqual(conflicts,set())
                self.assertEqual(statements[ISIN,False]["quarter"]["revenue"],100)
                self.assertEqual(statements[ISIN,False]["acquisition_method"],filing_recovery.STATEMENT_VERSION)
                self.assertFalse(statements[ISIN,False]["qualified"])
                self.assertEqual(filing_recovery.current_statements(connect,{ISIN},retry+timedelta(days=2)),({},set()))
                typed=analyst_source_discovery.recovered_filings([stored],[],[ISIN])
                self.assertEqual((typed[0]["period"],typed[0]["revenue_crore"],typed[0]["qualified"]),("2026-09-30",100,False))
                conflicting={"identity":ISIN,"period":"2026-09-30","status":"PARTIAL_COMPARISON","sha256":"0"*64}
                self.assertEqual(analyst_source_discovery.recovered_filings([stored],[conflicting],[ISIN]),[
                    {"identity":ISIN,"period":"2026-09-30","status":"CONFLICT_REVIEW","qualified":False}])
            with patch.object(f,"permitted",return_value=False):
                self.assertEqual(analyst_source_discovery.recovered_filings([stored],[],[ISIN]),[])
            with self.assertRaises(ValueError):
                filing_recovery._extract(html(),other,objective,URL,TODAY)
            with self.assertRaises(ValueError):
                filing_recovery._extract(html(),ISIN,"ANNUAL_AUDITED",URL,TODAY)

    def test_recovered_annual_statement_reaches_exact_public_watch_without_native_provenance(self):
        from pathlib import Path
        annual=html()
        for old,new in ((b"01-04-2026",b"01-04-2025"),(b"31-03-2027",b"31-03-2026"),
                        (b"04-11-2026",b"02-05-2026"),(b"30-09-2026",b"31-03-2026"),
                        (b"01-07-2026",b"01-01-2026"),(b"Second quarter",b"Fourth quarter")):
            annual=annual.replace(old,new)
        instant=datetime(2026,11,27,10,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"recovery.sqlite");db.row_factory=sqlite3.Row;return db
            item={"isin":ISIN,"exchange":"NSE","id":1,"symbol":"TEST","as_of":"2026-11-26"}
            snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"NSE","status":"READY","result":{
                "discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":TODAY.isoformat(),"expected_session":item["as_of"]},
                "venue_observations":[dict(item)],"horizons":{"SWING":{"candidates":[item]}}}}]}
            manifest=Path(folder)/"missing.json"
            plan=research_documents.claim_search(connect,{(ISIN,"ANNUAL_AUDITED"):1},instant)
            self.assertTrue(research_documents.finish_search(connect,plan,instant,"LEADS_FOUND",[URL],[URL]))
            with patch.object(f,"permitted",return_value=True), \
                 patch.object(f,"index_permitted",return_value=False), \
                 patch.object(analyst_source_discovery,"enabled",return_value=True), \
                 patch("app.company_venues.collect",return_value={ISIN:[{"exchange":"NSE"}]}):
                self.assertEqual(filing_recovery.refresh(snapshot,connect,instant,lambda _:annual),(True,True))
                f.attach(snapshot,connect,instant,path=manifest)
                record=item["recovered_annual_financial_evidence"]
                self.assertEqual(record["period"],"2026-03-31")
                self.assertEqual(record["cash_flow_ytd"]["period_basis"],"FULL_FISCAL_YEAR")
                self.assertEqual(record["cash_flow_ytd"]["operating_cash_flow_cr"],-10)
                self.assertFalse(record["qualified"])
                self.assertNotIn("independent_annual_financial_evidence",item)
                self.assertEqual(snapshot["independent_financial_filings"]["recovered_research_annual_companies"],1)
                with patch.object(analyst_source_discovery,"enabled",return_value=False):
                    f.attach(snapshot,connect,instant,path=manifest)
                    self.assertNotIn("recovered_annual_financial_evidence",item)

    def test_audited_income_only_receipt_survives_cash_flow_gap_without_valuation(self):
        from pathlib import Path
        instant=datetime(2026,11,27,10,tzinfo=timezone.utc)
        march=date(2026,3,31)
        annual=html()
        for old,new in ((b"01-04-2026",b"01-04-2025"),(b"31-03-2027",b"31-03-2026"),
                        (b"04-11-2026",b"02-05-2026"),(b"30-09-2026",b"31-03-2026"),
                        (b"01-07-2026",b"01-01-2026"),(b"Second quarter",b"Fourth quarter")):
            annual=annual.replace(old,new)
        evidence={**f.parse(annual,ISIN,march,TODAY,annual=True),
                  "source_url":URL,"source_sha256":"c"*64,"cash_flow_ytd":None}
        self.assertTrue(f.annual_income_valid(evidence,ISIN,march,URL,TODAY))
        self.assertFalse(f.annual_document_valid(evidence,ISIN,march,URL,TODAY))
        self.assertFalse(f.annual_income_valid({**evidence,"isin":"INE467B01029"},ISIN,march,URL,TODAY))
        corrupt={**evidence,"year_to_date":{**evidence["year_to_date"],"total_income":1}}
        self.assertFalse(f.annual_income_valid(corrupt,ISIN,march,URL,TODAY))
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"partial.sqlite")
                db.row_factory=sqlite3.Row
                return db
            snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"}
            manifest=Path(folder)/"financial-links.json"
            with patch.object(f,"permitted",return_value=True), \
                 patch.object(f,"index_permitted",return_value=False), \
                 patch.object(f,"read_manifest",return_value={}), \
                 patch.object(f,"annual_manifest",return_value={ISIN:(march,URL)}), \
                 patch.object(f,"_targets",return_value=({ISIN:None},{ISIN})):
                # Seed a recent quarter so the first eligible claim is annual.
                with connect() as db:
                    f._table(db)
                    prior=instant-timedelta(hours=1)
                    db.execute("INSERT INTO nse_financial_filings VALUES (?,?,?,?,?,'AVAILABLE',?)",
                               (ISIN,PERIOD.isoformat(),URL,prior.isoformat(),
                                (instant+timedelta(days=1)).isoformat(),
                                json.dumps({"acquisition_method":f.INDEX_METHOD,"parser_revision":f.PARSER_REVISION})))
                self.assertFalse(f.refresh(snapshot,connect,instant,path=manifest,
                                           annual_loader=lambda *_:evidence))
                self.assertEqual(f.cached_current_annuals(connect,instant,{ISIN},path=manifest),{})
                with connect() as db:
                    result=f.partial_annual_rows(db,instant,TODAY,{}, {ISIN:(march,URL)},False,identities={ISIN})
                    self.assertEqual(result[ISIN]["status"],"REPORTED_AUDITED_INCOME_ONLY")
                    self.assertFalse(result[ISIN]["cash_flow_valuation_eligible"])
                    self.assertNotIn("cash_flow_ytd",result[ISIN])
                    # Exercise the actual retained projection through the real downstream validator.
                    from app import qsa_financial_reconciliation as qsa
                    retained=result[ISIN]
                    self.assertTrue(f.annual_income_valid(retained,ISIN,march,URL,TODAY))
                    self.assertTrue(qsa.valid_annual(retained,ISIN,TODAY))
                    reconciled=qsa.reconcile({},[retained],ISIN,TODAY)
                    self.assertEqual(reconciled["status"],"ISSUER_REPORTED_ONLY")
                    self.assertEqual(reconciled["issuer_fact_basis"],"AUDITED_INCOME_ONLY")
                    self.assertIn("REVENUE",reconciled["issuer_facts"])
                    self.assertNotIn("OPERATING_CASH_FLOW",reconciled["issuer_facts"])
                    self.assertFalse(reconciled["qualified"])
                    self.assertFalse(qsa.valid_annual({**retained,"cash_flow_valuation_eligible":True},ISIN,TODAY))
                    self.assertFalse(qsa.valid_annual({**retained,"year_to_date_audit_status":"Unaudited"},ISIN,TODAY))
                    self.assertEqual(f.partial_annual_rows(db,instant,TODAY,{}, {},False,identities={ISIN}),{})
                    self.assertEqual(f.partial_annual_rows(db,instant+timedelta(days=8),TODAY,{}, {ISIN:(march,URL)},False,identities={ISIN}),{})

    def test_annual_balance_sheet_reconciles_sections_and_preserves_absence(self):
        start=date(2025,4,1);end=date(2026,3,31)
        rows=[[f.PERIOD_START,"01-04-2025"],[f.PERIOD_END,"31-03-2026"],[f.SCOPE,"Consolidated"],
              [f.AUDITED,"Audited"],["","Cash and cash equivalents","100"],["","Total assets","1200"],
              ["","Total equity","500"],["","Non-current liabilities",""],["","Borrowings, non-current","200"],
              ["1","Lease Liabilities","15"],["","Total non-current liabilities","400"],
              ["","Current liabilities",""],["","Borrowings, current","75"],["1","Lease Liabilities","10"],
              ["","Total current liabilities","300"],["","Total liabilities","700"],["","Total equity and liabilites","1200"]]
        valid=f.annual_balance_sheet([rows],start,end)
        self.assertEqual(valid["borrowings_plus_leases_cr"],3)
        self.assertEqual(valid["cash_equivalents_cr"],1)
        for invalid in (rows[:8]+rows[9:],rows+[rows[-1]],rows[:-1]+[["","Total equity and liabilites","1100"]]):
            self.assertIsNone(f.annual_balance_sheet([invalid],start,end))
        self.assertIsNone(f.annual_balance_sheet([rows,rows],start,end))
        self.assertIsNone(f.annual_balance_sheet([rows],start,PERIOD))

    def test_interim_balance_keeps_its_audit_basis(self):
        rows=[[f.PERIOD_START,"01-04-2026"],[f.PERIOD_END,"30-09-2026"],[f.SCOPE,"Consolidated"],
              [f.AUDITED,"Unaudited"],["Cash and cash equivalents","100"],["Total assets","1200"],
              ["Total equity","500"],["Non-current liabilities",""],["Borrowings, non-current","200"],
              ["Lease Liabilities","15"],["Total non-current liabilities","400"],["Current liabilities",""],
              ["Borrowings, current","75"],["Lease Liabilities","10"],["Total current liabilities","300"],
              ["Total liabilities","700"],["Total equity and liabilities","1200"]]
        balance=("<table>"+"".join("<tr>"+"".join(f"<td>{cell}</td>" for cell in row)+"</tr>" for row in rows)+"</table>").encode()
        interim=html("Not applicable").replace(b">Audited<",b">Unaudited<")+balance
        out=f.parse(interim,ISIN,PERIOD,TODAY)
        self.assertEqual(out["interim_balance_sheet"]["borrowings_plus_leases_cr"],3)
        self.assertEqual(out["interim_balance_sheet"]["cash_equivalents_cr"],1)
        self.assertEqual(out["year_to_date_audit_status"],"Unaudited")
        self.assertIsNone(f.parse(interim.replace(balance,balance.replace(b"Unaudited",b"Audited")),ISIN,PERIOD,TODAY)["interim_balance_sheet"])
    def test_current_publisher_alias_and_unaudited_declaration(self):
        current=URL.replace(".com/",".in/")
        self.assertTrue(f.valid_url(current))
        self.assertFalse(f.valid_url(current.replace(".in/",".in.example/")))
        quarterly=html("Not applicable").replace(b">Audited<",b">Unaudited<")
        self.assertEqual(f.parse(quarterly,ISIN,PERIOD,TODAY)["audit_opinion"],"NOT_ESTABLISHED")
        with self.assertRaisesRegex(ValueError,"FINANCIAL_AUDIT_DECLARATION"):
            f.parse(html("Not applicable"),ISIN,PERIOD,TODAY)
    def test_blank_parent_attribution_preserves_consolidated_total(self):
        payload=html().replace(b"<td>1,500</td><td>3,000</td>", b"<td></td><td></td>")
        result=f.parse(payload,ISIN,PERIOD,TODAY)
        self.assertIsNone(result["quarter"]["owners_profit"])
        self.assertEqual(result["year_to_date"]["net_profit"],32)
        with self.assertRaises(ValueError):
            f.parse(payload.replace(b"<td>1,600</td><td>3,200</td>",b"<td></td><td></td>"),ISIN,PERIOD,TODAY)
    def test_consolidated_quarter_and_ytd_and_audit(self):
        e=f.parse(html(),ISIN,PERIOD,TODAY)
        self.assertEqual(e["quarter"]["revenue"],100)
        self.assertEqual(e["year_to_date"]["revenue"],200)
        self.assertEqual(e["audit_opinion"],"QUALIFIED_OPINION")
        self.assertEqual(e["cash_flow_ytd"]["operating_cash_flow_cr"],-10)
        self.assertEqual(e["year_to_date"]["owners_profit"],30)
        row={"isin":ISIN,"exchange":"NSE","independent_financial_evidence":{**e,"status":"REPORTED_CONSOLIDATED_FILING"}}
        decision=governance_review.assess(row,{},TODAY)
        self.assertIn("ISSUER_REPORTED_AUDIT_QUALIFICATION_REVIEW",decision["findings"])
        self.assertIn("POSITIVE_PROFIT_NEGATIVE_OPERATING_CASH_FLOW_REVIEW",decision["findings"])
        self.assertFalse(decision["clearance_verified"])
    def test_cash_flow_components_preserve_signs_and_missing_fields(self):
        original=html()
        extra=b"<tr><td>Purchase of property, plant and equipment</td><td>1,500</td></tr><tr><td>Repayments of borrowings</td><td>(200)</td></tr><tr><td>Proceeds from borrowings</td><td>400</td></tr><tr><td>Purchase of intangible assets</td><td>0</td></tr>"
        payload=original.replace(b"<tr><td>Net cash flows from (used in) operating activities</td>",extra+b"<tr><td>Net cash flows from (used in) operating activities</td>")
        cash=f.parse(payload,ISIN,PERIOD,TODAY)["cash_flow_ytd"]
        self.assertEqual(cash["reported_components_cr"],{"ppe_purchases_cr":15,"borrowing_repayments_cr":-2,"borrowing_proceeds_cr":4,"intangible_purchases_cr":0})
        self.assertEqual(cash["period_basis"],"PARTIAL_FISCAL_YEAR")
        self.assertEqual(cash["component_sign_basis"],"AS_REPORTED")
        self.assertNotIn("lease_payments_cr",cash["reported_components_cr"])
        duplicate=payload.replace(extra,extra+extra)
        self.assertEqual(f.parse(duplicate,ISIN,PERIOD,TODAY)["cash_flow_ytd"]["reported_components_cr"],{})
        self.assertIsNone(f.parse(payload.replace(b"<td>01-04-2026</td></tr><tr><td>Date of end of reporting period</td>",b"<td>01-07-2026</td></tr><tr><td>Date of end of reporting period</td>"),ISIN,PERIOD,TODAY)["cash_flow_ytd"])

    def test_explicit_cash_fx_ignores_only_unique_publisher_heading(self):
        label=f.CASH_COMPONENT_LABELS["fx_cash_effect_cr"]
        heading=[label,""]
        value=["",label,"(46.00)"]
        self.assertEqual(f.cash_components([heading,value]),{"fx_cash_effect_cr":-.46})
        self.assertEqual(f.cash_components([heading,[label,"0.00"]]),{"fx_cash_effect_cr":0})
        for rows in ([heading],[value,heading],[heading,value,value],[heading,heading,value]):
            self.assertNotIn("fx_cash_effect_cr",f.cash_components(rows))

    def test_reported_capital_and_eps_do_not_infer_share_count(self):
        extra=b"<tr><td>Paid-up equity share capital</td><td>1000</td><td>1000</td></tr><tr><td>Face value of equity share capital</td><td>10</td><td>10</td></tr><tr><td>Diluted earnings (loss) per share from continuing operations</td><td>2</td><td>3</td></tr>"
        payload=html().replace(b"</table><table><tr><td>Date of start of reporting period</td>",extra+b"</table><table><tr><td>Date of start of reporting period</td>")
        e=f.parse(payload,ISIN,PERIOD,TODAY)["reported_share_inputs"]
        self.assertEqual(e["paid_up_equity_capital_cr"],{"quarter":10,"year_to_date":10})
        self.assertEqual(e["face_value_inr"]["quarter"],10)
        self.assertEqual(e["diluted_eps_continuing_inr"]["year_to_date"],3)
        self.assertNotIn("diluted_shares_cr",e)
        changed=payload.replace(b"<td>1000</td><td>1000</td>",b"<td>1000</td><td>2000</td>")
        self.assertNotIn("paid_up_equity_capital_cr",f.parse(changed,ISIN,PERIOD,TODAY)["reported_share_inputs"])

    def test_invalid_identity_period_scope_reconciliation(self):
        for payload in (html().replace(ISIN.encode(),b"INE009A01021"),html().replace(b"30-09-2026",b"30-06-2026"),html().replace(b"Consolidated",b"Standalone"),html().replace(b"10,100",b"10,900")):
            with self.assertRaises(ValueError):f.parse(payload,ISIN,PERIOD,TODAY)
    def test_links_only_and_same_period_comparison(self):
        r={"isin":ISIN,"period":PERIOD.isoformat(),"url":URL}
        self.assertEqual(f.manifest(json.dumps([r]).encode(),TODAY),{ISIN:(PERIOD,URL)})
        for rows in ([r,r],[{**r,"url":"https://example.org/file.html"}],[{**r,"amount":100}]):
            with self.assertRaises(ValueError):f.manifest(json.dumps(rows).encode(),TODAY)
        e=f.parse(html(),ISIN,PERIOD,TODAY)
        company={"isin":ISIN,"quarterly_financials":{"latest_period":PERIOD.isoformat(),"items":[{"metric":"revenue","latest_value":102}]}}
        self.assertEqual(f.compare(e,company)["status"],"REVENUE_DIFFERENCE_REVIEW")
        company["quarterly_financials"]["items"][0]["latest_value"]=100.5
        self.assertEqual(f.compare(e,company)["status"],"WITHIN_ILLUSTRATIVE_TOLERANCE")
        company["quarterly_financials"]["latest_period"]="2026-06-30"
        self.assertEqual(f.compare(e,company)["status"],"NOT_COMPARABLE")

    def test_candidate_index_needs_complete_latest_unambiguous_consolidated_record(self):
        row={"symbol":"TEST","qe_Date":"30-Sep-2026","consolidated":"Consolidated","ixbrl":URL}
        def payload(rows,count=None):return {"data":rows,"page":0,"totalCount":len(rows) if count is None else count}
        self.assertEqual(f.select_index(payload([row]),"TEST",TODAY),(PERIOD,URL))
        alternate="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_209924_04112026211009_iXBRL_WEB.html"
        for data in (payload([row],2),payload([row,{**row,"ixbrl":alternate}]),payload([{**row,"symbol":"OTHER"}]),
                     payload([{**row,"consolidated":"Standalone"}]),payload([{**row,"ixbrl":"https://evil.test/a"}])):
            with self.assertRaises(ValueError):f.select_index(data,"TEST",TODAY)

    def test_complete_paginated_index_requires_stable_total_and_distinct_pages(self):
        from unittest.mock import patch
        from hashlib import sha256
        rows=[{"symbol":"TEST","qe_Date":"30-Sep-2026","consolidated":"Standalone","id":i}
              for i in range(40)]
        last={"symbol":"TEST","qe_Date":"30-Sep-2026","consolidated":"Consolidated","ixbrl":URL}
        first={"page":1,"totalCount":41,"data":rows}
        second={"page":2,"totalCount":41,"data":[last]}
        encode=lambda value:json.dumps(value).encode()
        with patch.object(f,"fetch",side_effect=[encode(first),encode(second)]) as fetch:
            index,digest=f.complete_index(None,"TEST")
            self.assertEqual(f.select_index(index,"TEST",TODAY),(PERIOD,URL))
            self.assertEqual(len(digest),64)
            self.assertEqual(fetch.call_args_list[1].args[2]["page"],2)
        for bad in ({**second,"page":1},{**second,"totalCount":42},
                    {**second,"data":[rows[0]]},{**second,"data":[]}):
            with patch.object(f,"fetch",side_effect=[encode(first),encode(bad)]):
                with self.assertRaises(ValueError):f.complete_index(None,"TEST")
        single=encode({"page":0,"totalCount":1,"data":[last]})
        with patch.object(f,"fetch",return_value=single):
            self.assertEqual(f.complete_index(None,"TEST")[1],sha256(single).hexdigest())

    def test_exact_historical_anchors_recover_current_scenario_without_backdating(self):
        self._check_historical_anchor()

    def test_held_history_requires_private_reservation_and_prefers_same_quarter(self):
        self._check_historical_anchor(held=True)

    def test_unavailable_historical_document_backs_off_to_a_cap_without_blocking(self):
        self._check_historical_anchor(held=True,unavailable=True)

    def test_unavailable_wait_doubles_to_a_cap_and_ignores_publisher_refusals(self):
        from app.nse_financial_filings import unavailable_wait
        days=[unavailable_wait(0,False).days]
        for _ in range(6):days.append(unavailable_wait(days[-1]*86400,False).days)
        self.assertEqual(days,[1,2,4,8,14,14,14])
        self.assertEqual(unavailable_wait(8*86400,True).days,1)

    def _check_historical_anchor(self,held=False,unavailable=False):
        from pathlib import Path
        from unittest.mock import patch
        from app import issuer_filing_lifecycle as life,official_earnings_validation as official
        instant=datetime(2026,11,27,5,tzinfo=timezone.utc)
        item={"isin":ISIN,"exchange":"NSE","id":1,"symbol":"TEST","as_of":"2026-11-26"}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","research_date":TODAY.isoformat(),
            "sections":[{"section":"NSE","status":"READY","result":{
            "discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":TODAY.isoformat(),
                "expected_session":item["as_of"]},"venue_observations":[dict(item)],
            "horizons":{"SWING":{"candidates":[item]}}}}]}
        if held:
            snapshot={"enabled":True,"scope":"HELD_STOCK_RESEARCH_ONLY","held_listings":[item]}
        prior_url=URL.replace("_209923_","_209924_")
        target_url=URL.replace("_209923_","_209925_")
        trailing_url=URL.replace("_209923_","_209926_")
        rows=[{"symbol":"TEST","qe_Date":day,"consolidated":"Consolidated","ixbrl":url}
              for day,url in (("30-Sep-2026",URL),("30-Sep-2025",prior_url),("31-Dec-2025",target_url),
                              ("31-Mar-2026",trailing_url))]
        index={"page":1,"totalCount":len(rows),"data":rows}
        leads=f.historical_index_leads(index,"TEST",TODAY,PERIOD)
        self.assertEqual(leads,{"2025-09-30":prior_url,"2025-12-31":target_url,"2026-03-31":trailing_url})
        current={**f.parse(html(),ISIN,PERIOD,TODAY),"source_url":URL,"source_sha256":"a"*64,
            "acquisition_method":f.INDEX_METHOD,"index_source":f.INDEX,"index_sha256":"b"*64,
            "historical_document_leads":leads,"audit_opinion":"NOT_ESTABLISHED",
            "quarter":{"revenue":110,"net_profit":110}}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"history.db");db.row_factory=sqlite3.Row;return db
            manifest=Path(d)/"missing.json"
            def loader(isin,period,url,today):
                amount=100 if period.month==9 else 120
                return {**current,"isin":isin,"period":period.isoformat(),"source_url":url,
                    "source_sha256":{9:"c",12:"d",3:"e"}[period.month]*64,
                    "board_approval_date":(period+timedelta(days=20)).isoformat(),
                    "quarter":{"revenue":amount,"net_profit":amount}}
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=True):
                self.assertTrue(f.refresh(snapshot,connect,instant,path=manifest,index_loader=lambda *a:current,
                                          reserve_held=lambda:True))
                first=instant+timedelta(minutes=15)
                if unavailable:
                    def missing(*args):raise ValueError("document not published")
                    waits=[];at=first
                    for _ in range(6):
                        with connect() as db:      # the current receipt is re-observed daily in production; keep it inside its 7 day window
                            db.execute("UPDATE nse_financial_filings SET attempted_at=?",((at-timedelta(hours=3)).isoformat(),))
                        self.assertEqual(f.refresh_historical(snapshot,connect,at,path=manifest,loader=missing,
                                                             reserve_held=lambda:True),(True,False))
                        with connect() as db:
                            row=db.execute("SELECT attempted_at,next_due,status FROM nse_historical_quarter_attempts").fetchone()
                        self.assertEqual(row["status"],"UNAVAILABLE")
                        wait=datetime.fromisoformat(row["next_due"])-datetime.fromisoformat(row["attempted_at"])
                        waits.append(wait.days)
                        with connect() as db:
                            db.execute("UPDATE nse_financial_filings SET attempted_at=?",((at+wait-timedelta(hours=3)).isoformat(),))
                        self.assertEqual(f.refresh_historical(snapshot,connect,at+wait-timedelta(hours=2),path=manifest,loader=missing,
                                                             reserve_held=lambda:True),(False,False),"not retried before it is due")
                        at=at+wait+timedelta(hours=1)
                    self.assertEqual(waits,[1,2,4,8,14,14])
                    return
                if held:
                    self.assertEqual(f.refresh_historical(snapshot,connect,first,path=manifest,loader=loader),(False,False))
                    self.assertEqual(f.refresh_historical(snapshot,connect,first,path=manifest,loader=loader,
                                                         reserve_held=lambda:False),(False,False))
                def recover(at):
                    return f.refresh_historical(snapshot,connect,at,path=manifest,loader=loader,
                                                reserve_held=lambda:True)
                self.assertEqual(recover(first),(True,True))
                if held:
                    receipt=f.cached_current_quarters(connect,first,{ISIN},path=manifest)[ISIN]
                    comparison=official.quarter_comparisons(connect,receipt,first)
                    self.assertEqual(comparison["prior_period"],"2025-09-30")
                    self.assertEqual(comparison["items"][0]["year_over_year_growth_percent"],10)
                    return
                self.assertEqual(recover(first+timedelta(minutes=15)),(False,False))
                second=first+timedelta(hours=1)
                self.assertEqual(recover(second),(True,True))
                receipts=f.cached_current_quarters(connect,second,{ISIN},path=manifest)
                comparison=official.quarter_comparisons(connect,receipts[ISIN],second)
                self.assertEqual(comparison["prior_period"],"2025-09-30")
                self.assertEqual(comparison["source_hashes"]["2025-09-30"],"c"*64)
                self.assertEqual(comparison["items"][0]["year_over_year_growth_percent"],10)
                with connect() as db:
                    scenario=official.freeze(db,receipts[ISIN],second)
                    self.assertEqual(scenario["metrics"]["revenue"]["persistence_amount_cr"],132)
                    self.assertFalse(scenario["qualified"])
                    stored=db.execute("SELECT observed_at,payload FROM issuer_filing_versions WHERE period='2025-09-30'").fetchone()
                    self.assertEqual(stored["observed_at"],first.isoformat())
                    self.assertEqual(json.loads(stored["payload"])["status"],"HISTORICAL_ANCHOR_OBSERVED")
                    with patch.object(f,"index_permitted",return_value=False):
                        self.assertIsNone(official.freeze(db,receipts[ISIN],second))
                third=second+timedelta(hours=1)
                self.assertEqual(recover(third),(True,True))
                with connect() as db:
                    stored=db.execute("SELECT observed_at FROM issuer_filing_versions WHERE period='2026-03-31'").fetchone()
                    self.assertEqual(stored["observed_at"],third.isoformat())
                self.assertEqual(recover(third+timedelta(hours=1)),(False,False))

    def test_public_index_refresh_and_private_read_only_reuse(self):
        from datetime import datetime,timezone,timedelta
        from pathlib import Path
        from unittest.mock import patch
        import sqlite3
        instant=datetime(2026,11,27,5,tzinfo=timezone.utc)
        item={"isin":ISIN,"exchange":"NSE","id":1,"symbol":"TEST","as_of":"2026-11-26"}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"NSE","status":"READY","result":{
            "discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":TODAY.isoformat(),"expected_session":item["as_of"]},
            "venue_observations":[dict(item)],"horizons":{"SWING":{"candidates":[item]}}}}]}
        result={**f.parse(html(),ISIN,PERIOD,TODAY),"source_url":URL,"source_sha256":"a"*64,
                "acquisition_method":f.INDEX_METHOD,"index_source":f.INDEX,"index_sha256":"b"*64}
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"research.db";manifest=Path(d)/"not-present.json"
            def connect():
                c=sqlite3.connect(db);c.row_factory=sqlite3.Row;return c
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=True):
                with patch.object(f,"discover",side_effect=AssertionError("Unexpected network")):
                    self.assertTrue(f.refresh(snapshot,connect,instant,path=manifest,index_loader=lambda *args:result))
                    f.attach(snapshot,connect,instant,path=manifest)
                    self.assertEqual(item["independent_financial_evidence"]["acquisition_method"],f.INDEX_METHOD)
                    self.assertEqual(item["issuer_filing_events"][0]["status"],"FIRST_OBSERVED_FILING")
                    self.assertEqual(item["issuer_filing_events"][0]["source_sha256"],result["source_sha256"])
                    f.attach(snapshot,connect,instant+timedelta(hours=25),path=manifest)
                    self.assertNotIn("independent_financial_evidence",item)
                    self.assertNotIn("issuer_filing_events",item)
                    with connect() as c:
                        old={k:v for k,v in result.items() if k!="parser_revision"}
                        c.execute("UPDATE nse_financial_filings SET payload=? WHERE isin=?",(json.dumps(old),ISIN))
                    self.assertTrue(f.refresh(snapshot,connect,instant+timedelta(hours=5),path=manifest,index_loader=lambda *args:self.fail("Early parser repair")))
                    renewed=[]
                    def repair(*args):
                        renewed.append(args)
                        return result
                    self.assertTrue(f.refresh(snapshot,connect,instant+timedelta(hours=6),path=manifest,index_loader=repair))
                    self.assertEqual(len(renewed),1)
                    self.assertEqual(f.cached_current_quarters(connect,instant+timedelta(hours=6),{ISIN},path=manifest)[ISIN]["parser_revision"],f.PARSER_REVISION)
                    snapshot["scope"]="PRIVATE"
                    self.assertFalse(f.refresh(snapshot,connect,instant+timedelta(days=2),path=manifest,index_loader=lambda *args:self.fail("Private selection cannot acquire")))
                with patch.object(f,"index_permitted",return_value=False):
                    f.attach(snapshot,connect,instant,path=manifest)
                    self.assertNotIn("independent_financial_evidence",item)

    def test_broad_public_acquisition_without_shortlist_and_publisher_cooldown(self):
        from datetime import datetime,timezone,timedelta
        from pathlib import Path
        from unittest.mock import patch
        import sqlite3,httpx
        instant=datetime(2026,11,27,5,tzinfo=timezone.utc)
        ids=[ISIN,"INE009A01021"]
        items=[{"isin":isin,"exchange":"NSE","id":i+1,"symbol":"TEST"+str(i),"as_of":"2026-11-26"} for i,isin in enumerate(ids)]
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"NSE","status":"READY","result":{
            "discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":TODAY.isoformat(),"expected_session":"2026-11-26"},
            "venue_observations":items,"company_research_universe":items,"eligible_count":2,"horizons":{}}}]}
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"research.db");db.row_factory=sqlite3.Row;return db
            manifest=Path(d)/"missing.json";calls=[]
            def denied(symbol,isin,today):
                calls.append((symbol,isin))
                httpx.Response(429,request=httpx.Request("GET",f.INDEX),headers={"Retry-After":"86400"}).raise_for_status()
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=True):
                self.assertFalse(f.refresh(snapshot,connect,instant,path=manifest,index_loader=denied))
                self.assertEqual(calls,[("TEST0",ISIN)])
                self.assertFalse(f.refresh(snapshot,connect,instant+timedelta(hours=7),path=manifest,index_loader=lambda *a:self.fail("publisher cooldown")))
                with connect() as db:
                    self.assertEqual(db.execute("SELECT blocked_until FROM nse_financial_filing_cooldown").fetchone()[0],(instant+timedelta(days=1)).isoformat())
                snapshot["scope"]="PRIVATE"
                self.assertEqual(f._targets(snapshot,instant,{})[0],{})
                snapshot["scope"]="PUBLIC_MARKET_RESEARCH_ONLY"
                snapshot["sections"][0]["status"]="STALE"
                self.assertEqual(f._targets(snapshot,instant,{})[0],{})

    def test_annual_index_and_separate_acquisition_do_not_replace_latest_quarter(self):
        from datetime import datetime,timezone,timedelta
        from pathlib import Path
        from unittest.mock import patch
        import sqlite3
        instant=datetime(2026,11,27,5,tzinfo=timezone.utc)
        march=date(2026,3,31)
        annual_url="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_209924_04112026211009_iXBRL_WEB.html"
        latest={"symbol":"TEST","qe_Date":"30-Sep-2026","consolidated":"Consolidated","ixbrl":URL}
        annual_index={**latest,"qe_Date":"31-Mar-2026","ixbrl":annual_url}
        index={"data":[latest,annual_index],"page":0,"totalCount":2}
        self.assertEqual(f.select_index(index,"TEST",TODAY),(PERIOD,URL))
        self.assertEqual(f.select_index(index,"TEST",TODAY,annual=True),(march,annual_url))
        with self.assertRaises(ValueError):f.select_index({**index,"data":[latest,annual_index,{**annual_index,"ixbrl":URL}],"totalCount":3},"TEST",TODAY,annual=True)
        item={"isin":ISIN,"exchange":"NSE","id":1,"symbol":"TEST","as_of":"2026-11-26"}
        snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY","sections":[{"section":"NSE","status":"READY","result":{
            "discovery_coverage":{"calendar_status":"PUBLISHED_SESSION","calendar_checked_on":TODAY.isoformat(),"expected_session":item["as_of"]},
            "venue_observations":[dict(item)],"horizons":{"SWING":{"candidates":[item]}}}}]}
        result={**f.parse(html(),ISIN,PERIOD,TODAY),"source_url":URL,"source_sha256":"a"*64,"acquisition_method":f.INDEX_METHOD,"index_source":f.INDEX,"index_sha256":"b"*64,
            "annual_document_lead":{"period":march.isoformat(),"source_url":annual_url}}
        annual={**result,"period":march.isoformat(),"source_url":annual_url,"source_sha256":"c"*64,
            "year_to_date_start":"2025-04-01","year_to_date_audit_status":"Audited","cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR","component_sign_basis":"AS_REPORTED","operating_cash_flow_cr":100}}
        self.assertTrue(f.annual_document_valid(annual,ISIN,march,annual_url,TODAY))
        self.assertFalse(f.annual_document_valid({**annual,"year_to_date_audit_status":"Unaudited"},ISIN,march,annual_url,TODAY))
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"research.db");db.row_factory=sqlite3.Row;return db
            manifest=Path(d)/"missing.json"
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=True):
                self.assertTrue(f.refresh(snapshot,connect,instant,path=manifest,index_loader=lambda *a:result))
                later=instant+timedelta(minutes=15)
                self.assertTrue(f.refresh(snapshot,connect,later,path=manifest,index_loader=lambda *a:self.fail("quarter not due"),annual_loader=lambda *a:annual))
                f.attach(snapshot,connect,later,path=manifest)
                self.assertEqual(item["independent_financial_evidence"]["period"],PERIOD.isoformat())
                self.assertEqual(item["independent_annual_financial_evidence"]["period"],march.isoformat())
                self.assertFalse(item["independent_annual_financial_evidence"]["qualified"])
                # An old successful quarter remains a valid annual lead for
                # 30 days, independently of its current quarter display.
                old_quarter=instant-timedelta(days=8)
                with connect() as db:
                    db.execute("UPDATE nse_financial_filings SET attempted_at=? WHERE isin=?",
                        (old_quarter.isoformat(),ISIN))
                self.assertEqual(f.cached_current_quarters(connect,later,{ISIN},path=manifest),{})
                self.assertEqual(f.cached_current_annuals(connect,later,{ISIN},path=manifest)[ISIN]["source_sha256"],"c"*64)
                f.attach(snapshot,connect,later,path=manifest)
                self.assertNotIn("independent_financial_evidence",item)
                self.assertEqual(item["independent_annual_financial_evidence"]["period"],march.isoformat())
                with connect() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM nse_annual_financial_filings").fetchone()[0],1)
                with patch.object(f,"index_permitted",return_value=False):
                    f.attach(snapshot,connect,later,path=manifest)
                    self.assertNotIn("independent_annual_financial_evidence",item)

    def test_index_retains_annual_lead_when_latest_quarter_is_unusable(self):
        from datetime import datetime, timezone, timedelta
        from pathlib import Path
        from unittest.mock import patch
        import sqlite3
        instant = datetime(2026,11,27,5,tzinfo=timezone.utc)
        march = date(2026,3,31)
        index = {"page": 1, "totalCount": 2, "data": [
            {"symbol": "TEST", "qe_Date": "30-Sep-2026", "consolidated": "Standalone"},
            {"symbol": "TEST", "qe_Date": "31-Mar-2026", "consolidated": "Consolidated", "ixbrl": URL}]}
        candidate = {"isin": ISIN, "exchange": "NSE", "id": 1, "symbol": "TEST", "as_of": "2026-11-26"}
        snapshot = {"enabled": True, "scope": "PUBLIC_MARKET_RESEARCH_ONLY",
                    "sections": [{"section": "NSE", "status": "READY", "result": {
                        "discovery_coverage": {"calendar_status": "PUBLISHED_SESSION",
                                               "calendar_checked_on": TODAY.isoformat(),
                                               "expected_session": candidate["as_of"]},
                        "venue_observations": [dict(candidate)], "horizons": {"SWING": {"candidates": [candidate]}}}}]}
        annual = {"isin": ISIN, "period": march.isoformat(), "source_url": URL, "source_sha256": "c"*64,
                  "scope": "CONSOLIDATED", "units": "INR_CRORE", "year_to_date_start": "2025-04-01",
                  "year_to_date_audit_status": "Audited",
                  "cash_flow_ytd": {"period_basis": "FULL_FISCAL_YEAR", "component_sign_basis": "AS_REPORTED",
                                    "operating_cash_flow_cr": 100}}
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db = sqlite3.connect(Path(folder) / "research.db")
                db.row_factory = sqlite3.Row
                return db
            path = Path(folder) / "financial-links.json"
            with patch.object(f, "permitted", return_value=True), patch.object(f, "index_permitted", return_value=True), \
                    patch.object(f, "fetch", return_value=json.dumps(index).encode()) as fetched:
                self.assertFalse(f.refresh(snapshot, connect, instant, path=path))
                later = instant + timedelta(minutes=15)
                path.with_name("annual-financial-links.json").write_text("[invalid")
                rotated = {**snapshot, "sections": []}
                self.assertFalse(f.refresh({**rotated,"scope":"OWNER_LOCAL"}, connect, later, path=path,
                                           annual_loader=lambda *args:self.fail("private acquisition")))
                self.assertTrue(f.refresh(rotated, connect, later, path=path, annual_loader=lambda *args: annual))
                fetched.assert_called_once()
                f.attach(snapshot, connect, later, path)
                self.assertNotIn("independent_financial_evidence", candidate)
                self.assertEqual(candidate["independent_annual_financial_evidence"]["acquisition_method"], f.ANNUAL_INDEX_METHOD)
                with connect() as db:
                    db.execute("UPDATE nse_annual_financial_filings SET payload=json_set(payload,'$.index_sha256',?)", ("d"*64,))
                f.attach(snapshot, connect, later, path)
                self.assertNotIn("independent_annual_financial_evidence", candidate)

    def test_explicit_annual_archive_is_independent_of_quarter_and_revocable(self):
        from datetime import datetime, timezone, timedelta
        from pathlib import Path
        from unittest.mock import patch
        import sqlite3
        instant = datetime(2026,11,27,5,tzinfo=timezone.utc)
        march = date(2026,3,31)
        candidate = {"isin": ISIN, "exchange": "NSE", "id": 1, "symbol": "TEST", "as_of": "2026-11-26"}
        snapshot = {"enabled": True, "scope": "PUBLIC_MARKET_RESEARCH_ONLY",
                    "sections": [{"section": "NSE", "status": "READY", "result": {
                        "discovery_coverage": {"calendar_status": "PUBLISHED_SESSION",
                                               "calendar_checked_on": TODAY.isoformat(),
                                               "expected_session": candidate["as_of"]},
                        "venue_observations": [dict(candidate)], "horizons": {"SWING": {"candidates": [candidate]}}}}]}
        annual = {"isin": ISIN, "period": march.isoformat(), "source_url": URL, "source_sha256": "c"*64,
                  "scope": "CONSOLIDATED", "units": "INR_CRORE", "year_to_date_start": "2025-04-01",
                  "year_to_date_audit_status": "Audited",
                  "cash_flow_ytd": {"period_basis": "FULL_FISCAL_YEAR", "component_sign_basis": "AS_REPORTED",
                                    "operating_cash_flow_cr": 100}}
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db = sqlite3.connect(Path(folder) / "research.db")
                db.row_factory = sqlite3.Row
                return db
            path = Path(folder) / "financial-links.json"
            manifest = path.with_name("annual-financial-links.json")
            manifest.write_text(json.dumps([{"isin": ISIN, "period": march.isoformat(), "url": URL}]))
            with patch.object(f, "permitted", return_value=True), patch.object(f, "index_permitted", return_value=False):
                private = {**snapshot, "scope": "PRIVATE_PORTFOLIO"}
                self.assertFalse(f.refresh(private, connect, instant, path=path,
                                           annual_loader=lambda *args: self.fail("private request")))
                self.assertTrue(f.refresh(snapshot, connect, instant, path=path, annual_loader=lambda *args: annual))
                f.attach(snapshot, connect, instant, path)
                self.assertNotIn("independent_financial_evidence", candidate)
                self.assertEqual(candidate["independent_annual_financial_evidence"]["acquisition_method"],
                                 f.ANNUAL_ARCHIVE_METHOD)
                self.assertFalse(f.refresh(snapshot, connect, instant+timedelta(minutes=1), path=path,
                                           annual_loader=lambda *args: self.fail("publisher cooldown")))
                self.assertTrue(f.refresh(snapshot, connect, instant+timedelta(minutes=16), path=path,
                                          annual_loader=lambda *args: self.fail("current annual receipt should be reused")))
                manifest.write_text("[invalid")
                self.assertFalse(f.refresh(snapshot, connect, instant+timedelta(minutes=16), path=path,
                                           annual_loader=lambda *args: self.fail("invalid manifest should not be fetched")))
                f.attach(snapshot, connect, instant, path)
                self.assertEqual(snapshot["independent_financial_filings"]["annual_manifest_status"], "INVALID")
                self.assertNotIn("independent_annual_financial_evidence", candidate)
                manifest.unlink()
                f.attach(snapshot, connect, instant, path)
                self.assertNotIn("independent_annual_financial_evidence", candidate)

    def test_profit_reconciliation_keeps_total_and_parent_bases_distinct(self):
        e=f.parse(html(),ISIN,PERIOD,TODAY)
        company={"isin":ISIN,"quarterly_financials":{"latest_period":PERIOD.isoformat(),
            "items":[{"metric":"revenue","latest_value":100},{"metric":"net_profit","latest_value":15}]}}
        comparison=f.compare(e,company)
        self.assertEqual(comparison["profit_comparison"]["status"],"ONE_REPORTED_BASIS_WITHIN_TOLERANCE")
        self.assertEqual(comparison["profit_comparison"]["matching_bases"],["OWNERS_PROFIT"])
        company["quarterly_financials"]["items"][1]["latest_value"]=40
        comparison=f.compare(e,company)
        self.assertEqual(comparison["profit_comparison"]["status"],"PROFIT_DIFFERENCE_REVIEW")
        row={"isin":ISIN,"exchange":"NSE","independent_financial_evidence":{**e,
            "status":"REPORTED_CONSOLIDATED_FILING","comparison":comparison}}
        self.assertIn("INDEPENDENT_PROFIT_DIFFERENCE_REVIEW",governance_review.assess(row,company,TODAY)["findings"])
        self.assertFalse(governance_review.assess(row,company,TODAY)["clearance_verified"])

    def test_invalid_index_rotation_preserves_per_issuer_cooldown(self):
        from datetime import datetime,timezone,timedelta
        from pathlib import Path
        from unittest.mock import patch
        import sqlite3
        instant=datetime(2026,11,27,5,tzinfo=timezone.utc)
        other="INE009A01021";calls=[]
        with tempfile.TemporaryDirectory() as d:
            def connect():
                db=sqlite3.connect(Path(d)/"research.db");db.row_factory=sqlite3.Row;return db
            def fail(symbol,isin,today):
                calls.append(isin);raise ValueError("INDEX_INCOMPLETE")
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=True),patch.object(f,"_targets",return_value=({ISIN:"TEST",other:"OTHER"},set())):
                snap={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"};path=Path(d)/"missing.json"
                self.assertFalse(f.refresh(snap,connect,instant,path=path,index_loader=fail))
                self.assertFalse(f.refresh(snap,connect,instant+timedelta(minutes=1),path=path,index_loader=fail))
                self.assertFalse(f.refresh(snap,connect,instant+timedelta(minutes=15),path=path,index_loader=fail))
                self.assertEqual(calls,[ISIN,other])

    def test_annual_priority_has_independent_persisted_background_fairness(self):
        from pathlib import Path
        instant=datetime(2026,11,27,5,tzinfo=timezone.utc)
        march=date(2026,3,31)
        identities=["INE001A01010","INE002A01018","INE009A01021","INE242A01010"]
        links={isin:(march,URL.replace("_209923_",f"_{209923+i}_"))
               for i,isin in enumerate(identities)}
        priority=set(identities[1:])
        calls=[]
        def annual_loader(isin,period,url,today):
            calls.append(isin)
            return {"isin":isin,"period":period.isoformat(),"source_url":url,"source_sha256":"c"*64,
                "scope":"CONSOLIDATED","units":"INR_CRORE","year_to_date_start":"2025-04-01",
                "year_to_date_audit_status":"Audited","parser_revision":f.PARSER_REVISION,
                "cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR","component_sign_basis":"AS_REPORTED",
                                 "operating_cash_flow_cr":100}}
        with tempfile.TemporaryDirectory() as folder:
            def connect():
                db=sqlite3.connect(Path(folder)/"research.sqlite");db.row_factory=sqlite3.Row;return db
            def targets(snapshot,instant,provided):
                return ({i:None for i in provided},priority) if provided else ({},set())
            with patch.object(f,"permitted",return_value=True),patch.object(f,"index_permitted",return_value=False), \
                 patch.object(f,"annual_manifest",return_value=links),patch.object(f,"_targets",side_effect=targets):
                snapshot={"enabled":True,"scope":"PUBLIC_MARKET_RESEARCH_ONLY"}
                for step in range(4):
                    self.assertTrue(f.refresh(snapshot,connect,instant+timedelta(minutes=15*step),
                        path=Path(folder)/"absent.json",annual_loader=annual_loader))
                self.assertEqual(calls,[identities[1],identities[2],identities[0],identities[3]])
                with connect() as db:
                    self.assertEqual(db.execute("SELECT priority_streak FROM nse_annual_financial_filing_rotation").fetchone()[0],1)
                    self.assertIsNone(db.execute("SELECT priority_streak FROM nse_financial_filing_rotation").fetchone())

    def test_parent_equity_reconciliation_does_not_require_industrial_debt_sections(self):
        rows=[[f.PERIOD_START,"01-04-2025"],[f.PERIOD_END,"31-03-2026"],[f.SCOPE,"Consolidated"],
            [f.AUDITED,"Audited"],["Total assets","1200"],["Total liabilities","700"],["Total equity","500"],
            ["Equity attributable to owners of parent","450"],["Non-controlling interests","50"],
            ["Total equity and liabilities","1200"]]
        got=f.reported_parent_equity([rows],date(2025,4,1),date(2026,3,31),"Audited")
        self.assertEqual(got["parent_equity_cr"],4.5)
        self.assertEqual(got["noncontrolling_equity_cr"],.5)
        self.assertFalse(got["qualified"])
        self.assertIsNone(f.annual_balance_sheet([rows],date(2025,4,1),date(2026,3,31)))
        for bad in (rows[:7]+rows[8:],rows+[rows[7]],rows[:8]+[["Non-controlling interests","100"],rows[-1]]):
            self.assertIsNone(f.reported_parent_equity([bad],date(2025,4,1),date(2026,3,31),"Audited"))

    def test_parent_dividend_leaf_is_not_aggregate_dividends(self):
        self.assertEqual(f.cash_components([["Dividends paid","(2000)"]]),{})
        self.assertEqual(f.cash_components([["Dividends paid to owners of parent","(2000)"]]),
                         {"parent_dividends_paid_cr":-20})
        self.assertEqual(f.cash_components([["Dividends paid to owners of parent","(2000)"],
                                           ["Dividends paid to owners of parent","(1000)"]]),{})
