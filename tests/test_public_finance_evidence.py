import datetime as dt
from email.message import Message
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from scripts.public_finance_evidence import collect, download, load_catalog, MAX_BYTES, next_delay, publish_signed

class Response(BytesIO):
    status = 200
    def __init__(self,url,data,mime="text/html"):
        super().__init__(data)
        self.url=url
        self.headers=Message()
        self.headers["Content-Type"]=mime
    def geturl(self):
        return self.url

class TestPublicEvidence(unittest.TestCase):
    def test_fixed_sources_changes_and_unavailable(self):
        seen=[]
        def fetch(url):
            seen.append(url)
            return Response(url,b"synthetic public fixture")
        with tempfile.TemporaryDirectory() as tmp:
            a=collect(tmp,fetch,0,dt.datetime(2025,1,1,tzinfo=dt.timezone.utc))
            self.assertEqual(seen,[r["url"] for r in load_catalog().values()])
            self.assertTrue(all(r["status"]=="Downloaded" for r in a["records"]))
            self.assertEqual(len(list((Path(tmp)/"public-content").glob("*.blob"))),1)
            b=collect(tmp,lambda url:Response(url,b"updated fixture"),0)
            self.assertTrue(all(r["changed"] for r in b["records"]))
            def unavailable(_):
                raise OSError()
            c=collect(tmp,unavailable,0)
            self.assertTrue(all(r["status"]=="Unavailable" and r["sha256"] is None for r in c["records"]))
            d=collect(tmp,lambda url:Response(url,b"updated fixture"),0)
            self.assertTrue(all(r["changed"] for r in d["records"]))
    def test_rejects_redirect_invalid_pdf_and_size(self):
        with self.assertRaises(ValueError):
            download("https://example.org",lambda _:Response("https://other.example",b"x"))
        with self.assertRaises(ValueError):
            download("https://example.org",lambda u:Response(u,b"x","application/pdf"))
        with self.assertRaises(ValueError):
            download("https://example.org",lambda u:Response(u,b"x"*(MAX_BYTES+1)))

    def test_outage_does_not_reset_baseline_and_retry_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            collect(tmp,lambda url:Response(url,b"original"),0)
            def fail(_):
                raise OSError()
            collect(tmp,fail,0)
            result=collect(tmp,lambda url:Response(url,b"new after outage"),0)
            self.assertTrue(all(r["changed"] for r in result["records"]))
        self.assertEqual(next_delay(86400,0),86400)
        self.assertEqual(next_delay(86400,1),900)
        self.assertLessEqual(next_delay(21600,99),21600)

    def test_signing_uses_owner_only_key_and_publishes_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);key=p/"fixture.pem";key.write_text("synthetic key placeholder")
            key.chmod(0o644)
            with self.assertRaises(ValueError):
                publish_signed(p,key)
            key.chmod(0o600)
            def fixture(args,**kwargs):
                self.assertEqual(args[0],"node")
                self.assertTrue(kwargs["check"])
                Path(args[-1]).write_text('{"synthetic":"signature fixture"}')
            publish_signed(p,key,fixture)
            self.assertEqual((p/"signed-public-evidence-index.json").read_text(),'{"synthetic":"signature fixture"}')
