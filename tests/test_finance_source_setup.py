import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from scripts.finance_source_setup import Store, Controller, validate_pair, publisher_expiry, certificate, render, Rejected, today
from scripts.finance_source_sync import SourceSync
from scripts.finance_observation_spool import ObservationSpool
import base64
import http.client
import threading
import urllib.parse
from http.server import HTTPServer
from scripts.finance_source_setup import handler_for_setup

def fixture():
    key=rsa.generate_private_key(public_exponent=65537,key_size=3072).public_key()
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    digest=hashlib.sha256(der).hexdigest()
    pair={"version":1,"origin":"http://127.0.0.1:5173","recipient":digest,"token":"a"*43,"expiresAt":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=1)).isoformat(timespec="microseconds").replace("+00:00","123Z")}
    def fetch(url,token,publisher=False):
        assert url==pair["origin"]+"/api/v1/finance/inbox/publisher/recipient" and token==pair["token"] and publisher
        return {"revision":1,"publicSpki":base64.b64encode(der).decode(),"recipient":digest}
    return pair,fetch
class SetupTest(unittest.TestCase):
    def test_java_instant_precision_and_expiry_limits(self):
        base="2026-12-31T12:28:20"
        for suffix,microsecond in [("Z",0),(".3Z",300000),(".370Z",370000),(".370450Z",370450),(".370450336Z",370450),(".370450336+00:00",370450)]:
            with self.subTest(suffix=suffix):
                self.assertEqual(publisher_expiry(base+suffix),dt.datetime(2026,12,31,12,28,20,microsecond,tzinfo=dt.timezone.utc))
        for value in (None,123,base,base+".3704503361Z",base+".abcZ",base+"+01:60",base+"+24:00","2026-02-30T12:28:20Z"):
            with self.subTest(value=value):
                with self.assertRaises(Rejected):publisher_expiry(value)
        p,fetch=fixture()
        current=dt.datetime(2026,12,1,12,28,20,tzinfo=dt.timezone.utc)
        expiry={**p,"expiresAt":base+".370450336Z"}
        self.assertEqual(validate_pair(expiry,now=current,verify=True,fetch=fetch),expiry)
        for invalid in (current.isoformat(),(current+dt.timedelta(days=32)).isoformat()):
            with self.assertRaises(Rejected):
                validate_pair({**p,"expiresAt":invalid},now=current,verify=True,fetch=fetch)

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
    def test_same_origin_pairing_form_and_redacted_failure_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);root.chmod(0o700)
            controller=Controller(Store(root,bytes(32)))
            package,fetch=fixture()
            # Keep the actual controller validation/storage path, replacing
            # only the local publisher recipient response.
            original_pair=controller.pair
            controller.pair=lambda value:original_pair(value,fetch)
            csrf="synthetic-form-token"
            server=HTTPServer(("127.0.0.1",0),handler_for_setup(controller,"127.0.0.1:0",csrf))
            host="127.0.0.1:"+str(server.server_port)
            server.RequestHandlerClass=handler_for_setup(controller,host,csrf)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            def call(method="GET",origin=None,form=None):
                conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                headers={}
                body=None
                if form is not None:
                    headers["Content-Type"]="application/x-www-form-urlencoded"
                    headers["Sec-Fetch-Site"]="same-origin"
                    body=urllib.parse.urlencode(form)
                if origin is not None:headers["Origin"]=origin
                try:
                    conn.request(method,"/",body=body,headers=headers)
                    res=conn.getresponse()
                    return res.status,dict(res.getheaders()),res.read()
                finally:conn.close()
            try:
                status,headers,body=call()
                self.assertEqual(status,200)
                self.assertEqual(headers["Referrer-Policy"],"same-origin")
                self.assertIn("form-action 'self'",headers["Content-Security-Policy"])
                form={"action":"pair","csrf":csrf,"package":json.dumps(package)}
                for origin in (None,"null","http://example.test"):
                    status,_,body=call("POST",origin,form)
                    self.assertEqual(status,400)
                    self.assertIn(b"LOCAL_FORM_ORIGIN",body)
                    self.assertNotIn(package["token"].encode(),body)
                status,_,body=call("POST","http://"+host,{**form,"csrf":"wrong"})
                self.assertEqual(status,400)
                self.assertIn(b"LOCAL_FORM_CSRF",body)
                status,_,body=call("POST","http://"+host,{**form,"package":"not-json"})
                self.assertEqual(status,400)
                self.assertIn(b"PAIR_PACKAGE_FORMAT",body)
                status,_,body=call("POST","http://"+host,{**form,"package":json.dumps({**package,"expiresAt":"invalid"})})
                self.assertEqual(status,400)
                self.assertIn(b"PAIR_PACKAGE_FIELDS",body)
                self.assertNotIn(package["token"].encode(),body)
                status,_,body=call("POST","http://"+host,form)
                self.assertEqual(status,200)
                self.assertIn(b"Recipient verified",body)
                self.assertNotIn(package["token"].encode(),body)
                self.assertEqual(controller.state["pairing"],package)
            finally:
                server.shutdown();thread.join(5);server.server_close()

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
