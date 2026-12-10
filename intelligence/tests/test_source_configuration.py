import unittest
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from app import source_configuration as c,publisher_scope as s
NOW=datetime(2026,12,9,tzinfo=timezone.utc)
class SourceConfigurationTests(unittest.TestCase):
    def fixture(self):
        row={"publisher":"RBI","objective":"MACRO_NUMERIC","identity":"RBI","url":"https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx","kind":"INDEX","valid_until":None,"permission_reference":None}
        root={"schema":"ATLAS-PUBLISHER-REVIEW-CANDIDATES-1","authorization_attested":False,"sources":[row]}
        approvals={"schema":"ATLAS-EXPLICIT-SOURCE-APPROVALS-1","approved":[{"candidate_id":c.candidate_id(row),"rights_confirmed":True,"valid_until":"2027-01-01T00:00:00Z","permission_reference":"synthetic-review"}]}
        return root,approvals,{"schema":s.VERSION,"sources":[]}
    def test_proposal_never_invents_permissions_or_overwrites(self):
        root,approved,existing=self.fixture()
        result=c.proposal(root,approved,existing,NOW)
        self.assertEqual(len(s.validate_manifest(result,NOW)[0]),1)
        self.assertEqual(existing["sources"],[])
        with self.assertRaises(ValueError):c.proposal(root,approved,result,NOW)
        approved["approved"][0]["rights_confirmed"]=False
        with self.assertRaises(ValueError):c.proposal(root,approved,existing,NOW)
    def test_expired_approval_rejected_and_pins_not_printed(self):
        root,approved,existing=self.fixture()
        approved["approved"][0]["valid_until"]=NOW.isoformat()
        with self.assertRaises(ValueError):c.proposal(root,approved,existing,NOW)
        with TemporaryDirectory() as d:
            path=Path(d)
            (path/"valuation-review-public-key.bin").write_bytes(b"a"*32)
            pin=sha256(b"a"*32).hexdigest()
            report=c.audit(root,{c.PINS[0]:pin},set(),NOW,existing,key_dir=path)
            self.assertEqual(report["review_pins"][c.PINS[0]],"PIN_MATCHES_PUBLIC_KEY")
            self.assertNotIn(pin,str(report))
            conflict=c.audit(root,{c.PINS[0]:pin,c.PINS[1]:pin},set(),NOW,existing,key_dir=path)
            self.assertEqual(conflict["review_pins"][c.PINS[0]],"CONFLICTING_REVIEW_PIN")
        self.assertFalse(report["activation_performed"])
    def test_both_compose_variants_pass_the_independent_valuation_pin(self):
        for name in ("docker-compose.yml","docker-compose.production.yml"):
            text=(c.ROOT/name).read_text()
            self.assertIn("ATLAS_VALUATION_REVIEW_TRUST_KEY_SHA256: $"+"{ATLAS_VALUATION_REVIEW_TRUST_KEY_SHA256:-}",text)
    def test_stock_adjustment_and_historical_pin_diagnostics(self):
        root,_,existing=self.fixture()
        with TemporaryDirectory() as d:
            path=Path(d)
            (path/"historical-review-public-key.bin").write_bytes(b"h"*32)
            pin=sha256(b"h"*32).hexdigest()
            hist=c.PINS[2]
            nse="ATLAS_UPSTOX_PRICE_ADJUSTED_NSE_CONFIRMED"
            bse="ATLAS_UPSTOX_PRICE_ADJUSTED_BSE_CONFIRMED"
            expiry=c.EXPIRES[0]
            env={hist:pin,nse:"true",bse:"false",expiry:"2027-01-01T00:00:00Z"}
            report=c.audit(root,env,set(),NOW,existing,key_dir=path)
            self.assertEqual(report["review_pins"][hist],"PIN_MATCHES_PUBLIC_KEY")
            self.assertEqual(report["flags"][nse],"ENABLED")
            self.assertEqual(report["flags"][bse],"DISABLED")
            self.assertNotIn(pin,str(report))
            report=c.audit(root,{**env,c.PINS[0]:pin},set(),NOW,existing,key_dir=path)
            self.assertEqual(report["review_pins"][hist],"CONFLICTING_REVIEW_PIN")
            self.assertEqual(report["review_pins"][c.PINS[0]],"CONFLICTING_REVIEW_PIN")
            report=c.audit(root,env,{hist,expiry},NOW,existing,key_dir=path)
            self.assertEqual(report["review_pins"][hist],"AMBIGUOUS")
            self.assertEqual(report["archive_expiries"][expiry],"AMBIGUOUS")
