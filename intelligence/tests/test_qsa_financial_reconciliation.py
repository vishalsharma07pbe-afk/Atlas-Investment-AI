import unittest
from datetime import date
from unittest.mock import patch
from app import qsa_financial_reconciliation as f
from app import quant_stock_review as q

class QsaFinancialTest(unittest.TestCase):
    def test_no_splice_and_conflict(self):
        a={"isin":"INE002A01018","period":"2026-03-31","source_sha256":"a"*64,"source_url":"https://example.test/a","year_to_date":{"revenue":100,"net_profit":20}}
        b={**a,"source_sha256":"b"*64,"year_to_date":{"revenue":110,"net_profit":20}}
        with patch.object(f,"valid_annual",return_value=True):
            self.assertEqual(f.reconcile({},[a,b],a["isin"],date(2026,12,10))["status"],"ISSUER_SOURCE_CONFLICT")
            b["year_to_date"]={"revenue":100,"net_profit":20}
            out=f.reconcile({},[a,b],a["isin"],date(2026,12,10))
            self.assertEqual(out["issuer_facts"]["REVENUE"],100)
            self.assertEqual(len(out["sources"]),2)
    def test_same_document_alternative_views_cannot_hide_conflict_or_audit_opinion(self):
        i="INE002A01018";today=date(2026,12,10)
        a={"isin":i,"period":"2026-03-31","source_sha256":"a"*64,
           "source_url":"https://example.test/a","year_to_date":{"revenue":100,"net_profit":20}}
        b={**a,"year_to_date":{"revenue":100,"total_income":120,"owners_profit":19}}
        c={**a,"source_sha256":"b"*64,"year_to_date":{"net_profit":22}}
        with patch.object(f,"valid_annual",return_value=True):
            out=f.reconcile({},[a,b,c],i,today)
            self.assertEqual(out["status"],"ISSUER_SOURCE_CONFLICT")
            self.assertIn("NET_PROFIT",out["conflicting_metrics"])
            a["audit_opinion"]="ADVERSE_OPINION"
            b["audit_opinion"]="UNMODIFIED_OPINION"
            out=f.reconcile({},[a,b],i,today)
            self.assertIn("AUDIT_OPINION",out["conflicting_metrics"])
            self.assertIn("QSA_AUDIT_OPINION_REVIEW",f.conflict_codes(out,[]))

    def test_native_units_and_income_only_not_cash_flow(self):
        a={"isin":"INE002A01018","period":"2026-03-31","source_sha256":"a"*64,"source_url":"https://example.test/a","units":"INR_CRORE","year_to_date":{"revenue":100,"net_profit":20},"cash_flow_ytd":{"period_basis":"FULL_FISCAL_YEAR","operating_cash_flow_cr":30}}
        with patch.object(f,"valid_annual",return_value=True):
            out=f.reconcile({},[a],a["isin"],date(2026,12,10))
            self.assertEqual(out["issuer_units"]["REVENUE"],"INR_CRORE")
            self.assertEqual(out["issuer_facts"]["OPERATING_CASH_FLOW"],30)
            a["status"]="REPORTED_AUDITED_INCOME_ONLY"
            out=f.reconcile({},[a],a["isin"],date(2026,12,10))
            self.assertEqual(out["issuer_facts"]["REVENUE"],100)
            self.assertNotIn("OPERATING_CASH_FLOW",out["issuer_facts"])
    def test_complete_conditional_score_and_withholding(self):
        domains=[q._domain(k,w,[q._test("OBSERVED",1,True,"TEST")]) for k,w in (("SOLVENCY",25),("VALUATION",20),("BUSINESS_QUALITY",20),("TECHNICAL",20),("OWNERSHIP",15))]
        base={"domains":domains,"venue_technical_criteria":[{"id":1,"exchange":"NSE","as_of":"2026-12-09","horizon":120,"criteria":[q._test("MOMENTUM",2,True,"TEST")]}]}
        rec={"status":"ISSUER_REPORTED_ONLY","issuer_source_sha256":"a"*64,"period":"2026-03-31","issuer_facts":{"TOTAL_EQUITY":100,"BORROWINGS_PLUS_LEASES":50,"OPERATING_CASH_FLOW":20}}
        sector={"sector":"NON_FINANCIAL","period":rec["period"],"annual_source_sha256":"a"*64}
        def read(*args):return {"status":"CONDITIONAL_MULTIPLE_EXPERIMENT","as_of":"2026-12-09","current_multiple":15,"historical_median_multiple":20}
        args=(base,rec,{"isin":"INE002A01018"},[],date(2026,12,10))
        out=f.complete(*args,sector,read)[0]
        self.assertEqual(out["total_score"],100);self.assertFalse(out["qualified"])
        base["quarterly_reconciliation"]=[{"qualified":False,"status":"CONFLICT_REVIEW"}]
        self.assertIsNone(f.complete(*args,sector,read)[0]["total_score"])
        base["quarterly_reconciliation"]=[]
        self.assertIsNone(f.complete(*args,None,read)[0]["total_score"])
        rec["status"]="ISSUER_SOURCE_CONFLICT"
        self.assertIsNone(f.complete(*args,sector,read)[0]["total_score"])
