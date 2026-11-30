import datetime as dt
from email.message import Message
from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from scripts.public_finance_evidence import collect, download, load_catalog, MAX_BYTES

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
    def test_rejects_redirect_invalid_pdf_and_size(self):
        with self.assertRaises(ValueError):
            download("https://example.org",lambda _:Response("https://other.example",b"x"))
        with self.assertRaises(ValueError):
            download("https://example.org",lambda u:Response(u,b"x","application/pdf"))
        with self.assertRaises(ValueError):
            download("https://example.org",lambda u:Response(u,b"x"*(MAX_BYTES+1)))
