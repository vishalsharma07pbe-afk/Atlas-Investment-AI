#!/usr/bin/env python3
"""Verify isolated static preview, not the security of the host browser."""
import urllib.request
import urllib.error
import time
import re
BASE = "http://127.0.0.1:5181"
def req(path, method="GET", expected=200):
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE+path, method=method), timeout=3) as r:
            status, headers, body = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        status, headers, body = e.code, e.headers, e.read()
    assert status == expected, (path, status, expected)
    return headers, body
for attempt in range(40):
    try:
        hdr, body = req("/private-finance.html")
        break
    except (OSError, AssertionError):
        if attempt == 39:
            raise
        time.sleep(2)
assert "connect-src 'none'" in hdr["Content-Security-Policy"]
assert "form-action 'none'" in hdr["Content-Security-Policy"]
assert "frame-ancestors http://localhost:5173 http://127.0.0.1:5173 http://localhost:8088 http://127.0.0.1:8088" in hdr["Content-Security-Policy"]
assert hdr.get("X-Frame-Options") is None
assert hdr["Referrer-Policy"] == "no-referrer"
assert hdr["Cache-Control"] == "no-store"
assert hdr["Cross-Origin-Opener-Policy"] == "same-origin"
html = body.decode()
assert 'name="atlas-private-compartment"' in html
assert "form-action 'none'" in html
for asset in re.findall(r'(?:src|href)="(/assets/[^"]+)"', html):
    req(asset)
for path in ("/", "/api/v1/auth/me", "/intelligence/health", "/index.html"):
    req(path, expected=404)
req("/private-finance.html", method="POST", expected=403)
req("/private-finance.html?unexpected=1", expected=400)
print("Private static compartment smoke passed")
