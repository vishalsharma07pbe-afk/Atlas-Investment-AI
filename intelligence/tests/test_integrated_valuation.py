import unittest
from datetime import date
from copy import deepcopy
from app import integrated_valuation as v,nse_pledge_filings as p
ISIN="INE002A01018"
DAY=date(2026,11,29)
def inputs():
    url="https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_123_04112026211009_iXBRL_WEB.html"
    values={k:0 for k in (*v.CAPEX,*v.DEBT,*v.TOTALS,"goodwill_purchases_cr","depreciation_amortisation_cr")}
    values.update(ppe_purchases_cr=20,borrowing_proceeds_cr=10,borrowing_repayments_cr=5,investing_cash_cr=-20,financing_cash_cr=5,cash_open_cr=30,cash_close_cr=115,cash_movement_cr=85,depreciation_amortisation_cr=10)
    annual={"isin":ISIN,"period":"2026-03-31","source_url":url,"source_sha256":"a"*64,"scope":"CONSOLIDATED","units":"INR_CRORE","year_to_date_start":"2025-04-01","year_to_date_audit_status":"Audited",
        "cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR","component_sign_basis":"AS_REPORTED","operating_cash_flow_cr":100,"reported_components_cr":values}}
    share={"isin":ISIN,"period":"2026-09-30","status":"REPORTED_QUARTERLY_AGGREGATE","source_sha256":"b"*64,"source_url":"https://nsearchives.nseindia.com/corporate/ixbrl/SHP_SDD_123_17102026230154_iXBRL_WEB.html",
        "share_capital":{"status":"REPORTED_FULL_CONVERSION_CAPITAL","outstanding_shares":100000000,"fully_paid_shares":100000000,"partly_paid_shares":0,"depositary_receipt_shares":0,"convertible_shares":0,"warrant_shares":0,"esop_shares":0,"fully_diluted_shares":100000000}}
    price={"isin":ISIN,"status":"PROVIDER_VALIDATED_RAW_CLOSE","qualified":False,"price_date":"2026-11-27","price_inr":100}
    cases=[{"case":c,"growth_percent":g,"discount_percent":d,"terminal_growth_percent":2} for c,g,d in (("BEAR",0,15),("BASE",5,12),("BULL",10,10))]
    review={"isin":ISIN,"operator_reviewed":True,"sector_type":"NON_FINANCIAL","annual_sha256":"a"*64,"share_sha256":"b"*64,"basis_document":{"sha256":"c"*64},"share_basis_through":"2026-11-27",
        "share_basis_complete_reviewed":True,"reviewed_current_diluted_shares":100000000,"share_actions":[],"reference_balance_date":"2026-11-27","financial_basis_reviewed":True,
        "review_date":"2026-11-28","outflow_sign":"POSITIVE_MAGNITUDE","debt_cashflow_scope_reviewed":True,"debt_bridge":{"opening_debt_cr":30,"closing_debt_cr":35,"noncash_debt_change_cr":0,"reference_debt_cr":35,"reference_cash_cr":10,"interest_outside_cfo_cr":0},
        "fcff_inputs":{"ebit_cr":100,"working_capital_increase_cr":5,"tax_rate_percent":25},"scenarios":{"FCFF":cases,"FCFE":cases}}
    return review,annual,share,price


def balance_inputs():
    review,annual,share,price=inputs()
    fiscal=annual["period"]
    quarter="2026-09-30"
    def balance(period,debt,cash):
        return {"basis":v.BALANCE_BASIS,"units":"INR_CRORE","period":period,
                "borrowings_plus_leases_cr":debt,"cash_equivalents_cr":cash}
    annual.update(board_approval_date="2026-05-02",annual_balance_sheet=balance(fiscal,35,115))
    interim={"isin":ISIN,"period":quarter,"status":"REPORTED_CONSOLIDATED_FILING","source_sha256":"d"*64,
             "source_url":annual["source_url"].replace("_123_","_456_"),"scope":"CONSOLIDATED","units":"INR_CRORE",
             "year_to_date_start":"2026-04-01","board_approval_date":"2026-11-04","year_to_date_audit_status":"Unaudited",
             "interim_balance_sheet":balance(quarter,33,12)}
    review.update(_basis_version=v.BRIDGE_VERSION,reference_balance_bridge={"interim_sha256":"d"*64,
                  "complete_reviewed":True,"through":price["price_date"],"balance_basis":v.BALANCE_BASIS,
                  "movements_sha256":"c"*64,"no_movements_confirmed":False,
                  "movements":[{"date":"2026-11-20","cash_change_cr":-2,"debt_change_cr":2}]})
    return review,annual,interim,share,price


class IntegratedValuationTests(unittest.TestCase):
    def test_attach_reconciles_native_period_cash_before_independent_review(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        from app import issuer_cash_reconciliation
        _,annual,interim,share,price=balance_inputs()
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        annual.update(status="REPORTED_ANNUAL_FILING",retrieved_at=instant.isoformat(),
                      acquisition_method=v.filings.ANNUAL_ARCHIVE_METHOD)
        interim["retrieved_at"]=instant.isoformat()
        share["retrieved_at"]=instant.isoformat()
        row={"isin":ISIN,"as_of":"2026-11-27"}
        evidence=[(None,{**row,"independent_annual_financial_evidence":annual,
            "independent_financial_evidence":interim,"independent_pledge_evidence":share})]
        with (patch.object(v.iv,"permitted",return_value=True),
              patch.object(v.filings,"permitted",return_value=True),
              patch.object(v.pledge,"permitted",return_value=True),
              patch.object(v,"reviews",return_value={}),
              patch.object(v.company_venues,"valuation_price",return_value=price),
              patch.object(v.reviewed_valuation_assumptions,"read",return_value=None)):
            v.attach([row],evidence,{},instant)
        automated=row["automated_valuation"]
        worksheet=automated["issuer_cash_reconciliation"]
        self.assertEqual(worksheet["methodology"],issuer_cash_reconciliation.VERSION)
        self.assertEqual(worksheet["status"],"PARTIAL_REPORTED_RECONCILIATION")
        self.assertIn("INTERIM_CASH_FLOW_TOTALS_REQUIRED",worksheet["missing_components"])
        self.assertEqual(automated["source_bound_input_packet"]["issuer_cash_reconciliation"],worksheet)
        self.assertFalse(worksheet["qualified"])
        self.assertNotIn("valuation_scenario",row)
        research=row["personal_cash_scenarios"]
        self.assertFalse(research["qualified"])
        self.assertFalse(research["independently_reviewed"])
        self.assertEqual(research["models"]["FCFE"]["cash_base_cr"],85)
        self.assertEqual(research["source_sha256"],annual["source_sha256"])
        self.assertNotIn("conditional_value_per_share",research["models"]["FCFE"]["scenarios"][0])
        self.assertEqual(automated["status"],"AWAITING_EVIDENCE")

    def test_unsigned_sensitivity_never_accepts_wrong_or_adverse_source(self):
        from unittest.mock import patch
        _,annual,share,price=inputs()
        with patch.object(v.filings,"annual_document_valid",return_value=True):
            packet=v.source_bound_input_packet(annual,share,price,DAY)
        research=v.personal_cash_scenarios(packet,annual,DAY)
        self.assertEqual(research["status"],"HISTORICAL_CASH_INPUT_SENSITIVITY")
        self.assertEqual(research["models"]["FCFE"]["cash_base_cr"],85)
        self.assertIsNone(v.personal_cash_scenarios(packet,{**annual,"source_sha256":"b"*64},DAY))
        self.assertIsNone(v.personal_cash_scenarios(packet,{**annual,"audit_opinion":"ADVERSE_OPINION"},DAY))
        self.assertIsNone(v.personal_cash_scenarios({**packet,"reported_annual_cash_inputs":{}},annual,DAY))

    def test_official_issuer_input_packet_is_reusable_but_never_promoted(self):
        from unittest.mock import patch
        _,annual,interim,share,price=balance_inputs()
        note={"status":v.audited_capital.STATUS,"period":annual["period"],"qualified":False,
              "basic_weighted_average_shares":99000000,"diluted_weighted_average_shares":99500000,
              "fiscal_close_outstanding_shares":100000000,"disclosed_parent_options":0,
              "face_value_inr":1,"paid_up_capital_cr":10,"attributable_profit_cr":100,
              "basic_eps_inr":10.10,"diluted_eps_inr":10.05}
        annual["audited_share_observation"]=note
        annual["reported_share_inputs"]={key:{"year_to_date":value} for key,value in (
            ("face_value_inr",1),("paid_up_equity_capital_cr",10),("basic_eps_continuing_inr",10.10),
            ("diluted_eps_continuing_inr",10.05))}
        annual["year_to_date"]={"owners_profit":100,"revenue":200,"other_income":5,"total_income":205,
                                "expenses":180,"profit_before_tax":25,"total_tax":5,
                                "continuing_profit":20,"net_profit":20}
        annual["cash_flow_ytd"]["reported_components_cr"]["working_capital_cash_adjustment_cr"]=-1.5
        annual["reported_operating_candidates"]={"status":"REPORTED_OPERATING_INPUT_CANDIDATES",
            "qualified":False,"finance_cost_cr":5,"operating_ebit_arithmetic_candidate_cr":25,
            "working_capital_cash_adjustment_cr":-1.5,"working_capital_increase_arithmetic_candidate_cr":1.5}
        with patch.object(v.filings,"annual_document_valid",return_value=True):
            capital=v.reported_share_checkpoints(annual,share,DAY)
            balances=v.reported_balance_checkpoints(annual,interim,price,DAY)
            packet=v.source_bound_input_packet(annual,share,price,DAY,capital=capital,balances=balances)
            self.assertEqual(packet["status"],"OFFICIAL_ISSUER_INPUT_PACKET")
            self.assertFalse(packet["qualified"])
            self.assertEqual([s["role"] for s in packet["sources"]],
                             ["AUDITED_ANNUAL","QUARTERLY_CAPITAL","INTERIM_BALANCE"])
            self.assertEqual(packet["reported_annual_cash_inputs"]["capex_cr"],20)
            self.assertEqual(packet["annual_fcfe_cash_flow_arithmetic_candidate_cr"],85)
            self.assertEqual(packet["reported_annual_income"]["profit_before_tax"],25)
            self.assertEqual(packet["reported_operating_candidates"]["operating_ebit_arithmetic_candidate_cr"],25)
            self.assertIn("CURRENT_DILUTED_SHARE_ACTION_AND_FINANCING_REVIEW_REQUIRED",packet["missing_reviews"])
            self.assertIn("INDEPENDENT_SCENARIO_ASSUMPTION_REVIEW_REQUIRED",packet["missing_reviews"])
            amended={**annual,"source_sha256":share["source_sha256"]}
            self.assertIsNone(v.source_bound_input_packet(amended,share,price,DAY,capital=capital,balances=balances))
            no_cash={**annual,"cash_flow_ytd":None}
            self.assertIn("COMPLETE_RECONCILED_ANNUAL_CASH_FLOW_REQUIRED",
                          v.source_bound_input_packet(no_cash,share,price,DAY)["missing_reviews"])
            bad_income={**annual,"year_to_date":{**annual["year_to_date"],"total_income":210}}
            self.assertIn("RECONCILED_AUDITED_INCOME_STATEMENT_REQUIRED",
                          v.source_bound_input_packet(bad_income,share,price,DAY)["missing_reviews"])
            unsupported={**annual,"reported_operating_candidates":{
                **annual["reported_operating_candidates"],"operating_ebit_arithmetic_candidate_cr":35}}
            self.assertNotIn("operating_ebit_arithmetic_candidate_cr",
                             v.source_bound_input_packet(unsupported,share,price,DAY)["reported_operating_candidates"])

    def test_quarterly_capital_retained_without_audited_note(self):
        from unittest.mock import patch
        _,annual,share,price=inputs()
        with patch.object(v.filings,"annual_document_valid",return_value=True):
            packet=v.source_bound_input_packet(annual,share,price,DAY)
            self.assertEqual(packet["reported_quarterly_capital"]["fully_diluted_shares"],100000000)
            self.assertEqual(packet["sources"][1]["sha256"],share["source_sha256"])
            self.assertIn("RECONCILED_AUDITED_AND_QUARTERLY_CAPITAL_REQUIRED",packet["missing_reviews"])
            self.assertFalse(packet["qualified"])
            bad={**share,"isin":"INE009A01021"}
            self.assertIsNone(v.source_bound_input_packet(annual,bad,price,DAY)["reported_quarterly_capital"])

    def test_review_packet_retains_audited_history_without_current_share_clearance(self):
        from unittest.mock import patch
        from test_audited_capital import LINEAR_PAGES, URL, extract_pages
        _,annual,_,price=inputs()
        note=extract_pages(LINEAR_PAGES,layout=False)
        annual["reported_share_inputs"]={key:{"year_to_date":note[field]} for key,field in (
            ("face_value_inr","face_value_inr"),("paid_up_equity_capital_cr","paid_up_capital_cr"),
            ("basic_eps_continuing_inr","basic_eps_inr"),("diluted_eps_continuing_inr","diluted_eps_inr"))}
        annual["year_to_date"]={"owners_profit":note["attributable_profit_cr"]}
        annual["audited_share_observation"]={**note,"nse_symbol":"EXAMPLE","source_url":URL,
            "source_sha256":"b"*64,"index_sha256":"c"*64,"annual_source_sha256":annual["source_sha256"]}
        with (patch.object(v.filings,"annual_document_valid",return_value=True),
              patch.object(v.filings,"index_permitted",return_value=True)):
            inputs_packet=v.source_bound_input_packet(annual,{},price,DAY)
            self.assertIsNone(inputs_packet["reported_quarterly_capital"])
            self.assertIn("RECONCILED_AUDITED_AND_QUARTERLY_CAPITAL_REQUIRED",inputs_packet["missing_reviews"])
            self.assertEqual(inputs_packet["sources"][1]["role"],"AUDITED_CAPITAL")
            self.assertEqual(inputs_packet["reported_audited_capital"]["audited_fiscal_close_shares"],10000000)
            self.assertFalse(inputs_packet["qualified"])
            annual["audited_share_research"]=annual.pop("audited_share_observation")
            annual["year_to_date"]={"owners_profit":0,"net_profit":17}
            conflict=v.source_bound_input_packet(annual,{},price,DAY)
            self.assertIn(v.audited_capital.OWNER_PROFIT_CONFLICT,conflict["missing_reviews"])
            self.assertEqual(conflict["reported_audited_capital"]["structured_parent_profit_cr"],0)
            self.assertEqual(conflict["reported_audited_capital"]["audited_parent_profit_cr"],17)
            annual["audited_share_research"]["annual_source_sha256"]="d"*64
            self.assertIsNone(v.source_bound_input_packet(annual,{},price,DAY)["reported_audited_capital"])

    def test_unsigned_alternate_receipts_form_complete_review_packet_without_admission(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        from app import publisher_integration as publisher
        _,annual,interim,share,price=balance_inputs()
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        for report in (annual,interim,share):
            report["retrieved_at"]=instant.isoformat()
            report["acquisition_method"]=publisher.VERSION
        row={"isin":ISIN,"as_of":price["price_date"]}
        with (patch.object(v.iv,"permitted",return_value=True),
              patch.object(v.filings,"permitted",return_value=False),
              patch.object(v.pledge,"permitted",return_value=False),
              patch.object(v,"reviews",return_value={}),
              patch.object(v.company_venues,"valuation_price",return_value=price),
              patch.object(v.reviewed_valuation_assumptions,"read",return_value=None),
              patch.object(publisher,"select",return_value=[]),
              patch.object(publisher,"latest_statement",side_effect=[(annual,False),(interim,False)]),
              patch.object(publisher,"latest_share",return_value=(share,False)),
              patch.object(publisher,"valid_annual",side_effect=lambda r,t:r is annual),
              patch.object(publisher,"valid_quarter",side_effect=lambda r,t:r is interim),
              patch.object(publisher,"valid_share",side_effect=lambda r,t:r is share)):
            v.attach([row],[],{"_trusted_publisher_evidence":{"receipts":[{}]}},instant)
        automated=row["automated_valuation"]
        packet=automated["source_bound_input_packet"]
        self.assertFalse(packet["qualified"])
        self.assertEqual({r["role"] for r in packet["sources"]},
                         {"AUDITED_ANNUAL","QUARTERLY_CAPITAL","INTERIM_BALANCE"})
        self.assertEqual(packet["reported_quarterly_capital"]["acquisition_basis"],publisher.VERSION)
        self.assertIn("INDEPENDENTLY_REVIEWED_ALTERNATE_PUBLISHER_BASIS_REQUIRED",packet["missing_reviews"])
        self.assertIn("ANNUAL_FILING_REQUIRED",automated["missing_dependencies"])
        self.assertIn("EXACT_SHARE_FILING_REQUIRED",automated["missing_dependencies"])
        self.assertIn("REVIEWED_SOURCE_BASIS_REQUIRED",automated["missing_dependencies"])
        self.assertNotIn("valuation_scenario",row)

    def test_shared_reviewed_scenario_policy_requires_exact_issuer_pin(self):
        from unittest.mock import patch
        review,annual,share,price=inputs()
        scenarios=review.pop("scenarios")
        policy={"policy_id":"NONFIN_2026Q4","sha256":"d"*64,"scenarios":scenarios}
        review["assumption_policy"]={"policy_id":policy["policy_id"],"sha256":policy["sha256"]}
        with patch.object(v.filings,"annual_document_valid",return_value=True):
            result=v.calculate(review,annual,share,price,[],DAY,assumption_policy=policy)
            self.assertEqual(result["status"],"RECONCILED_CONDITIONAL_SCENARIOS")
            self.assertEqual(set(result["models"]),{"FCFF","FCFE"})
            self.assertEqual(result["assumption_policy"]["sha256"],policy["sha256"])
            self.assertFalse(result["qualified"])
            self.assertEqual(v.calculate(review,annual,share,price,[],DAY)["reason"],"REVIEWED_ASSUMPTIONS_REQUIRED")
            changed={**policy,"sha256":"e"*64}
            self.assertEqual(v.calculate(review,annual,share,price,[],DAY,assumption_policy=changed)["reason"],
                             "REVIEWED_ASSUMPTIONS_REQUIRED")

    def test_reported_share_checkpoints_expose_periods_without_clearing_dilution(self):
        from unittest.mock import patch
        _,annual,share,_=inputs()
        note={"status":v.audited_capital.STATUS,"period":annual["period"],"qualified":False,
              "basic_weighted_average_shares":99000000,"diluted_weighted_average_shares":99500000,
              "fiscal_close_outstanding_shares":100000000,"disclosed_parent_options":0,
              "face_value_inr":1,"paid_up_capital_cr":10,"attributable_profit_cr":100,
              "basic_eps_inr":10.10,"diluted_eps_inr":10.05}
        annual["audited_share_observation"]=note
        annual["reported_share_inputs"]={key:{"year_to_date":value} for key,value in (
            ("face_value_inr",1),("paid_up_equity_capital_cr",10),("basic_eps_continuing_inr",10.10),
            ("diluted_eps_continuing_inr",10.05))}
        annual["year_to_date"]={"owners_profit":100}
        with patch.object(v.filings,"annual_document_valid",return_value=True):
            result=v.reported_share_checkpoints(annual,share,DAY)
            self.assertEqual(result["status"],"DATED_REPORTED_CAPITAL_CHECKPOINTS")
            self.assertEqual(result["quarterly_full_conversion_shares"],100000000)
            self.assertFalse(result["qualified"])
            self.assertNotEqual(result["audited_weighted_diluted_shares"],result["quarterly_outstanding_shares"])
            self.assertIsNone(v.reported_share_checkpoints(annual,{**share,"source_sha256":annual["source_sha256"]},DAY))
            bad=deepcopy(share);bad["share_capital"]["fully_diluted_shares"]+=1
            self.assertIsNone(v.reported_share_checkpoints(annual,bad,DAY))
            same=deepcopy(share);same["period"]=annual["period"]
            same["share_capital"]["outstanding_shares"]+=1
            same["share_capital"]["fully_paid_shares"]+=1
            same["share_capital"]["fully_diluted_shares"]+=1
            self.assertEqual(v.reported_share_checkpoints(annual,same,DAY)["status"],
                             "CONFLICTING_REPORTED_PERIOD_CAPITAL")

    def test_v2_manifest_reads_movements_only_from_the_bound_basis_document(self):
        import json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        review,*_=balance_inputs()
        proof={"schema":v.BRIDGE_VERSION,"isin":ISIN,"annual_sha256":review["annual_sha256"],
               "reference_balance_bridge":review["reference_balance_bridge"]}
        raw=json.dumps(proof).encode()
        review["basis_document"]={"file":"basis.json","sha256":sha256(raw).hexdigest()}
        review["reference_balance_bridge"]={"movements":[]}
        with TemporaryDirectory() as folder, patch.object(v.iv,"permitted",return_value=True):
            manifest=Path(folder)/"valuation-basis.json"
            basis=manifest.with_name("basis.json")
            basis.write_bytes(raw)
            manifest.write_text(json.dumps({"schema":v.BRIDGE_VERSION,"authorization_attested":True,"companies":[review]}))
            loaded=v.reviews(manifest)[ISIN]
            self.assertEqual(loaded["reference_balance_bridge"]["movements"],proof["reference_balance_bridge"]["movements"])
            self.assertEqual(loaded["reference_balance_bridge"]["movements_sha256"],review["basis_document"]["sha256"])
            basis.write_bytes(raw+b"\n")
            self.assertEqual(v.reviews(manifest),{})

    def test_reviewed_price_date_bridge_binds_current_interim_and_movement_lineage(self):
        review,annual,interim,share,price=balance_inputs()
        points=v.reported_balance_checkpoints(annual,interim,price,DAY)
        self.assertEqual(points["reported_net_debt_change_cr"],101)
        self.assertEqual(points["latest_interim"]["net_debt_cr"],21)
        self.assertFalse(points["qualified"])
        result=v.calculate(review,annual,share,price,[],DAY,checkpoints=points)
        self.assertEqual(result["methodology"],v.BRIDGE_VERSION)
        self.assertEqual(result["cash_reconciliation"]["net_debt_cr"],25)
        self.assertEqual(result["models"]["FCFF"]["source_hashes"],["a"*64,"b"*64,"c"*64,"d"*64])
        for mutation in ({"interim_sha256":"e"*64},{"movements":[]},
                         {"movements":[{"date":"2026-11-28","cash_change_cr":-2,"debt_change_cr":2}]},
                         {"complete_reviewed":False},{"movements_sha256":"d"*64}):
            changed={**review,"reference_balance_bridge":{**review["reference_balance_bridge"],**mutation}}
            self.assertEqual(v.calculate(changed,annual,share,price,[],DAY,checkpoints=points)["reason"],
                             "PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED")
        for mutation in ({"isin":"INE467B01029"},{"year_to_date_start":"2025-04-01"},
                         {"board_approval_date":"2026-11-28"},{"audit_opinion":"ADVERSE_OPINION"}):
            self.assertIsNone(v.reported_balance_checkpoints(annual,{**interim,**mutation},price,DAY))

    def test_reported_bridge_publishes_without_manually_reviewed_company_file(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        _,annual,interim,_,price=balance_inputs()
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        annual.update(status="REPORTED_ANNUAL_FILING",retrieved_at=instant.isoformat(),
                      acquisition_method=v.filings.ANNUAL_ARCHIVE_METHOD)
        interim["retrieved_at"]=instant.isoformat()
        row={"isin":ISIN,"as_of":"2026-11-27"}
        evidence=[(None,{**row,"independent_annual_financial_evidence":annual,"independent_financial_evidence":interim})]
        with (patch.object(v.iv,"permitted",return_value=True),
              patch.object(v.filings,"permitted",return_value=True),
              patch.object(v.pledge,"permitted",return_value=False),
              patch.object(v,"reviews",return_value={}),
              patch.object(v.company_venues,"valuation_price",return_value=price)):
            v.attach([row],evidence,{},instant)
            result=row["automated_valuation"]
            self.assertEqual(result["status"],"AWAITING_EVIDENCE")
            self.assertEqual(result["reported_cash_debt_checkpoints"]["latest_interim"]["net_debt_cr"],21)
            self.assertEqual(result["source_bound_input_packet"]["status"],"OFFICIAL_ISSUER_INPUT_PACKET")
            self.assertFalse(result["source_bound_input_packet"]["qualified"])
            self.assertIn("RECONCILED_AUDITED_AND_QUARTERLY_CAPITAL_REQUIRED",
                          result["source_bound_input_packet"]["missing_reviews"])
            self.assertNotIn("valuation_scenario",row)
            interim["retrieved_at"]="2026-11-01T05:00:00+00:00"
            v.attach([row],evidence,{},instant)
            self.assertNotIn("reported_cash_debt_checkpoints",row["automated_valuation"])

    def test_automatic_attach_exposes_capital_checkpoints_without_reviewed_basis(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        _,annual,share,price=inputs()
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        annual.update(status="REPORTED_ANNUAL_FILING",retrieved_at=instant.isoformat(),
                      acquisition_method=v.filings.ANNUAL_ARCHIVE_METHOD,
                      audited_share_observation={"status":v.audited_capital.STATUS,"period":annual["period"],
                          "qualified":False,"diluted_weighted_average_shares":99500000,
                          "fiscal_close_outstanding_shares":100000000,"disclosed_parent_options":0})
        share["retrieved_at"]=instant.isoformat()
        row={"isin":ISIN,"as_of":"2026-11-27"}
        evidence=[(None,{**row,"independent_annual_financial_evidence":annual,"independent_pledge_evidence":share})]
        with (patch.object(v.iv,"permitted",return_value=True),patch.object(v.filings,"permitted",return_value=True),
              patch.object(v.filings,"annual_document_valid",return_value=True),
              patch.object(v.audited_capital,"agrees_with_annual",return_value=True),
              patch.object(v.pledge,"permitted",return_value=True),patch.object(v,"reviews",return_value={}),
              patch.object(v.company_venues,"valuation_price",return_value=price)):
            v.attach([row],evidence,{},instant)
        result=row["automated_valuation"]
        self.assertEqual(result["reason"],"REVIEWED_SOURCE_BASIS_REQUIRED")
        self.assertEqual(result["reported_share_checkpoints"]["quarterly_full_conversion_shares"],100000000)
        self.assertFalse(result["reported_share_checkpoints"]["qualified"])
        self.assertNotIn("valuation_scenario",row)

    def test_conflicting_exact_issuer_packets_withdraw_an_existing_valuation(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        row={"isin":ISIN,"as_of":"2026-11-27","valuation_scenario":{"status":"old"}}
        a={"retrieved_at":instant.isoformat(),"status":"REPORTED_ANNUAL_FILING","source_sha256":"a"*64}
        b={**a,"source_sha256":"b"*64}
        evidence=[(None,{**row,"independent_annual_financial_evidence":p}) for p in (a,b)]
        with (patch.object(v.iv,"permitted",return_value=True),patch.object(v,"reviews",return_value={}),
              patch.object(v.company_venues,"valuation_price",return_value=None)):
            v.attach([row],evidence,{},instant)
        self.assertNotIn("valuation_scenario",row)
        self.assertEqual(row["automated_valuation"]["reason"],"CONFLICTING_EXACT_ISSUER_EVIDENCE")
        self.assertFalse(row["automated_valuation"]["qualified"])

    def test_explicit_debt_scope_uses_only_bound_fiscal_balance(self):
        review,annual,share,price=inputs()
        debt=review["debt_bridge"]
        debt["closing_debt_basis"]="REPORTED_BORROWINGS_PLUS_LEASES"
        debt.pop("closing_debt_cr")
        self.assertIsNone(v.cash_basis(review,annual))
        annual["annual_balance_sheet"]={"basis":debt["closing_debt_basis"],"units":"INR_CRORE",
            "period":annual["period"],"borrowings_plus_leases_cr":35}
        self.assertEqual(v.cash_basis(review,annual)["net_debt_cr"],25)
        debt["closing_debt_cr"]=36
        self.assertIsNone(v.cash_basis(review,annual))
    def test_both_models_and_fail_closed(self):
        review,annual,share,price=inputs()
        result=v.calculate(review,annual,share,price,[],DAY)
        self.assertEqual(result["status"],"RECONCILED_CONDITIONAL_SCENARIOS")
        self.assertEqual(result["models"]["FCFF"]["cash_base_cr"],60)
        self.assertEqual(result["models"]["FCFE"]["cash_base_cr"],85)
        self.assertFalse(result["qualified"])
        primary=v.primary_scenario(result)
        self.assertEqual(primary["selection_basis"],"LOWER_OF_RECONCILED_BASE_VALUES")
        self.assertEqual(primary["source_hashes"],["a"*64,"b"*64,"c"*64])
        self.assertEqual(primary["model"],"FCFF")
        self.assertIsNone(v.primary_scenario({"status":"AWAITING_EVIDENCE"}))
        for change,reason in (({"reviewed_current_diluted_shares":100},"SHARE_ACTION_RECONCILIATION_REQUIRED"),({"reference_balance_date":"2026-11-26"},"CASH_DEBT_RECONCILIATION_REQUIRED"),({"scenarios":{}},"REVIEWED_ASSUMPTIONS_REQUIRED")):
            self.assertEqual(v.calculate({**review,**change},annual,share,price,[],DAY)["reason"],reason)
        missing=deepcopy(annual);missing["cash_flow_ytd"]["reported_components_cr"].pop("lease_payments_cr")
        self.assertEqual(v.calculate(review,missing,share,price,[],DAY)["reason"],"CASH_DEBT_RECONCILIATION_REQUIRED")
        self.assertEqual(v.calculate(review,annual,share,None,[],DAY)["reason"],"CURRENT_RAW_PRICE_REQUIRED")
    def test_official_annual_archive_reaches_valuation_without_index_permission(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        review,annual,share,price=inputs()
        instant = datetime(2026,11,29,5,tzinfo=timezone.utc)
        annual.update(status="REPORTED_ANNUAL_FILING", retrieved_at=instant.isoformat(),
                      acquisition_method=v.filings.ANNUAL_ARCHIVE_METHOD)
        share["retrieved_at"] = instant.isoformat()
        row = {"isin":ISIN,"as_of":"2026-11-27"}
        evidence = [(None,{**row,"independent_annual_financial_evidence":annual,"independent_pledge_evidence":share})]
        with (patch.object(v.iv,"permitted",return_value=True),
              patch.object(v.filings,"index_permitted",return_value=False),
              patch.object(v.filings,"permitted",return_value=True),
              patch.object(v.pledge,"permitted",return_value=True),
              patch.object(v,"reviews",return_value={ISIN:review}),
              patch.object(v.company_venues,"valuation_price",return_value=price)):
            v.attach([row],evidence,{"_valuation_action_events":{}},instant)
            self.assertEqual(row["automated_valuation"]["status"],"RECONCILED_CONDITIONAL_SCENARIOS")
            policy={"policy_id":"NONFIN_2026Q4","sha256":"e"*64,"scenarios":review.pop("scenarios")}
            review["assumption_policy"]={"policy_id":policy["policy_id"],"sha256":policy["sha256"]}
            with patch.object(v.reviewed_valuation_assumptions,"read",return_value=policy):
                v.attach([row],evidence,{"_valuation_action_events":{}},instant)
            self.assertEqual(row["automated_valuation"]["assumption_policy"]["sha256"],policy["sha256"])
            annual["acquisition_method"] = v.filings.ANNUAL_INDEX_METHOD
            v.attach([row],evidence,{"_valuation_action_events":{}},instant)
            self.assertEqual(row["automated_valuation"]["reason"],"ANNUAL_FILING_REQUIRED")

    def test_split_exact_factor_and_unsupported_event(self):
        review,annual,share,price=inputs()
        event={"date":"2026-11-10","action_type":"SPLIT"}
        self.assertEqual(v.calculate(review,annual,share,price,[event],DAY)["reason"],"SHARE_ACTION_RECONCILIATION_REQUIRED")
        review.update(share_actions=[{**event,"post_shares":2,"pre_shares":1}],reviewed_current_diluted_shares=200000000)
        result=v.calculate(review,annual,share,price,[event],DAY)
        self.assertEqual(result["fully_diluted_shares"],200000000)
        self.assertEqual(v.calculate(review,annual,share,price,[event,{"date":"2026-11-20","action_type":"RIGHTS"}],DAY)["reason"],"SHARE_ACTION_RECONCILIATION_REQUIRED")
    def test_table_i_exact_counts(self):
        header=["No. of fully paid up equity shares held (IV)","No. Of Partly paid-up equity shares held (V)","No. Of shares underlying Depository Receipts (VI)","Total nos. shares held (VII)","No. Of Shares Underlying Outstanding convertible securities (XA)","No. Of Shares Underlying Outstanding Warrants (XB)","No. Of Outstanding ESOP Granted (XC)","Total No of shares on fully diluted basis"]
        def row(prefix,n,d):
            r=["0"]*32;r[:2]=prefix
            for i,value in ((3,n),(6,n),(14,d),(15,d),(16,n+d)):r[i]=str(value)
            return r
        table=[row(["A","Promoter & Promoter Group"],60,0),row(["B","Public"],40,5),row(["C","Non Promoter-Non Public"],0,0),row(["","Total"],100,5)]
        cap=p.capital_summary(table,header)
        self.assertEqual(cap["fully_diluted_shares"],105)
        table[-1][16]="106"
        self.assertIsNone(p.capital_summary(table,header))

    def test_signed_issuer_review_binds_entire_manifest_and_requires_current_policy(self):
        import base64,json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        a=v.reviewed_valuation_assumptions
        key=Ed25519PrivateKey.generate()
        public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        review,annual,interim,share,price=balance_inputs()
        scenarios=review.pop("scenarios")
        policy={"policy_id":"NONFIN_2026Q4","sha256":"e"*64,"scenarios":scenarios}
        review["assumption_policy"]={"policy_id":policy["policy_id"],"sha256":policy["sha256"]}
        proof={"schema":v.BRIDGE_VERSION,"isin":ISIN,"annual_sha256":review["annual_sha256"],
               "reference_balance_bridge":review.pop("reference_balance_bridge")}
        raw=json.dumps(proof).encode()
        review["basis_document"]={"file":"basis.json","sha256":sha256(raw).hexdigest()}
        body={"schema":v.SIGNED_VERSION,"authorization_attested":True,"reviewed_on":"2026-11-28",
              "expires_on":"2026-12-15","companies":[review]}
        def envelope():
            return {"payload":body,"signature":base64.b64encode(key.sign(a.canonical(body))).decode()}
        with TemporaryDirectory() as folder:
            root=Path(folder)
            manifest=root/"valuation-basis.json"
            key_path=root/"review-key.bin";key_path.write_bytes(public)
            (root/"basis.json").write_bytes(raw)
            with patch.object(v.iv,"permitted",return_value=True), \
                 patch.dict("os.environ",{a.PIN_ENV:sha256(public).hexdigest(),"ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256":"f"*64}):
                manifest.write_text(json.dumps(envelope()))
                loaded=v.reviews(manifest,today=DAY,key_path=key_path)[ISIN]
                self.assertEqual(loaded["_signed_issuer_review_sha256"],sha256(a.canonical(body)).hexdigest())
                points=v.reported_balance_checkpoints(annual,interim,price,DAY)
                result=v.calculate(loaded,annual,share,price,[],DAY,checkpoints=points,assumption_policy=policy)
                self.assertEqual(result["status"],"RECONCILED_CONDITIONAL_SCENARIOS")
                self.assertEqual(result["signed_issuer_review_sha256"],loaded["_signed_issuer_review_sha256"])
                self.assertFalse(result["qualified"])
                self.assertEqual(v.calculate(loaded,annual,share,price,[],DAY,checkpoints=points)["reason"],
                                 "REVIEWED_ASSUMPTIONS_REQUIRED")
                self.assertEqual(v.reviews(manifest,today=date(2026,12,16),key_path=key_path),{})
                tampered=envelope();tampered["payload"]=deepcopy(body)
                tampered["payload"]["companies"][0]["fcff_inputs"]["ebit_cr"]=999
                manifest.write_text(json.dumps(tampered))
                self.assertEqual(v.reviews(manifest,today=DAY,key_path=key_path),{})
                manifest.write_text(json.dumps(body))
                self.assertEqual(v.reviews(manifest,today=DAY,key_path=key_path),{})
                manifest.write_text(json.dumps(envelope()))
                with patch.dict("os.environ",{a.PIN_ENV:""}):
                    self.assertEqual(v.reviews(manifest,today=DAY,key_path=key_path),{})

    def test_recovered_archive_packet_does_not_clear_native_or_review_gate(self):
        from datetime import datetime,timezone
        from unittest.mock import patch
        from app import filing_recovery, analyst_source_discovery
        _,annual,share,price=inputs()
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        annual.update(status=filing_recovery.STATUS,qualified=False,
                      acquisition_method=filing_recovery.STATEMENT_VERSION,retrieved_at=instant.isoformat())
        row={"isin":ISIN,"as_of":"2026-11-27"}
        item={**row,"recovered_annual_financial_evidence":annual}
        with patch.object(v.iv,"permitted",return_value=True), \
             patch.object(v.filings,"permitted",return_value=True), \
             patch.object(v.pledge,"permitted",return_value=False), \
             patch.object(v,"reviews",return_value={}), \
             patch.object(analyst_source_discovery,"enabled",return_value=True), \
             patch.object(v.company_venues,"valuation_price",return_value=price):
            v.attach([row],[(None,item)],{},instant)
            result=row["automated_valuation"]
            self.assertEqual(result["reason"],"ANNUAL_FILING_REQUIRED")
            self.assertEqual(result["source_bound_input_packet"]["acquisition_basis"],filing_recovery.STATEMENT_VERSION)
            self.assertFalse(result["source_bound_input_packet"]["qualified"])
            self.assertNotIn("valuation_scenario",row)
            item["recovered_filing_conflict"]=True
            v.attach([row],[(None,item)],{},instant)
            self.assertEqual(row["automated_valuation"]["reason"],"CONFLICTING_ARCHIVE_FILING_EVIDENCE")
            self.assertNotIn("source_bound_input_packet",row["automated_valuation"])

    def test_recovered_period_balances_are_arithmetic_research_not_a_reviewed_bridge(self):
        from datetime import datetime,timezone,timedelta
        from unittest.mock import patch
        from app import filing_recovery,analyst_source_discovery
        review,annual,interim,share,price=balance_inputs()
        instant=datetime(2026,11,29,5,tzinfo=timezone.utc)
        annual.update(status="REPORTED_ANNUAL_FILING",retrieved_at=instant.isoformat(),
                      acquisition_method=v.filings.ANNUAL_ARCHIVE_METHOD)
        interim.update(status=filing_recovery.STATUS,qualified=False,
                       acquisition_method=filing_recovery.STATEMENT_VERSION,retrieved_at=instant.isoformat())
        self.assertIsNone(v.reported_balance_checkpoints(annual,interim,price,DAY))
        points=v.reported_balance_checkpoints(annual,interim,price,DAY,allow_archive_research=True)
        self.assertEqual(points["status"],"RESEARCH_ONLY_ARCHIVE_PERIOD_CHECKPOINTS")
        self.assertEqual(points["reported_cash_change_cr"],-103)
        self.assertEqual(points["reported_debt_change_cr"],-2)
        self.assertEqual(points["reported_net_debt_change_cr"],101)
        self.assertFalse(points["qualified"])
        self.assertEqual(points["latest_interim"]["acquisition_basis"],filing_recovery.STATEMENT_VERSION)
        self.assertIsNone(v.reviewed_reference_balances(review,points))
        self.assertEqual(v.calculate(review,annual,share,price,[],DAY,checkpoints=points)["reason"],
                         "PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED")
        row={"isin":ISIN,"as_of":"2026-11-27"}
        share["retrieved_at"]=instant.isoformat()
        item={**row,"independent_annual_financial_evidence":annual,
              "recovered_quarterly_financial_evidence":interim,"independent_pledge_evidence":share}
        with patch.object(v.iv,"permitted",return_value=True), \
             patch.object(v.filings,"permitted",return_value=True), \
             patch.object(v.pledge,"permitted",return_value=True), \
             patch.object(analyst_source_discovery,"enabled",return_value=True), \
             patch.object(v,"reviews",return_value={ISIN:review}), \
             patch.object(v.company_venues,"valuation_price",return_value=price):
            v.attach([row],[(None,item)],{"_valuation_action_events":{}},instant)
            result=row["automated_valuation"]
            self.assertEqual(result["reason"],"PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED")
            self.assertNotIn("reported_cash_debt_checkpoints",result)
            self.assertEqual(result["reported_archive_cash_debt_checkpoints"],points)
            self.assertEqual(result["source_bound_input_packet"]["reported_cash_debt_checkpoints"],points)
            self.assertIn("NATIVE_OR_INDEPENDENTLY_REVIEWED_ARCHIVE_BASIS_REQUIRED",
                          result["source_bound_input_packet"]["missing_reviews"])
            self.assertNotIn("valuation_scenario",row)
            item.pop("independent_annual_financial_evidence")
            item["recovered_annual_financial_evidence"]={**annual,"status":filing_recovery.STATUS,
                "qualified":False,"acquisition_method":filing_recovery.STATEMENT_VERSION}
            v.attach([row],[(None,item)],{},instant)
            result=row["automated_valuation"]
            self.assertEqual(result["reason"],"ANNUAL_FILING_REQUIRED")
            self.assertEqual(result["reported_archive_cash_debt_checkpoints"]["fiscal_close"]["acquisition_basis"],
                             filing_recovery.STATEMENT_VERSION)
            interim["retrieved_at"]=(instant-timedelta(days=2)).isoformat()
            v.attach([row],[(None,item)],{},instant)
            self.assertNotIn("reported_archive_cash_debt_checkpoints",row["automated_valuation"])

    def test_signed_financial_issuer_uses_exact_parent_equity_and_reviewed_common_basis(self):
        import base64,json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        a=v.reviewed_valuation_assumptions
        key=Ed25519PrivateKey.generate()
        public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        review,annual,share,price=inputs()
        annual.update(status="REPORTED_ANNUAL_FILING",board_approval_date="2026-05-02",
            audit_opinion="ISSUER_DECLARED_UNMODIFIED_NOT_SIGNED_REPORT_VERIFIED",
            reported_parent_equity={"basis":"REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY","period":annual["period"],
                "units":"INR_CRORE","audit_status":"Audited","parent_equity_cr":500,
                "noncontrolling_equity_cr":25,"total_equity_cr":525,"qualified":False})
        review["sector_type"]="FINANCIAL"
        cases=[{"case":name,"roe_percent":roe,"retention_percent":50,"terminal_roe_percent":roe,
                "discount_percent":discount,"terminal_growth_percent":2}
               for name,roe,discount in (("BEAR",8,15),("BASE",12,12),("BULL",16,10))]
        policy={"sector_type":"FINANCIAL","policy_id":"FIN_2026Q4","sha256":"e"*64,"scenarios":{"RESIDUAL_INCOME":cases}}
        review["assumption_policy"]={"policy_id":policy["policy_id"],"sha256":policy["sha256"]}
        basis={"period":annual["period"],"reported_parent_equity_cr":500,"noncommon_equity_cr":20,
            "audited_common_equity_cr":480,"common_equity_scope_reviewed":True,"clean_surplus_scope_reviewed":True,
            "regulatory_capital_basis_reviewed":True,"financial_sector_reviewed":True,
            "fiscal_book_current_share_scope_reviewed":True}
        proof={"schema":v.FINANCIAL_BASIS,"isin":ISIN,"annual_sha256":review["annual_sha256"],"common_equity_basis":basis}
        raw=json.dumps(proof).encode()
        review["basis_document"]={"file":"basis.json","sha256":sha256(raw).hexdigest()}
        body={"schema":v.SIGNED_VERSION,"authorization_attested":True,"reviewed_on":"2026-11-28",
              "expires_on":"2026-12-15","companies":[review]}
        with TemporaryDirectory() as folder:
            root=Path(folder);manifest=root/"valuation-basis.json";key_path=root/"key.bin";key_path.write_bytes(public)
            (root/"basis.json").write_bytes(raw)
            manifest.write_text(json.dumps({"payload":body,"signature":base64.b64encode(key.sign(a.canonical(body))).decode()}))
            with patch.object(v.iv,"permitted",return_value=True),patch.dict("os.environ",{a.PIN_ENV:sha256(public).hexdigest(),
                    "ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256":"f"*64}):
                loaded=v.reviews(manifest,today=DAY,key_path=key_path)[ISIN]
                result=v.calculate(loaded,annual,share,price,[],DAY,assumption_policy=policy)
                self.assertEqual(result["status"],"RECONCILED_FINANCIAL_CONDITIONAL_SCENARIOS")
                self.assertEqual(result["audited_common_equity_cr"],480)
                self.assertEqual(set(result["models"]),{"RESIDUAL_INCOME"})
                self.assertFalse(result["qualified"])
                self.assertEqual(result["models"]["RESIDUAL_INCOME"]["book_reference_date"],annual["period"])
                self.assertIsNone(v.primary_scenario(result))
                self.assertEqual(v.calculate(loaded,annual,share,price,[],DAY,assumption_policy=None)["reason"],
                    "REVIEWED_ASSUMPTIONS_REQUIRED")
                changed={**annual,"reported_parent_equity":{**annual["reported_parent_equity"],"parent_equity_cr":525}}
                self.assertEqual(v.calculate(loaded,changed,share,price,[],DAY,assumption_policy=policy)["reason"],
                    "REVIEWED_COMMON_EQUITY_AND_REGULATORY_CAPITAL_REQUIRED")
                self.assertEqual(v.calculate(review,annual,share,price,[],DAY,assumption_policy=policy)["reason"],
                    "INDEPENDENT_ISSUER_REVIEW_REQUIRED")
                (root/"basis.json").write_bytes(raw+b" ")
                self.assertEqual(v.reviews(manifest,today=DAY,key_path=key_path),{})

    def test_optional_financial_dividend_model_requires_exact_signed_common_distribution(self):
        review,annual,share,price=inputs()
        common={"isin":ISIN,"operator_reviewed":True,"scope":"CONSOLIDATED_INR_CRORE","sector_type":"FINANCIAL",
            "fiscal_period_end":annual["period"],"review_date":review["review_date"],"price_date":price["price_date"],
            "price_basis":"ACTUAL_UNADJUSTED_INR","same_share_basis":True,"price_inr":100,"diluted_shares_cr":10}
        policy={"scenarios":{"DIVIDEND_DISCOUNT":review["scenarios"]["FCFE"]}}
        self.assertEqual(v.financial_dividend_model(review,annual,common,policy,DAY)[1],
                         "EXACT_REPORTED_PARENT_DIVIDENDS_REQUIRED")
        annual["cash_flow_ytd"]["reported_components_cr"]["parent_dividends_paid_cr"]=-20
        basis={"period":annual["period"],"outflow_sign":"NEGATIVE_CASH_FLOW",
            "reported_parent_dividends_cr":20,"noncommon_dividends_cr":2,"annual_common_dividends_cr":18,
            "common_dividend_scope_reviewed":True,"payout_sustainability_reviewed":True,
            "regulatory_distribution_capacity_reviewed":True,"current_share_basis_reviewed":True}
        review["_financial_dividend_basis"]=basis
        result,gap=v.financial_dividend_model(review,annual,common,policy,DAY)
        self.assertIsNone(gap)
        self.assertEqual(result["model"],"DIVIDEND_DISCOUNT")
        self.assertEqual(result["cash_base_cr"],18)
        self.assertFalse(result["qualified"])
        for mutation in ({"outflow_sign":"POSITIVE_MAGNITUDE"},{"annual_common_dividends_cr":20},
                         {"regulatory_distribution_capacity_reviewed":False},{"period":"2025-03-31"}):
            self.assertIsNone(v.financial_dividend_model({**review,"_financial_dividend_basis":{**basis,**mutation}},
                              annual,common,policy,DAY)[0])
        self.assertEqual(v.financial_dividend_model(review,annual,common,{},DAY)[1],"SIGNED_DIVIDEND_ASSUMPTIONS_REQUIRED")

    def test_signed_capital_movements_reconcile_rights_and_option_conversion(self):
        import base64,json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        a=v.reviewed_valuation_assumptions
        key=Ed25519PrivateKey.generate()
        public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        review,annual,interim,share,price=balance_inputs()
        review.pop("_basis_version")
        scenarios=review.pop("scenarios")
        policy={"policy_id":"NONFIN_2026Q4","sha256":"e"*64,"scenarios":scenarios}
        review["assumption_policy"]={"policy_id":policy["policy_id"],"sha256":policy["sha256"]}
        review["dilution_financing_reviewed"]=True
        opening=v.capital_counts(share["share_capital"])
        after_rights={**opening,"outstanding_shares":110000000,"fully_paid_shares":110000000,
                      "fully_diluted_shares":112000000,"esop_shares":2000000}
        after_conversion={**after_rights,"outstanding_shares":111000000,"fully_paid_shares":111000000,
                          "esop_shares":1000000}
        docs=[b"synthetic rights allotment and option grant evidence",b"synthetic option conversion evidence"]
        movements=[{"date":day,"action_type":kind,"source":{"file":f"movement-{i}.txt","sha256":sha256(docs[i]).hexdigest()},
                    "before":before,"after":after,"valuation_financing_reviewed":True}
                    for i,(day,kind,before,after) in enumerate((("2026-10-15","RIGHTS",opening,after_rights),
                        ("2026-11-20","OTHER",after_rights,after_conversion)))]
        review["reviewed_current_diluted_shares"]=112000000
        bridge={"schema":v.CAPITAL_BRIDGE_VERSION,"isin":ISIN,"share_sha256":share["source_sha256"],
                "through":price["price_date"],"complete_reviewed":True,"no_movements_confirmed":False,"movements":movements}
        proof={"schema":v.BRIDGE_VERSION,"isin":ISIN,"annual_sha256":review["annual_sha256"],
               "reference_balance_bridge":review.pop("reference_balance_bridge"),"capital_bridge":bridge}
        raw=json.dumps(proof).encode()
        review["basis_document"]={"file":"basis.json","sha256":sha256(raw).hexdigest()}
        body={"schema":v.SIGNED_VERSION,"authorization_attested":True,"reviewed_on":"2026-11-28",
              "expires_on":"2026-12-15","companies":[review]}
        events=[{"date":m["date"],"action_type":m["action_type"]} for m in movements]
        with TemporaryDirectory() as folder:
            root=Path(folder);manifest=root/"valuation-basis.json";key_path=root/"key.bin";key_path.write_bytes(public)
            (root/"basis.json").write_bytes(raw)
            for i,doc in enumerate(docs):(root/f"movement-{i}.txt").write_bytes(doc)
            manifest.write_text(json.dumps({"payload":body,"signature":base64.b64encode(key.sign(a.canonical(body))).decode()}))
            with patch.object(v.iv,"permitted",return_value=True),patch.dict("os.environ",{a.PIN_ENV:sha256(public).hexdigest(),
                    "ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256":"f"*64}):
                loaded=v.reviews(manifest,today=DAY,key_path=key_path)[ISIN]
                self.assertEqual(v.share_basis(loaded,share,price,events),112000000)
                points=v.reported_balance_checkpoints(annual,interim,price,DAY)
                result=v.calculate(loaded,annual,share,price,events,DAY,checkpoints=points,assumption_policy=policy)
                self.assertEqual(result["status"],"RECONCILED_CONDITIONAL_SCENARIOS")
                self.assertEqual(result["capital_movement_basis"],v.CAPITAL_BRIDGE_VERSION)
                self.assertFalse(result["qualified"])
                self.assertIsNone(v.share_basis(loaded,share,price,events+[{"date":"2026-11-21","action_type":"BONUS"}]))
                self.assertIsNone(v.share_basis({**loaded,"dilution_financing_reviewed":False},share,price,events))
                self.assertIsNone(v.share_basis({**loaded,"_signed_issuer_review_sha256":None},share,price,events))
                bad=deepcopy(loaded);bad["_verified_capital_bridge"]["movements"][1]["before"]=opening
                self.assertIsNone(v.share_basis(bad,share,price,events))
                bad=deepcopy(loaded);bad["_verified_capital_bridge"]["movements"].reverse()
                self.assertIsNone(v.share_basis(bad,share,price,events))
                bad=deepcopy(loaded);bad["_verified_capital_bridge"]["movements"][1]["valuation_financing_reviewed"]=False
                self.assertIsNone(v.share_basis(bad,share,price,events))
                self.assertIsNone(v.share_basis({**loaded,"reviewed_current_diluted_shares":112000001},share,price,events))
                (root/"movement-1.txt").write_bytes(b"tampered")
                self.assertEqual(v.reviews(manifest,today=DAY,key_path=key_path),{})

    def test_observed_ratio_is_not_inferred_from_date_and_action_type(self):
        from app.capital_reconciliation import multiplier,matches_ratio
        from fractions import Fraction
        self.assertEqual(multiplier("1/2"),Fraction(1,2))
        self.assertIsNone(multiplier("1e99999999"))
        self.assertFalse(matches_ratio({"multiplier_exact":"3"},Fraction(2)))
        self.assertFalse(matches_ratio({"multiplier_exact":"invalid"},Fraction(2)))
        self.assertTrue(matches_ratio({"action_type":"SPLIT"},Fraction(2)))

    def test_signed_capital_chain_preserves_split_ratio_and_explicit_empty_review(self):
        review,annual,share,price=inputs()
        opening=v.capital_counts(share["share_capital"])
        review.update(_basis_version=v.SIGNED_VERSION,_signed_issuer_review_sha256="f"*64)
        bridge={"schema":v.CAPITAL_BRIDGE_VERSION,"isin":ISIN,"share_sha256":share["source_sha256"],
                "through":price["price_date"],"complete_reviewed":True,"no_movements_confirmed":True,"movements":[]}
        review["_verified_capital_bridge"]=bridge
        self.assertEqual(v.share_basis(review,share,price,[]),100000000)
        event={"date":"2026-11-01","action_type":"SPLIT"}
        self.assertIsNone(v.share_basis(review,share,price,[event]))
        bridge["no_movements_confirmed"]=False
        self.assertIsNone(v.share_basis(review,share,price,[]))
        after={k:2*value for k,value in opening.items()}
        movement={**event,"source":{"file":"split.pdf","sha256":"d"*64},"before":opening,
                  "after":after,"valuation_financing_reviewed":True,"ratio_numerator":2,"ratio_denominator":1}
        bridge["movements"]=[movement]
        review["reviewed_current_diluted_shares"]=200000000
        self.assertEqual(v.share_basis(review,share,price,[event]),200000000)
        self.assertEqual(v.share_basis(review,share,price,[{**event,"multiplier_exact":"2"}]),200000000)
        self.assertIsNone(v.share_basis(review,share,price,[{**event,"multiplier_exact":"3"}]))
        self.assertIsNone(v.share_basis(review,share,price,[{**event,"multiplier_conflict":True}]))
        movement["ratio_numerator"]=3
        self.assertIsNone(v.share_basis(review,share,price,[event]))
        movement["ratio_numerator"]=2
        bridge["share_sha256"]="e"*64
        self.assertIsNone(v.share_basis(review,share,price,[event]))
