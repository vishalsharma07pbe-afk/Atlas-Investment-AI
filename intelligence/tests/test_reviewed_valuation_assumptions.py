import base64
import json
import tempfile
import unittest
from copy import deepcopy
from datetime import date
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app import reviewed_valuation_assumptions as a


class ReviewedAssumptionTests(unittest.TestCase):
    def test_signed_sector_policy_is_bounded_and_revocable(self):
        key=Ed25519PrivateKey.generate()
        public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        cases=[{"case":name,"growth_percent":growth,"discount_percent":discount,"terminal_growth_percent":2}
               for name,growth,discount in (("BEAR",0,15),("BASE",5,12),("BULL",10,10))]
        body={"schema":a.VERSION,"policy_id":"NONFIN_2026Q4","sector_type":"NON_FINANCIAL",
              "reviewed_on":"2026-12-01","expires_on":"2026-12-31",
              "scenarios":{"FCFF":cases,"FCFE":deepcopy(cases)}}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"valuation-assumptions.json";key_path=Path(folder)/"valuation-review-public-key.bin"
            key_path.write_bytes(public)
            def write(value):
                path.write_text(json.dumps({"payload":value,"signature":base64.b64encode(
                    key.sign(a.canonical(value))).decode()}))
            with patch.dict("os.environ",{a.PIN_ENV:sha256(public).hexdigest(),
                                       "ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256":"f"*64}):
                write(body)
                result=a.read(date(2026,12,8),path,key_path)
                self.assertEqual(result["sha256"],sha256(a.canonical(body)).hexdigest())
                self.assertIsNone(a.read(date(2027,1,1),path,key_path))
                tampered=json.loads(path.read_text());tampered["payload"]["scenarios"]["FCFF"][1]["growth_percent"]=30
                path.write_text(json.dumps(tampered))
                self.assertIsNone(a.read(date(2026,12,8),path,key_path))
                bad=deepcopy(body);bad["scenarios"]["FCFF"][0]["growth_percent"]=20
                write(bad)
                self.assertIsNone(a.read(date(2026,12,8),path,key_path))
                write(body)
                with patch.dict("os.environ",{"ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256":sha256(public).hexdigest()}):
                    self.assertIsNone(a.read(date(2026,12,8),path,key_path))
            self.assertIsNone(a.read(date(2026,12,8),path,key_path))

    def test_signed_financial_policy_is_separate_and_bounded(self):
        key=Ed25519PrivateKey.generate()
        public=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)
        cases=[{"case":name,"roe_percent":roe,"retention_percent":50,"terminal_roe_percent":roe,
                "discount_percent":discount,"terminal_growth_percent":2}
               for name,roe,discount in (("BEAR",8,15),("BASE",12,12),("BULL",16,10))]
        body={"schema":a.VERSION,"policy_id":"FIN_2026Q4","sector_type":"FINANCIAL",
              "reviewed_on":"2026-12-01","expires_on":"2026-12-31",
              "scenarios":{"RESIDUAL_INCOME":cases}}
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"financial.json";key_path=Path(folder)/"key.bin";key_path.write_bytes(public)
            def write(value):
                path.write_text(json.dumps({"payload":value,"signature":base64.b64encode(key.sign(a.canonical(value))).decode()}))
            with patch.dict("os.environ",{a.PIN_ENV:sha256(public).hexdigest(),"ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256":"f"*64}):
                write(body)
                self.assertIsNone(a.read(date(2026,12,8),path,key_path))
                self.assertEqual(a.read(date(2026,12,8),path,key_path,sector_type="FINANCIAL")["sha256"],sha256(a.canonical(body)).hexdigest())
                both=deepcopy(body)
                both["scenarios"]["DIVIDEND_DISCOUNT"]=[{"case":name,"growth_percent":growth,
                    "discount_percent":discount,"terminal_growth_percent":2}
                    for name,growth,discount in (("BEAR",0,15),("BASE",5,12),("BULL",10,10))]
                write(both)
                self.assertIsNotNone(a.read(date(2026,12,8),path,key_path,sector_type="FINANCIAL"))
                both["scenarios"]["DIVIDEND_DISCOUNT"][1]["discount_percent"]=3;write(both)
                self.assertIsNone(a.read(date(2026,12,8),path,key_path,sector_type="FINANCIAL"))
                bad=deepcopy(body);bad["scenarios"]["RESIDUAL_INCOME"][0]["roe_percent"]=20;write(bad)
                self.assertIsNone(a.read(date(2026,12,8),path,key_path,sector_type="FINANCIAL"))
