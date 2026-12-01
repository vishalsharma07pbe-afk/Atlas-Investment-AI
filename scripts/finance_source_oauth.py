"""Local-only OAuth primitives for an independently reviewed source collector.
No server endpoints, browser storage, mailbox credentials in the ledger, or
live enrollment in the current synthetic-only ATLAS release.
"""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

try:
    from .finance_message_publisher import NoRedirect, Rejected
except ImportError:
    from finance_message_publisher import NoRedirect, Rejected

PROVIDERS = {
    "gmail": ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token", "https://www.googleapis.com/auth/gmail.readonly"),
    "outlook": ("https://login.microsoftonline.com/common/oauth2/v2.0/authorize", "https://login.microsoftonline.com/common/oauth2/v2.0/token", "https://graph.microsoft.com/Mail.Read offline_access"),
}
def token_text(value):
    if not isinstance(value, str) or not value or len(value) > 8192 or any(c.isspace() for c in value):
        raise Rejected("Invalid OAuth response")
    return value

def _scope(provider, response):
    if not isinstance(response, str):
        raise Rejected("Provider did not confirm granted scope")
    actual = set(response.split())
    if provider == "outlook":
        actual = {x.lower().removeprefix("https://graph.microsoft.com/") for x in actual}
        # offline_access can be omitted from access-token scope.
        if "mail.read" not in actual or actual - {"mail.read", "offline_access"}:
            raise Rejected("Unexpected granted mail scope")
    elif actual != {PROVIDERS["gmail"][2]}:
        raise Rejected("Unexpected granted mail scope")
    return response

def _redirect(uri):
    try:
        p = urllib.parse.urlsplit(uri)
        if p.scheme != "http" or p.hostname != "127.0.0.1" or not p.port or p.username or p.password or p.path != "/atlas-finance-oauth" or p.query or p.fragment:
            raise ValueError()
    except ValueError:
        raise Rejected("Use the dedicated loopback callback") from None
    return uri

@dataclass
class Enrollment:
    provider: str
    client_id: str
    redirect: str
    state: str
    verifier: str
    deadline: float
    used: bool = False

    @classmethod
    def begin(cls, provider, client_id, redirect, now=None):
        if provider not in PROVIDERS:
            raise Rejected("Unsupported source provider")
        return cls(provider, token_text(client_id), _redirect(redirect), secrets.token_urlsafe(32), secrets.token_urlsafe(64), (time.monotonic() if now is None else now)+300)

    def url(self):
        if self.used:
            raise Rejected("Enrollment already used")
        endpoint, _, scope = PROVIDERS[self.provider]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(self.verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        params = {"client_id": self.client_id, "redirect_uri": self.redirect, "response_type": "code", "state": self.state, "code_challenge": challenge, "code_challenge_method": "S256", "scope": scope}
        if self.provider == "gmail":
            params.update(access_type="offline", prompt="consent", include_granted_scopes="false")
        else:
            params.update(response_mode="query", prompt="select_account")
        return endpoint+"?"+urllib.parse.urlencode(params)

    def exchange(self, callback, *, client_secret=None, transport=None, now=None, wall=None):
        if self.used or (time.monotonic() if now is None else now)>self.deadline:
            raise Rejected("Enrollment expired or already used")
        # Consume even on invalid callback. Never replay a code or verifier.
        self.used = True
        target = urllib.parse.urlsplit(callback)
        expected = urllib.parse.urlsplit(self.redirect)
        if (target.scheme, target.netloc, target.path)!=(expected.scheme, expected.netloc, expected.path) or target.fragment or len(target.query)>16384:
            raise Rejected("Unexpected callback")
        query = urllib.parse.parse_qs(target.query, strict_parsing=True, max_num_fields=12)
        if any(len(v)!=1 for v in query.values()) or "error" in query or not hmac.compare_digest(query.get("state",[""])[0], self.state):
            raise Rejected("Enrollment not authorized")
        code = token_text(query.get("code",[""])[0])
        form = {"grant_type":"authorization_code","client_id":self.client_id,"redirect_uri":self.redirect,"code":code,"code_verifier":self.verifier}
        if self.provider=="outlook":
            form["scope"]=PROVIDERS[self.provider][2]
        elif client_secret is not None:
            form["client_secret"]=token_text(client_secret)
        if self.provider=="outlook" and client_secret is not None:
            raise Rejected("Public desktop client must not use an application secret")
        return checked_grant(self.provider,(transport or post_form)(PROVIDERS[self.provider][1],form),wall=wall)

def post_form(url, form):
    allowed = {v[1] for v in PROVIDERS.values()} | {"https://oauth2.googleapis.com/revoke"}
    if url not in allowed:
        raise Rejected("Unexpected OAuth endpoint")
    try:
        request=urllib.request.Request(url,data=urllib.parse.urlencode(form).encode("ascii"),headers={"Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"},method="POST")
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(request,timeout=20) as r:
            raw=r.read(65537)
            if len(raw)>65536:
                raise Rejected("OAuth response too large")
            if url.endswith("/revoke"):
                return {}
            value=json.loads(raw)
            if type(value) is not dict:
                raise Rejected("Invalid OAuth response")
            return value
    except (OSError,ValueError,UnicodeError):
        raise Rejected("OAuth request rejected; no grant changed") from None

def checked_grant(provider, raw, previous=None, wall=None):
    if provider not in PROVIDERS or type(raw) is not dict or str(raw.get("token_type","")).lower()!="bearer":
        raise Rejected("Invalid OAuth grant")
    scope=_scope(provider,raw.get("scope", previous.get("scope") if previous else None))
    access=token_text(raw.get("access_token"))
    refresh=token_text(raw.get("refresh_token", previous.get("refresh_token") if previous else None))
    expires=raw.get("expires_in")
    if type(expires) is not int or not 60<=expires<=86400:
        raise Rejected("Invalid access-token lifetime")
    return {"provider":provider,"scope":scope,"access_token":access,"refresh_token":refresh,"expires_at":int(time.time() if wall is None else wall)+expires}

def refresh_grant(grant, client_id, *, client_secret=None, transport=None, wall=None):
    provider=grant.get("provider")
    if provider not in PROVIDERS:
        raise Rejected("Invalid stored grant")
    _scope(provider,grant.get("scope"))
    form={"grant_type":"refresh_token","client_id":token_text(client_id),"refresh_token":token_text(grant.get("refresh_token"))}
    if provider=="outlook":
        if client_secret is not None:
            raise Rejected("Public desktop client must not use an application secret")
        form["scope"]=PROVIDERS[provider][2]
    elif client_secret is not None:
        form["client_secret"]=token_text(client_secret)
    return checked_grant(provider,(transport or post_form)(PROVIDERS[provider][1],form),previous=grant,wall=wall)

def revoke_google(grant, transport=None):
    if grant.get("provider")!="gmail":
        raise Rejected("Outlook requires owner-side provider consent removal; delete local grant separately")
    (transport or post_form)("https://oauth2.googleapis.com/revoke",{"token":token_text(grant.get("refresh_token"))})
