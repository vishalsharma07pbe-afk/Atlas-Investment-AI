import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit,urlencode
from urllib.request import urlopen
from scripts.finance_source_enrollment import GrantVault,enroll_loopback,Rejected
from scripts.finance_source_oauth import PROVIDERS
KEY=bytes(range(32))
CONFIG={"folder":"Label_42","rules":[{"sender":"test@example.test","template":"INR {amount} debited on {date}.","direction":"debit","method":"UPI"}]}
def grant(access="synthetic-access",refresh="synthetic-refresh",expires=1000):
    return {"provider":"gmail","scope":PROVIDERS["gmail"][2],"access_token":access,"refresh_token":refresh,"expires_at":expires}
class SourceEnrollmentTest(unittest.TestCase):
    def vault(self,path,recipient="a"*64,config=CONFIG):
        return GrantVault(path,KEY,recipient,"gmail","client",config)
    def test_store_pin_refresh_restart_and_disconnect(self):
        with tempfile.TemporaryDirectory() as tmp:
            v=self.vault(tmp)
            with v.locked():v.save(grant())
            self.assertNotIn(b"synthetic-refresh",Path(tmp,"gmail.grant.enc").read_bytes())
            self.assertEqual(self.vault(tmp).token(wall=10),"synthetic-access")
            with self.assertRaises(Rejected):self.vault(tmp,"b"*64).load()
            with self.assertRaises(Rejected):self.vault(tmp,config={**CONFIG,"folder":"Label_43"}).load()
            original=Path(tmp,"gmail.grant.enc").read_bytes()
            def fail(*_):raise Rejected("network")
            with self.assertRaises(Rejected):v.token(wall=1000,transport=fail)
            self.assertEqual(Path(tmp,"gmail.grant.enc").read_bytes(),original)
            def renew(url,form):
                self.assertEqual(url,PROVIDERS["gmail"][1]);self.assertEqual(form["refresh_token"],"synthetic-refresh")
                return {"token_type":"Bearer","access_token":"new-access","refresh_token":"new-refresh","expires_in":3600}
            self.assertEqual(v.token(wall=1000,transport=renew),"new-access")
            self.assertEqual(self.vault(tmp).load()["refresh_token"],"new-refresh")
            seen=[]
            self.assertIn("revoked",v.disconnect(remote=True,transport=lambda u,f:seen.append((u,f))))
            self.assertEqual(seen[0][1]["token"],"new-refresh");self.assertIsNone(v.load())
    def test_loopback_browser_and_mocked_exchange(self):
        with tempfile.TemporaryDirectory() as tmp:
            v=self.vault(tmp);threads=[]
            def browser(url):
                q=parse_qs(urlsplit(url).query);redirect=q["redirect_uri"][0]
                def callback():
                    with urlopen(redirect+"?"+urlencode({"code":"synthetic-code","state":q["state"][0]}),timeout=5) as response:
                        self.assertEqual(response.status,200)
                        self.assertNotIn(b"synthetic-code",response.read())
                thread=threading.Thread(target=callback);threads.append(thread);thread.start();return True
            def exchange(url,form):
                self.assertEqual(url,PROVIDERS["gmail"][1]);self.assertEqual(form["code"],"synthetic-code")
                self.assertTrue(form["code_verifier"])
                return {"token_type":"Bearer","access_token":"synthetic-access","refresh_token":"synthetic-refresh","expires_in":3600,"scope":PROVIDERS["gmail"][2]}
            enroll_loopback(v,browser=browser,transport=exchange,timeout=10)
            for thread in threads:thread.join(5)
            self.assertEqual(v.load()["access_token"],"synthetic-access")
            with self.assertRaises(Rejected):enroll_loopback(v,browser=lambda _:self.fail("replaced grant"))
if __name__=="__main__":
    unittest.main()
