"""Exercise optional local model route with the synthetic CI fixture only."""
import json
import time
import urllib.request
import urllib.error

BASE="http://127.0.0.1:5182"
HEADERS={"Origin":BASE,"Sec-Fetch-Site":"same-origin","X-Atlas-Local-Request":"1","Content-Type":"application/json"}

def request(path,body=None,headers=None,expected=200):
    data=None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE+path,data=data,headers=headers or {}),timeout=50) as r:
            status,h,b=r.status,r.headers,r.read()
    except urllib.error.HTTPError as e:
        status,h,b=e.code,e.headers,e.read()
    assert status==expected,(path,status,expected)
    return h,b

for i in range(30):
    try:
        h,b=request("/private-finance.html")
        break
    except (OSError,AssertionError):
        if i==29:
            raise
        time.sleep(2)
assert "connect-src 'self'" in h["Content-Security-Policy"]
assert b'atlas-private-local-ai' in b
request("/api/v1/auth/me",expected=404)
request("/api/local-assistant/session",{},headers={**HEADERS,"Origin":"https://untrusted.example"},expected=403)
request("/api/local-assistant/route",{"question":"Show me my grocery expenses"},HEADERS,expected=401)
_,b=request("/api/local-assistant/session",{},HEADERS)
token=json.loads(b)["token"]
_,b=request("/api/local-assistant/route",{"question":"Show me my grocery expenses"},{**HEADERS,"X-Atlas-Local-Session":token})
assert json.loads(b)["route"]["category"]=="Groceries"
request("/api/local-assistant/route",{"question":"Show me my grocery expenses","ledger":[]},{**HEADERS,"X-Atlas-Local-Session":token},expected=400)
print("Optional local-model synthetic route integration passed")
