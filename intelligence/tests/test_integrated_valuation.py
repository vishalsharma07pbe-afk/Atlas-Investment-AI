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
class IntegratedValuationTests(unittest.TestCase):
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
