"""Document-bound independent event assessments, never auto-signed.

The existing independently pinned public-evidence review key validates a
separate, strict domain-specific envelope. No key is created or exported.
Only exact currently authorized document digests and current article text
fingerprints can enter a review. Assessments are opinions, not price forecasts.
"""
from datetime import date,datetime,timedelta
from hashlib import sha256
from pathlib import Path
import json,re
from .publisher_scope import valid_url,IST
from .replay_evidence import exact_isin
from .reviewed_valuation_assumptions import verify_envelope,_unique,canonical
from .independent_valuation import bounded_read

VERSION="FINSIGHT-INDEPENDENT-EVENT-REVIEW-1"
DIRECTORY=Path("/app/filing-reports")
NOTICE="Independent reviewer assessment of exact current document-linked event, not verified market direction, price effect, or trading advice. No signature or neutral sentiment is fabricated."
DIRECTIONS=("ADVERSE","FAVORABLE","MIXED","INDETERMINATE")
CATEGORIES=("AUDITOR","GOING_CONCERN","RELATED_PARTY","REGULATORY","CAPITAL","PLEDGE","INSIDER","CORPORATE_EVENT")
KEYS={"schema","isin","source_sha256","article_id","article_sha256","event_category","assessment","reviewed_on","expires_on"}
def digest(value):
    return isinstance(value,str) and re.fullmatch(r"[a-f0-9]{64}",value) is not None

def candidates(isin,disclosures,news,instant):
    if not exact_isin(isin) or (news or {}).get("isin")!=isin:return []
    docs={}
    for r in (disclosures.get("groups",{}).get("COMPANY_ANNOUNCEMENT",{}).get("receipts",[]))[:20]:
        try:
            document_date=date.fromisoformat(r["document_date"])
            if r["isin"]!=isin or r["qualified"] is not False or not digest(r["source_sha256"]) or not valid_url(r["source_url"],r["publisher"]) or not r["source_url"].lower().endswith(".pdf"):continue
            if not 0<=(instant.astimezone(IST).date()-document_date).days<=30:continue
            topics=sorted(set(r["topics"])&set(CATEGORIES))
            if topics:docs.setdefault(r["source_url"],{})[r["source_sha256"]]=(topics,document_date)
        except (ValueError,TypeError,KeyError,AttributeError):continue
    out=[]
    for article in news.get("articles",[])[:100]:
        try:
            stamp=datetime.fromisoformat(article["published_at"])
            if not timedelta(0)<=instant-stamp<=timedelta(hours=72) or not isinstance(article["headline"],str) or not 8<=len(article["headline"])<=300:continue
            ident=article["id"]
            if not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{40}",ident):continue
            options=docs.get(article["url"],{})
            if len(options)!=1:continue # revision conflict requires a fresh exact match
            source,(topics,document_date)=next(iter(options.items()))
            fingerprint=sha256(canonical({k:article[k] for k in ("id","headline","url","published_at")})).hexdigest()
            out.append({"isin":isin,"source_sha256":source,"article_id":ident,"article_sha256":fingerprint,"event_categories":topics,"source_url":article["url"],"earliest_review_date":max(document_date,stamp.astimezone(IST).date()).isoformat(),"qualified":False})
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return sorted(out,key=lambda x:(x["source_sha256"],x["article_id"]))[:20]

def valid(body,candidate,today):
    try:
        if not isinstance(body,dict) or set(body)!=KEYS or body["schema"]!=VERSION:return False
        if any(body[k]!=candidate[k] for k in ("isin","source_sha256","article_id","article_sha256")):return False
        reviewed,expires=(date.fromisoformat(body[k]) for k in ("reviewed_on","expires_on"))
        return (date.fromisoformat(candidate["earliest_review_date"])<=reviewed<=today<=expires<=reviewed+timedelta(days=7) and body["event_category"] in candidate["event_categories"] and body["assessment"] in DIRECTIONS)
    except (ValueError,KeyError,TypeError):return False

def assess(isin,disclosures,news,instant,directory=DIRECTORY):
    pending=candidates(isin,disclosures,news,instant)
    reviewed=[];today=instant.astimezone(IST).date()
    for c in pending:
        try:
            name="finsight-event-"+c["source_sha256"]+"-"+c["article_id"]+".json"
            body=verify_envelope(json.loads(bounded_read(directory/name,16000),object_pairs_hook=_unique),directory/"valuation-review-public-key.bin")
            if valid(body,c,today):
                reviewed.append({**{k:body[k] for k in KEYS},"review_sha256":sha256(canonical(body)).hexdigest(),"source_url":c["source_url"],"qualified":False})
        except (OSError,ValueError,TypeError,KeyError):continue
    return {"status":"INDEPENDENT_EVENT_ASSESSMENTS" if reviewed else "INDEPENDENT_REVIEW_REQUIRED" if pending else "NO_EXACT_DOCUMENT_LINK",
            "review_candidates":pending,"assessments":reviewed,"qualified":False,"notice":NOTICE}
