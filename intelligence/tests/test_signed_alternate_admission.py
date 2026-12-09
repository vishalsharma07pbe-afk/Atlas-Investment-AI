import unittest
from datetime import date
from app import integrated_valuation as v, publisher_integration as p

class SignedAlternateAdmissionTests(unittest.TestCase):
    def test_unsigned_review_never_admits_alternate_statement(self):
        review={"operator_reviewed":True,"_basis_version":v.BRIDGE_VERSION}
        result=v.calculate(review,{}, {},{},[],date(2026,12,9),alternate=True)
        self.assertEqual(result["reason"],"INDEPENDENT_ISSUER_REVIEW_REQUIRED")
    def test_same_period_native_alternate_conflicts_use_values_not_hash(self):
        a={"isin":"INE002A01018","period":"2026-03-31","scope":"CONSOLIDATED","units":"INR_CRORE",
           "year_to_date_audit_status":"Audited","audit_opinion":"NOT_ESTABLISHED",
           "source_sha256":"a"*64,"year_to_date":{"revenue":100.0}}
        self.assertFalse(p.conflicts(a,{**a,"source_sha256":"b"*64,"year_to_date":{"revenue":100.01}}))
        self.assertTrue(p.conflicts(a,{**a,"year_to_date":{"revenue":101.0}}))
        self.assertFalse(p.conflicts(a,{**a,"period":"2025-03-31","year_to_date":{"revenue":101.0}}))
