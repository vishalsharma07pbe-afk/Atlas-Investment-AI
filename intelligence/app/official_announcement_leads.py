"""Scoped official NSE announcement export leads. Never infer an ISIN from a symbol.

The public table documents the columns, not a stable programmatic export
contract. Accept only bounded recognized CSV shapes under existing publisher
grants; symbol-only rows remain unattributed. No undocumented endpoints.
"""
import csv
import io
import re
import json
from datetime import datetime,timedelta
from hashlib import sha256
from .publisher_scope import IST,valid_url
from .replay_evidence import exact_isin

STATUS="NSE_ANNOUNCEMENT_LEADS_ONLY"
MAX_BYTES=2_000_000
BASE={"SYMBOL","COMPANY NAME","SUBJECT","DETAILS","ATTACHMENT","XBRL","BROADCAST DATE/TIME"}
TOPICS={
    "AUDITOR":r"\b(?:auditor|auditors|audit firm)\b",
    "GOING_CONCERN":r"\bgoing concern\b",
    "RELATED_PARTY":r"\brelated party\b",
    "PLEDGE":r"\b(?:pledge|pledged|encumbrance)\b",
    "INSIDER":r"\b(?:insider trading|insider transaction|regulation 7)\b",
    "REGULATORY":r"\b(?:regulatory action|penalty|investigation|default|insolvency)\b",
    "CAPITAL":r"\b(?:preferential issue|rights issue|allotment|buyback|dilution)\b",
    "CORPORATE_EVENT":r"\b(?:acquisition|merger|demerger|order received|dividend|financial results)\b",
}
RISK=frozenset(TOPICS)-{"CORPORATE_EVENT"}
NOTICE=("Official export announcement subjects are disclosure review leads only. "
        "No document-content verification, misconduct conclusion, disclosure completeness or risk clearance. "
        "Symbol-only rows never establish exact issuer identity.")

def parse(raw,isin,instant):
    if not exact_isin(isin) or instant.tzinfo is None or not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("ANNOUNCEMENT_INPUT")
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
    header=next(reader,[])
    fields=[" ".join(v.upper().split()) for v in header]
    if len(fields)!=len(set(fields)) or set(fields) not in (BASE,BASE|{"ISIN"}):
        raise ValueError("ANNOUNCEMENT_SCHEMA_UNVERIFIED")
    events={};unbound=0
    for index,values in enumerate(reader):
        if index>=5000 or len(values)!=len(fields):
            raise ValueError("ANNOUNCEMENT_ROW_LIMIT_OR_SHAPE")
        row=dict(zip(fields,values))
        if "ISIN" not in row or not exact_isin(row["ISIN"].strip()):
            unbound+=1
            continue
        if row["ISIN"].strip()!=isin:
            continue
        symbol=row["SYMBOL"].strip()
        subject=" ".join(row["SUBJECT"].split())
        if not re.fullmatch(r"[A-Z0-9._&-]{1,40}",symbol) or not 1<=len(subject)<=250 or any(ord(ch)<32 for ch in subject):
            raise ValueError("ANNOUNCEMENT_ROW_INVALID")
        published=datetime.strptime(row["BROADCAST DATE/TIME"].strip(),"%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
        if published>instant:
            raise ValueError("ANNOUNCEMENT_FUTURE")
        if instant-published>timedelta(days=30):
            continue
        attachment=row["ATTACHMENT"].strip()
        attachment=attachment if valid_url(attachment,"NSE") else None
        topics=sorted(k for k,pattern in TOPICS.items() if re.search(pattern,subject,re.I))
        ident=sha256(json.dumps([isin,symbol,published.isoformat(),subject,attachment],separators=(",",":")).encode()).hexdigest()
        events[ident]={"id":ident,"isin":isin,"symbol":symbol,"published_at":published.isoformat(),
                       "subject":subject,"attachment":attachment,"topics":topics}
    return {"isin":isin,"status":STATUS,"unattributed_row_count":unbound,
            "events":sorted(events.values(),key=lambda v:(v["published_at"],v["id"]),reverse=True)[:100],
            "qualified":False,"notice":NOTICE}

def current(data,isin,instant):
    from . import publisher_integration
    rows=publisher_integration.select(data,isin,"COMPANY_ANNOUNCEMENT",instant)
    events={};receipts=[];unattributed=0
    for r in rows:
        if r.get("status")!=STATUS or r.get("publisher")!="NSE":
            continue
        observation=r.get("observation") or {}
        if observation.get("isin")!=isin or observation.get("qualified") is not False:
            continue
        receipts.append(r["sha256"])
        unattributed+=observation.get("unattributed_row_count",0)
        for v in observation.get("events",[])[:100]:
            try:
                stamp=datetime.fromisoformat(v["published_at"])
                if v["isin"]!=isin or not timedelta(0)<=instant-stamp<=timedelta(days=30):
                    continue
                event={**v,"source_sha256":r["sha256"],"source_url":r["url"]}
                prior=events.get(v["id"])
                if prior is None or (r["sha256"],r["url"])<(prior["source_sha256"],prior["source_url"]):
                    events[v["id"]]=event
            except (ValueError,TypeError,KeyError,AttributeError):
                continue
    return {"status":STATUS if receipts else "AWAITING_AUTHORIZED_EXPORT",
            "receipt_count":len(set(receipts)),"unattributed_row_count":unattributed,
            "events":sorted(events.values(),key=lambda v:(v["published_at"],v["id"]),reverse=True)[:100],
            "qualified":False,"notice":NOTICE}

def alerts(snapshot,instant,connect):
    from . import publisher_integration,company_reports
    if snapshot.get("enabled") is not True:
        return []
    data=publisher_integration.ledger(instant,connect=connect)
    results={}
    for isin in sorted(company_reports.grouped(snapshot))[:50]:
        for item in current(data,isin,instant)["events"]:
            stamp=datetime.fromisoformat(item["published_at"])
            topics=sorted(set(item["topics"])&RISK)
            if not topics or instant-stamp>timedelta(hours=72):
                continue
            ident="research-"+item["id"][:40]
            results[ident]={"id":ident,"category":"RISK_WARNING",
                "title":item["symbol"]+" · official disclosure review",
                "description":"NSE announcement subject matches "+", ".join(topics)+
                    ". Verify the attached filing; the topic alone does not establish adverse facts.",
                "event_date":stamp.astimezone(IST).date().isoformat(),"published_at":stamp.isoformat(),
                "source_name":"NSE announcement export","source_url":item["source_url"]}
    return sorted(results.values(),key=lambda v:v["published_at"],reverse=True)[:30]
