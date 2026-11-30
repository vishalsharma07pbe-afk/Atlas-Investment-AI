"""Fixed public reference retrieval. No private financial records or queries."""
import argparse
import datetime as dt
import hashlib
import fcntl
import json
import os
from pathlib import Path
import ssl
import stat
import subprocess
import re
import tempfile
import time
import urllib.parse
import urllib.request

CATALOG = Path(__file__).resolve().parents[1] / "frontend/trading-dashboard/src/privateFinance/officialSources.json"
HOSTS = {"www.pib.gov.in", "www.incometax.gov.in", "wm.incometaxindia.gov.in", "www.incometaxindia.gov.in",
         "wmstatic-prd.incometaxindia.gov.in", "www.dicgc.org.in", "www.indiapost.gov.in",
         "www.rbi.org.in", "www.nsiindia.gov.in", "npstrust.org.in", "unifiedportal-emp.epfindia.gov.in",
         "investor.sebi.gov.in", "www.mohua.gov.in", "www.indiacode.nic.in", "ngdrs.gov.in", "bimabharosa.irdai.gov.in", "cybercrime.gov.in"}
MIME = {"text/html", "application/pdf", "text/plain", "application/json"}
MAX_BYTES = 12 * 1024 * 1024
MAX_CACHE_BYTES = 512 * 1024 * 1024
SIGNER = Path(__file__).resolve().with_name("sign_public_evidence_index.mjs")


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


def _collect_locked(output, opener=open_public, delay=1.0, now=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    blobs = output / "public-content"
    if output.is_symlink() or blobs.is_symlink():
        raise ValueError("Public catalog path cannot be a symlink")
    blobs.mkdir(exist_ok=True)
    catalog = load_catalog()
    manifest = output / "public-evidence-index.json"
    state_path = output / "public-review-state.json"
    previous = {}
    if manifest.exists():
        if manifest.is_symlink() or manifest.stat().st_size > 100000:
            raise ValueError("Invalid prior index")
        prior = json.loads(manifest.read_text(encoding="utf-8"))
        previous = {r["sourceId"]:{"last":r["sha256"],"changed":r.get("changed",False)} for r in prior["records"] if r.get("status") == "Downloaded"}
    if os.path.lexists(state_path):
        if state_path.is_symlink() or state_path.stat().st_size > 100000:
            raise ValueError("Invalid review state")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if type(state) is not dict or set(state) != {"version","sources"} or state["version"] != 1 or type(state["sources"]) is not dict:
            raise ValueError("Invalid review state")
        previous = state["sources"]
        for source, item in previous.items():
            if source not in catalog or type(item) is not dict or set(item) != {"last","changed"} or type(item["last"]) is not str or not re.fullmatch(r"[a-f0-9]{64}",item["last"]) or type(item["changed"]) is not bool:
                raise ValueError("Invalid review state")
    cache_bytes = 0
    for item in blobs.iterdir():
        if item.is_symlink() or not item.is_file():
            raise ValueError("Invalid cache entry")
        cache_bytes += item.stat().st_size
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
                if cache_bytes + len(data) > MAX_CACHE_BYTES:
                    raise ValueError("Public cache limit; review and archive")
                atomic_write(path, data)
                cache_bytes += len(data)
            old = previous.get(source_id)
            # Keep review-needed status across fetches/outages. Collection never
            # marks a changed legal rule reviewed; approval is a separate process.
            changed = bool(old and (old["changed"] or old["last"] != digest))
            previous[source_id] = {"last":digest,"changed":changed}
            record = {"sourceId":source_id, "status":"Downloaded", "sha256":digest, "bytes":len(data),
                      "mime":mime, "changed":changed}
        except (OSError, ValueError):
            record = {"sourceId":source_id, "status":"Unavailable", "sha256":None, "bytes":None,
                      "mime":None, "changed":False}
        records.append(record)
        if delay:
            time.sleep(delay)
    result = {"version":1, "kind":"Unreviewed public evidence",
              "retrievedOn":(now or dt.datetime.now(dt.timezone.utc)).date().isoformat(),"records":records}
    atomic_write(state_path,json.dumps({"version":1,"sources":previous},sort_keys=True,separators=(",",":")).encode())
    atomic_write(manifest,json.dumps(result,sort_keys=True,separators=(",",":")).encode())
    return result



def publish_signed(output, key, runner=subprocess.run):
    """Only public metadata, signed by an explicitly supplied local key."""
    key = Path(key)
    info = key.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > 65536:
        raise ValueError("Use an owner-only approved signing key")
    with tempfile.TemporaryDirectory(prefix=".public-sign-", dir=output) as tmp:
        candidate = Path(tmp) / "index.json"
        runner(["node", str(SIGNER), str(output / "public-evidence-index.json"), str(key), str(candidate)],
               check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if candidate.is_symlink() or candidate.stat().st_size > 20000:
            raise ValueError("Invalid signed output")
        atomic_write(output / "signed-public-evidence-index.json",candidate.read_bytes())


def collect(output, opener=open_public, delay=1.0, now=None, signing_key=None):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if output.is_symlink():
        raise ValueError("Public catalog path cannot be a symlink")
    lock = os.open(output,os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = _collect_locked(output,opener,delay,now)
        if signing_key is not None:
            publish_signed(output,signing_key)
        return result
    finally:
        os.close(lock)


def next_delay(interval, failures):
    if not 21600 <= interval <= 604800 or not 0 <= failures <= 1000:
        raise ValueError("Unsupported public collection interval")
    return interval if not failures else min(interval, 900 * 2 ** min(failures - 1, 6))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--confirm-public-access-rights", action="store_true")
    parser.add_argument("--watch",action="store_true")
    parser.add_argument("--interval",type=int,default=86400,help="Public-only fixed interval in seconds")
    parser.add_argument("--signing-key",type=Path,help="Optional approved owner-only P-256 key")
    args = parser.parse_args()
    if not args.confirm_public_access_rights or not 21600 <= args.interval <= 604800:
        parser.error("Confirm public source access/usage rights and a 6-hour to 7-day interval")
    failures = 0
    try:
        while True:
            try:
                result = collect(args.output_dir, signing_key=args.signing_key)
                n = sum(r["status"] == "Downloaded" for r in result["records"])
                ok = n == len(result["records"])
                print(f"Public evidence downloaded: {n}/{len(result['records'])}. Independent review required.",flush=True)
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                ok = False
                print("Public evidence collection or signing failed; review local setup.",flush=True)
            failures = 0 if ok else min(1000, failures+1)
            if not args.watch:
                return 0 if ok else 1
            time.sleep(next_delay(args.interval,failures))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
