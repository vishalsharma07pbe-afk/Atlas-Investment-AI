import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from scripts.finance_source_setup import Store, Controller, validate_pair, certificate, render, Rejected, today
from scripts.finance_source_sync import SourceSync
from scripts.finance_observation_spool import ObservationSpool
import base64

def fixture():
    key=rsa.generate_private_key(public_exponent=65537,key_size=3072).public_key()
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    digest=hashlib.sha256(der).hexdigest()
    pair={"version":1,"origin":"http://127.0.0.1:5173","recipient":digest,"token":"a"*43,"expiresAt":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=1)).isoformat()}
    def fetch(url,token,publisher=False):
        assert url==pair["origin"]+"/api/v1/finance/inbox/publisher/recipient" and token==pair["token"] and publisher
        return {"revision":1,"publicSpki":base64.b64encode(der).decode(),"recipient":digest}
    return pair,fetch
class SetupTest(unittest.TestCase):
    def test_encrypted_binding_and_no_secret_in_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);root.chmod(0o700);store=Store(root,bytes(32));c=Controller(store)
            p,fetch=fixture();c.pair(p,fetch)
            self.assertEqual(Store(root,bytes(32)).load()["pairing"],p)
            self.assertEqual(c.public_status(p["origin"],p["recipient"]),{"version":1,"gmail":"not-configured","outlook":"not-configured","sms":"not-configured"})
            for origin,recipient in [("https://example.test",p["recipient"]),(p["origin"],"b"*64)]:
                with self.assertRaises(Rejected):c.public_status(origin,recipient)
            self.assertNotIn(p["token"].encode(),(root/"setup.enc").read_bytes())
            self.assertNotIn(p["token"].encode(),render(c,"csrf"))
            self.assertEqual(os.stat(root/"setup.enc").st_mode&0o777,0o600)
            with self.assertRaises(Exception):Store(root,b"x"*32).load()
            p2,f2=fixture()
            with self.assertRaises(Rejected):c.pair(p2,f2)
            self.assertEqual(store.load()["pairing"],p)
            for origin in ["https://example.test","http://127.0.0.1:5173/path","http://127.0.0.1:5182"]:
                with self.assertRaises(Rejected):validate_pair({**p,"origin":origin})
    def test_tls_certificate_reuses_identity_and_rejects_changed_ip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);c,k=certificate(root,"192.168.1.20")
            original=c.read_bytes();self.assertEqual(certificate(root,"192.168.1.20")[0].read_bytes(),original)
            self.assertEqual(k.stat().st_mode&0o777,0o600)
            with self.assertRaises(Rejected):certificate(root,"192.168.1.21")
    def test_per_source_checkpoint_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool=ObservationSpool(tmp,bytes(32),"a"*64)
            rule={"sender":"TESTBANK","template":"INR {amount} debited on {date}.","direction":"debit","method":"UPI"}
            now=int(dt.datetime.now(dt.timezone.utc).timestamp())
            g={"gmail":{"folder":"Label_test","rules":[rule]}}
            o={"outlook":{"folder":"a"*30,"rules":[rule]}}
            a=SourceSync(spool,g,now-100,now,namespace="gmail");b=SourceSync(spool,o,now-100,now,namespace="outlook")
            self.assertNotEqual(a.path,b.path);self.assertNotEqual(a.aad,b.aad)
            with self.assertRaises(Rejected):SourceSync(spool,g,now-100,now,namespace="outlook")
if __name__=="__main__":unittest.main()
