"""Opt-in payment notice bridge. Deploy separately from ATLAS and the legacy
no-network sandbox. No raw message, sender, provider ID or token is persisted
or transmitted to ATLAS. The selected source must retain approved notices.
Only exact approved templates enter the ledger as pending observations.
Requires independently authorized read-only provider credentials.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from email.utils import parseaddr

try:
    from .private_sanitized_source import validate_packet, Rejected, unique_keys
    from .private_encrypted_inbox import encrypt_snapshot
except ImportError:
    from private_sanitized_source import validate_packet, Rejected, unique_keys
    from private_encrypted_inbox import encrypt_snapshot

LIMIT = 1000
MAX_RESPONSE = 4_000_000
SECURITY = re.compile(r"\b(?:otp|one[\s-]*time|passcode|password|pin|cvv|verification|verify|authentication|login|sign[\s-]*in|security code|aadhaar|aadhar|pan)\b", re.I)
AMOUNT = r"(?P<amount>(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?)"
DATE = r"(?P<date>20[0-9]{2}-[0-9]{2}-[0-9]{2})"

# Production mail access remains deliberately disabled until independent
# release acceptance. The optional provider preview requires explicit test consent.
LOCAL_ORIGINS = frozenset({"http://127.0.0.1:5173", "http://localhost:5173",
                           "http://127.0.0.1:8088", "http://localhost:8088"})
def mail_preview_enabled():
    return (os.environ.get("ATLAS_FINANCE_SOURCE_PREVIEW") == "synthetic"
            and os.environ.get("ATLAS_FINANCE_SOURCE_OAUTH_PREVIEW") == "approved-test-account")

def checked_destination(url, method, publisher):
    # Validate before creating a request or attaching any credential. Never
    # trust a URL supplied by config, pagination or a malformed provider ID.
    if not isinstance(url, str) or len(url)>8192 or any(ord(c)<33 or ord(c)>126 for c in url) or "\\" in url:
        raise Rejected("Unexpected source destination")
    try:
        p=urllib.parse.urlsplit(url)
        if p.username is not None or p.password is not None or p.fragment:
            raise ValueError()
        origin=p.scheme+"://"+p.netloc
        if publisher:
            if origin not in LOCAL_ORIGINS or p.query or (method,p.path) not in {
                ("GET","/api/v1/finance/inbox/publisher/recipient"),
                ("PUT","/api/v1/finance/inbox/publisher/snapshot")}:
                raise ValueError()
        elif method!="GET" or not mail_preview_enabled():
            raise ValueError()
        elif origin=="https://gmail.googleapis.com":
            if not re.fullmatch(r"/gmail/v1/users/me/messages(?:/[A-Za-z0-9_-]{1,200})?",p.path):
                raise ValueError()
        elif origin=="https://graph.microsoft.com":
            match=re.fullmatch(r"/v1\.0/me/(?:mailFolders/([^/]+)/messages|messages/([^/]+))",p.path)
            if not match:
                raise ValueError()
            identity=urllib.parse.unquote(match[1] or match[2],errors="strict")
            if not re.fullmatch(r"[A-Za-z0-9_+=/-]{1,1024}",identity):
                raise ValueError()
        else:
            raise ValueError()
    except (ValueError,UnicodeError):
        raise Rejected("Unexpected or disabled source destination") from None

# Only these bounded, non-identifying counters may enter diagnostics. Counts
# describe the latest received-time window, not unique lifetime transactions.
SCAN_REASONS=("accepted","outside_window","sender_not_approved","security_notice",
              "unsupported_format","invalid_metadata","template_mismatch","ambiguous_template","invalid_value")
def new_scan_counts():
    return dict.fromkeys(SCAN_REASONS,0)

def count_reason(counts,reason):
    if counts is not None:
        counts[reason]+=1

def checked_scan_counts(counts):
    if type(counts) is not dict or set(counts)!=set(SCAN_REASONS) or any(type(n) is not int or not 0<=n<=3000 for n in counts.values()) or sum(counts.values())>3000:
        raise Rejected("Invalid scan diagnostics")
    return dict(counts)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def request(url, token, *, method="GET", body=None, publisher=False, headers=None):
    if not isinstance(token, str) or not token or len(token) > 8192 or any(c.isspace() for c in token):
        raise Rejected("Missing or invalid source authorization")
    checked_destination(url,method,publisher)
    if headers is not None and (set(headers)!={"Prefer"} or publisher):
        raise Rejected("Unexpected source headers")
    if (method=="PUT") != (body is not None):
        raise Rejected("Unexpected request body")
    h = {"Accept": "application/json", **(headers or {})}
    h["X-Atlas-Inbox-Publisher" if publisher else "Authorization"] = token if publisher else "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body, separators=(",", ":")).encode()
        h["Content-Type"] = "application/json"
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(urllib.request.Request(url, data=data, headers=h, method=method), timeout=20) as response:
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise Rejected("Response too large")
            value = json.loads(raw, object_pairs_hook=unique_keys)
            if type(value) is not dict:
                raise Rejected("Invalid response")
            return value
    except (OSError, ValueError, urllib.error.URLError):
        raise Rejected("Authorized source or publisher unavailable") from None

def exact(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise Rejected("Unexpected configuration or message fields")
    return value

# Closed exact public merchant tokens; never serialize a merchant or payee name.
MERCHANTS = {"Food":["SWIGGY","ZOMATO"],"Shopping":["FLIPKART","AMAZON INDIA","MYNTRA"],"Groceries":["BIGBASKET","BLINKIT","ZEPTO"],"Travel":["IRCTC","MAKEMYTRIP","INDIGO"],"Transport":["UBER","OLA"]}
MERCHANT_CATEGORY = {name: category for category, names in MERCHANTS.items() for name in names}
MERCHANT_PATTERN = "(?P<merchant>" + "|".join(re.escape(name) for name in sorted(MERCHANT_CATEGORY, key=lambda n: (-len(n), n))) + ")"

def rule_pattern(template):
    if not isinstance(template, str) or not 15 <= len(template) <= 180 or template.count("{amount}") != 1 or template.count("{date}") != 1:
        raise Rejected("Use exactly one amount and date placeholder")
    if template.count("{merchant}") > 1:
        raise Rejected("At most one allowlisted merchant")
    if template.count("{masked_id}")>1:
        raise Rejected("At most one discarded masked identifier")
    parts = re.split(r"(\{amount\}|\{date\}|\{masked_id\}|\{merchant\})", template)
    if any(not re.fullmatch(r"[A-Za-z ₹.,:;()/\-]*", p) for p in parts if p not in {"{amount}", "{date}", "{masked_id}", "{merchant}"}):
        raise Rejected("Template literals cannot contain identifiers or arbitrary patterns")
    if SECURITY.search(template):
        raise Rejected("Security message template prohibited")
    # This non-capturing slot accepts only a visibly masked suffix, never a
    # full account/card number, and cannot be used as an account identity.
    return re.compile("".join(AMOUNT if p == "{amount}" else DATE if p == "{date}" else r"(?:[Xx*]{2,12}[0-9]{2,4})" if p == "{masked_id}" else MERCHANT_PATTERN if p == "{merchant}" else re.escape(p) for p in parts))

def checked_rules(raw):
    if type(raw) is not list or not 1 <= len(raw) <= 50:
        raise Rejected("Approve specific sender and payment templates")
    out = []
    for value in raw:
        r = exact(value, {"sender", "template", "direction", "method"})
        if not isinstance(r["sender"], str) or not re.fullmatch(r"[A-Za-z0-9@._+\-]{2,160}", r["sender"]):
            raise Rejected("Invalid approved sender")
        if r["direction"] not in ("debit", "credit") or r["method"] not in ("UPI", "Bank", "Debit card", "Credit card", "Credit card UPI", "NEFT", "IMPS", "RTGS", "Bank auto debit"):
            raise Rejected("Unsupported payment rule")
        out.append((r["sender"].lower(), rule_pattern(r["template"]), r["direction"], r["method"]))
    return out

def stable_id(key, provider, identity):
    if not isinstance(identity, str) or not 1 <= len(identity) <= 1024:
        raise Rejected("Invalid provider event")
    raw = hmac.digest(key, (provider + "\0" + identity).encode(), "sha256")[:16]
    return str(uuid.UUID(bytes=raw, version=4))

def extract(provider, message, rules, key, today, counts=None):
    m = exact(message, {"id", "sender", "subject", "body"})
    if any(not isinstance(m[k], str) for k in m) or len(m["body"]) > 4096 or len(m["subject"]) > 512:
        count_reason(counts,"invalid_metadata")
        return None
    # Reject rather than redact security messages, links, multiline ambiguity,
    # account/card numbers, PAN-like strings and unrecognized free text.
    body = m["body"].strip()
    if SECURITY.search(body + " " + m["subject"]) or re.search(r"[A-Z]{5}[0-9]{4}[A-Z]",body,re.I):
        count_reason(counts,"security_notice")
        return None
    if re.search(r"https?://|www\.|[\r\n]",body,re.I):
        count_reason(counts,"unsupported_format")
        return None
    if not any(sender == m["sender"].lower() for sender,_,_,_ in rules):
        count_reason(counts,"sender_not_approved")
        return None
    matches = [(pattern.fullmatch(body), direction, method) for sender, pattern, direction, method in rules if sender == m["sender"].lower()]
    matches = [(match, direction, method) for match, direction, method in matches if match]
    if len(matches) != 1:
        count_reason(counts,"ambiguous_template" if matches else "template_mismatch")
        return None
    match, direction, method = matches[0]
    try:
        date = dt.date.fromisoformat(match["date"])
        whole, _, fraction = match["amount"].partition(".")
        paise = int(whole) * 100 + int((fraction + "00")[:2])
    except ValueError:
        count_reason(counts,"invalid_value")
        return None
    if not 0 < paise <= 100_000_000_000 or date > today:
        count_reason(counts,"invalid_value")
        return None
    count_reason(counts,"accepted")
    return {"id": stable_id(key, provider, m["id"]), "date": date.isoformat(), "paise": paise,
            "kind": "Unclassified debit" if direction == "debit" else "Unclassified credit",
            "method": method, "category": MERCHANT_CATEGORY.get(match.groupdict().get("merchant"), "Review") if direction == "debit" else "Review", "source": "Sanitized payment notice",
            "status": "Pending", "confidence": "Reported"}

class SourceWindowLimit(Rejected):
    """A received-time window must be split, never silently truncated."""

def checked_window(window):
    if window is not None and (type(window) is not tuple or len(window)!=2 or any(type(x) is not int for x in window) or not 946684800<=window[0]<window[1]<=4102444800 or window[1]-window[0]>7*86400):
        raise Rejected("Invalid bounded received-time window")
    return window

def gmail_in_window(item, window):
    if window is None:
        return True
    stamp=item.get("internalDate")
    if not isinstance(stamp,str) or not re.fullmatch(r"[0-9]{10,13}",stamp):
        raise Rejected("Missing mail received-time evidence")
    return window[0]*1000<=int(stamp)<window[1]*1000

def outlook_in_window(item, window):
    if window is None:
        return True
    stamp=item.get("receivedDateTime")
    try:
        parsed=dt.datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if parsed.tzinfo is None:
            raise ValueError()
        return window[0]<=parsed.timestamp()<window[1]
    except (ValueError,TypeError,AttributeError,OverflowError):
        raise Rejected("Missing mail received-time evidence") from None

def gmail_messages(label, token, fetch=request, approved_senders=None, received_range=None, counts=None):
    if not isinstance(label, str) or not re.fullmatch(r"Label_[A-Za-z0-9_-]{1,100}", label):
        raise Rejected("Select a dedicated Gmail user label, not a whole mailbox")
    base = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    window=checked_window(received_range)
    query = {"labelIds": label, "maxResults": 100, "fields": "messages(id),nextPageToken"}
    if window:
        query["q"]="after:"+str(window[0]-1)+" before:"+str(window[1])
    seen = set()
    while True:
        page = fetch(base + "?" + urllib.parse.urlencode(query), token)
        rows = page.get("messages", [])
        if type(rows) is not list:
            raise Rejected("Invalid mail page")
        for row in rows:
            identity = row.get("id") if type(row) is dict else None
            if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", identity) or identity in seen:
                raise Rejected("Invalid mail identity or repeated page")
            if len(seen)>=LIMIT:
                raise SourceWindowLimit("Source window exceeds supported batch")
            seen.add(identity)
            # Inspect sender/subject before retrieving any body. The label is
            # checked again on the body request to fail closed on scope changes.
            meta = fetch(base + "/" + identity + "?format=metadata&metadataHeaders=From&metadataHeaders=Subject&fields=id,labelIds,payload(headers)"+(",internalDate" if window else ""), token)
            if meta.get("id") != identity or label not in meta.get("labelIds", []):
                raise Rejected("Source label changed during scan")
            if not gmail_in_window(meta,window):
                count_reason(counts,"outside_window")
                continue
            def metadata(item):
                headers = item.get("payload", {}).get("headers", [])
                senders = [h.get("value") for h in headers if str(h.get("name")).lower() == "from"]
                subjects = [h.get("value") for h in headers if str(h.get("name")).lower() == "subject"]
                if len(senders) != 1 or not isinstance(senders[0], str) or len(subjects) > 1 or subjects and not isinstance(subjects[0], str):
                    return None
                return parseaddr(senders[0])[1].lower(), subjects[0] if subjects else ""
            selected = metadata(meta)
            if not selected:
                count_reason(counts,"invalid_metadata")
                continue
            if approved_senders is not None and selected[0] not in approved_senders:
                count_reason(counts,"sender_not_approved")
                continue
            if SECURITY.search(selected[1]):
                count_reason(counts,"security_notice")
                continue
            item = fetch(base + "/" + identity + "?format=full&fields=id,labelIds,payload(mimeType,headers,body(data),parts,filename)"+(",internalDate" if window else ""), token)
            if item.get("id") != identity or label not in item.get("labelIds", []) or metadata(item) != selected or window and (item.get("internalDate")!=meta.get("internalDate") or not gmail_in_window(item,window)):
                raise Rejected("Source selection changed during scan")
            p = item.get("payload", {})
            if p.get("mimeType") != "text/plain" or p.get("parts") or p.get("filename"):
                count_reason(counts,"unsupported_format")
                continue
            data = p.get("body", {}).get("data")
            if not isinstance(data, str) or len(data) > 6000:
                count_reason(counts,"unsupported_format")
                continue
            try:
                body = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True).decode("utf-8")
            except (ValueError, UnicodeError):
                count_reason(counts,"unsupported_format")
                continue
            yield {"id": identity, "sender": selected[0], "subject": selected[1], "body": body}
        next_page = page.get("nextPageToken")
        if not next_page:
            return
        if not isinstance(next_page, str) or len(next_page) > 2048 or query.get("pageToken") == next_page or not rows:
            raise Rejected("Invalid mail pagination")
        query["pageToken"] = next_page

def outlook_messages(folder, token, fetch=request, approved_senders=None, received_range=None, counts=None):
    if not isinstance(folder, str) or not re.fullmatch(r"[A-Za-z0-9_+=/-]{20,512}", folder):
        raise Rejected("Select a dedicated Outlook folder ID")
    base = "https://graph.microsoft.com/v1.0/me/mailFolders/" + urllib.parse.quote(folder, safe="") + "/messages"
    window=checked_window(received_range)
    params={"$select":"id,from,subject,hasAttachments,parentFolderId"+(",receivedDateTime" if window else ""),"$top":50}
    if window:
        iso=lambda n:dt.datetime.fromtimestamp(n,dt.timezone.utc).isoformat().replace("+00:00","Z")
        params["$filter"]="receivedDateTime ge "+iso(window[0])+" and receivedDateTime lt "+iso(window[1])
    query=urllib.parse.urlencode(params)
    url = base + "?" + query
    seen, pages = set(), set()
    while url:
        if url in pages or len(pages) >= 100:
            raise Rejected("Invalid mail pagination")
        pages.add(url)
        page = fetch(url, token, headers={"Prefer": 'outlook.body-content-type="text", IdType="ImmutableId"'})
        rows = page.get("value")
        if type(rows) is not list:
            raise Rejected("Invalid mail page")
        for row in rows:
            identity = row.get("id") if type(row) is dict else None
            if not isinstance(identity, str) or identity in seen:
                raise Rejected("Invalid mail identity or repeated page")
            if len(seen)>=LIMIT:
                raise SourceWindowLimit("Source window exceeds supported batch")
            seen.add(identity)
            if row.get("parentFolderId") != folder:
                raise Rejected("Source folder changed during scan")
            if not outlook_in_window(row,window):
                count_reason(counts,"outside_window")
                continue
            sender = row.get("from", {}).get("emailAddress", {}).get("address")
            subject = row.get("subject", "")
            if not isinstance(sender, str) or not isinstance(subject, str):
                count_reason(counts,"invalid_metadata")
                continue
            if approved_senders is not None and sender.lower() not in approved_senders:
                count_reason(counts,"sender_not_approved")
                continue
            if SECURITY.search(subject):
                count_reason(counts,"security_notice")
                continue
            if row.get("hasAttachments") is not False:
                count_reason(counts,"unsupported_format")
                continue
            details = fetch("https://graph.microsoft.com/v1.0/me/messages/" + urllib.parse.quote(identity,safe="") + "?" + urllib.parse.urlencode({"$select":"id,from,subject,body,hasAttachments,parentFolderId"+(",receivedDateTime" if window else "")}), token, headers={"Prefer": 'outlook.body-content-type="text", IdType="ImmutableId"'})
            if details.get("id") != identity or details.get("parentFolderId") != folder or details.get("from", {}).get("emailAddress", {}).get("address") != sender or details.get("subject", "") != subject or window and (details.get("receivedDateTime")!=row.get("receivedDateTime") or not outlook_in_window(details,window)):
                raise Rejected("Source selection changed during scan")
            if details.get("hasAttachments") is not False or str(details.get("body", {}).get("contentType")).lower() != "text":
                count_reason(counts,"unsupported_format")
                continue
            yield {"id": identity, "sender": sender, "subject": subject, "body": details.get("body", {}).get("content")}
        url = page.get("@odata.nextLink")
        if url:
            if not isinstance(url, str) or len(url) > 8192:
                raise Rejected("Invalid mail pagination")
            parsed, original = urllib.parse.urlsplit(url), urllib.parse.urlsplit(base)
            if (parsed.scheme, parsed.netloc, parsed.path) != (original.scheme, original.netloc, original.path) or parsed.fragment:
                raise Rejected("Unexpected pagination destination")
            # Provider pagination is opaque only for the cursor. Never let a
            # nextLink expand the original field projection or time window.
            try:
                next_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True,
                                                    strict_parsing=True, max_num_fields=8)
                cursors = set(next_params) - set(params)
                if (any(next_params.get(k) != [v if isinstance(v, str) else str(v)] for k,v in params.items())
                        or cursors not in ({"$skiptoken"}, {"$skip"})
                        or any(len(next_params[k]) != 1 or not 0 < len(next_params[k][0]) <= 2048 for k in cursors)):
                    raise ValueError()
            except (ValueError, UnicodeError):
                raise Rejected("Unexpected pagination selection") from None

def collect(config, key, tokens, sms=(), fetch=request, today=None, received_range=None, counts=None):
    from zoneinfo import ZoneInfo
    today = today or dt.datetime.now(ZoneInfo("Asia/Kolkata")).date()
    if not isinstance(key, bytes) or len(key) != 32 or type(config) is not dict or not config or set(config) - {"gmail", "outlook", "sms"}:
        raise Rejected("Invalid approved source configuration")
    window=checked_window(received_range)
    if window and "sms" in config:
        raise Rejected("SMS selected exports do not support a mail received-time cursor")
    entries = {}
    for provider, settings in config.items():
        expected = {"rules"} if provider == "sms" else {"folder", "rules"}
        exact(settings, expected)
        rules = checked_rules(settings["rules"])
        if provider == "gmail":
            messages = gmail_messages(settings["folder"], tokens.get(provider), fetch, {r[0] for r in rules},window,counts)
        elif provider == "outlook":
            messages = outlook_messages(settings["folder"], tokens.get(provider), fetch, {r[0] for r in rules},window,counts)
        else:
            messages = sms
        for i, message in enumerate(messages):
            if i >= LIMIT:
                raise Rejected("Source scope exceeds supported cumulative batch")
            row = extract(provider, message, rules, key, today, counts)
            if row is not None:
                prior = entries.get(row["id"])
                if prior is not None and prior != row:
                    raise Rejected("Conflicting event identity")
                entries[row["id"]] = row
                if len(entries) > LIMIT:
                    raise Rejected("Cumulative batch limit exceeded")
    packet = {"schema_version": 2, "currency": "INR", "entries": sorted(entries.values(), key=lambda r: r["id"])}
    validate_packet(packet, today)
    return packet

def collect_diagnosed(*args,**kwargs):
    counts=new_scan_counts()
    packet=collect(*args,**kwargs,counts=counts)
    return packet,checked_scan_counts(counts)

def publish(base, token, packet, fetch=request, expected_recipient=None):
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    parsed = urllib.parse.urlsplit(base)
    if not isinstance(base,str) or base.rstrip("/") not in LOCAL_ORIGINS or parsed.path not in ("","/"):
        raise Rejected("Use an approved local ATLAS origin")
    if not isinstance(expected_recipient,str) or not re.fullmatch(r"[a-f0-9]{64}",expected_recipient):
        raise Rejected("Pin the enrolled recipient before publication")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise Rejected("Publisher credential required")
    endpoint = base.rstrip("/") + "/api/v1/finance/inbox/publisher"
    recipient = exact(fetch(endpoint + "/recipient", token, publisher=True), {"revision", "publicSpki", "recipient"})
    if type(recipient["revision"]) is not int or recipient["revision"] < 1:
        raise Rejected("Invalid recipient revision")
    der = base64.b64decode(recipient["publicSpki"], validate=True)
    key = load_der_public_key(der)
    digest = hashlib.sha256(der).hexdigest()
    if not isinstance(key, RSAPublicKey) or key.key_size != 3072 or key.public_numbers().e != 65537 or digest != recipient["recipient"] or expected_recipient is not None and digest != expected_recipient:
        raise Rejected("Invalid public recipient")
    validate_packet(packet)
    # An empty scan must not discard an earlier pending snapshot.
    if not packet["entries"]:
        raise Rejected("No approved payment observations; prior inbox retained")
    envelope = encrypt_snapshot(json.dumps(packet, separators=(",", ":")).encode(), key, digest).decode()
    result = exact(fetch(endpoint + "/snapshot", token, method="PUT", publisher=True, body={"revision": recipient["revision"], "envelope": envelope}), {"revision"})
    if result["revision"] != recipient["revision"] + 1:
        raise Rejected("Invalid publication receipt")
    return result["revision"]

def main():
    # A dedicated worker may run this periodically. Tokens are injected from its
    # secret store, not from a browser, command-line argument, or source code.
    # SMS is an explicit cumulative export of selected notices from an authorized
    # platform bridge, passed on stdin only when configured. No phone access here.
    try:
        from pathlib import Path
        if os.environ.get("ATLAS_FINANCE_SOURCE_PREVIEW") != "synthetic":
            raise Rejected("Synthetic source preview authorization required")
        config = json.loads(Path(os.environ["ATLAS_FINANCE_SOURCE_CONFIG"]).read_text(encoding="utf-8"))
        key = base64.b64decode(os.environ["ATLAS_FINANCE_EVENT_KEY"], validate=True)
        sms = json.loads(sys.stdin.read(MAX_RESPONSE + 1)) if "sms" in config else []
        if type(sms) is not list or len(sms) > LIMIT:
            raise Rejected("Invalid selected SMS batch")
        tokens={}
        if set(config)&{"gmail","outlook"} and not mail_preview_enabled():
            raise Rejected("Mail access disabled; explicit approved test-account mode required")
        if mail_preview_enabled():
            try:
                from .finance_source_enrollment import source_token
            except ImportError:
                from finance_source_enrollment import source_token
            for provider in ("gmail","outlook"):
                if provider in config:
                    tokens[provider]=source_token(provider,config[provider])
        packet = collect(config, key, tokens, sms)
        try:
            from .finance_observation_spool import ObservationSpool
        except ImportError:
            from finance_observation_spool import ObservationSpool
        recipient = os.environ["ATLAS_FINANCE_RECIPIENT_HASH"]
        spool = ObservationSpool(os.environ["ATLAS_FINANCE_SPOOL_DIR"], base64.b64decode(os.environ["ATLAS_FINANCE_SPOOL_KEY"], validate=True), recipient)
        if __package__:
            from .finance_source_local_publish import publish_local
        else:
            from finance_source_local_publish import publish_local
        spool.retain_and_publish(packet, lambda retained: publish_local(os.environ["ATLAS_FINANCE_ORIGIN"], os.environ["ATLAS_FINANCE_PUBLISHER_TOKEN"], retained, expected_recipient=recipient))
        print("Encrypted test payment snapshot delivered")
        return 0
    except Exception:
        # Never include a provider response, raw content, source identity or token.
        print("Payment collection rejected; existing inbox retained", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
