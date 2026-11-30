"""Fixed public reference retrieval. No private financial records or queries."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import ssl
import tempfile
import time
import urllib.parse
import urllib.request

CATALOG = Path(__file__).resolve().parents[1] / "frontend/trading-dashboard/src/privateFinance/officialSources.json"
HOSTS = {"www.incometax.gov.in", "wm.incometaxindia.gov.in", "www.incometaxindia.gov.in",
         "wmstatic-prd.incometaxindia.gov.in", "www.dicgc.org.in", "www.indiapost.gov.in",
         "www.rbi.org.in", "npstrust.org.in", "unifiedportal-emp.epfindia.gov.in",
         "investor.sebi.gov.in", "www.mohua.gov.in", "www.indiacode.nic.in"}
MIME = {"text/html", "application/pdf", "text/plain", "application/json"}
MAX_BYTES = 12 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Redirect requires reviewed catalog update")


def load_catalog():
    rows = json.loads(CATALOG.read_text(encoding="utf-8"))
    for entry in rows.values():
        u = urllib.parse.urlsplit(entry["url"])
        if set(entry) != {"publisher", "title", "url"} or u.scheme != "https" or u.hostname not in HOSTS or u.username or u.password or u.port or u.fragment:
            raise ValueError("Unapproved public source")
    return rows


def open_public(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    return opener.open(urllib.request.Request(url, headers={"User-Agent":"ATLAS-public-reference-review/1.0",
                            "Accept":"text/html, application/pdf, application/json, text/plain",
                            "Accept-Encoding":"identity"}), timeout=20)


def download(url, opener=open_public):
    with opener(url) as response:
        mime = response.headers.get_content_type()
        if response.status != 200 or response.geturl() != url or mime not in MIME or response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("Unexpected public response")
        declared = response.headers.get("Content-Length")
        if declared and (not declared.isdigit() or int(declared) > MAX_BYTES):
            raise ValueError("Document too large")
        data = response.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES or mime == "application/pdf" and not data.startswith(b"%PDF-"):
            raise ValueError("Invalid public document")
        return data, mime


def atomic_write(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".public-reference-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def collect(output, opener=open_public, delay=1.0, now=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    blobs = output / "public-content"
    if output.is_symlink() or blobs.is_symlink():
        raise ValueError("Public catalog path cannot be a symlink")
    blobs.mkdir(exist_ok=True)
    catalog = load_catalog()
    manifest = output / "public-evidence-index.json"
    previous = {}
    if manifest.exists():
        if manifest.is_symlink() or manifest.stat().st_size > 100000:
            raise ValueError("Invalid prior index")
        prior = json.loads(manifest.read_text(encoding="utf-8"))
        previous = {r["sourceId"]:r["sha256"] for r in prior["records"] if r.get("status") == "Downloaded"}
    records = []
    for source_id, meta in catalog.items():
        try:
            data, mime = download(meta["url"], opener)
            digest = hashlib.sha256(data).hexdigest()
            path = blobs / (digest + ".blob")
            if path.exists():
                if path.is_symlink() or path.stat().st_size != len(data) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError("Cache integrity failure")
            else:
                atomic_write(path, data)
            record = {"sourceId":source_id, "status":"Downloaded", "sha256":digest, "bytes":len(data),
                      "mime":mime, "changed":previous.get(source_id) not in {None,digest}}
        except (OSError, ValueError):
            record = {"sourceId":source_id, "status":"Unavailable", "sha256":None, "bytes":None,
                      "mime":None, "changed":False}
        records.append(record)
        if delay:
            time.sleep(delay)
    result = {"version":1, "kind":"Unreviewed public evidence",
              "retrievedOn":(now or dt.datetime.now(dt.timezone.utc)).date().isoformat(),"records":records}
    atomic_write(manifest,json.dumps(result,sort_keys=True,separators=(",",":")).encode())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--confirm-public-access-rights", action="store_true")
    args = parser.parse_args()
    if not args.confirm_public_access_rights:
        parser.error("Confirm public source access and usage rights")
    try:
        result = collect(args.output_dir)
    except (OSError, ValueError, KeyError, TypeError):
        print("Public evidence collection failed")
        return 1
    n = sum(r["status"] == "Downloaded" for r in result["records"])
    print(f"Public evidence downloaded: {n}/{len(result['records'])}. Independent review required.")
    return 0 if n == len(result["records"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
