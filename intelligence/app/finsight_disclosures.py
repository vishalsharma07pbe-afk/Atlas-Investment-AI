"""Scoped official reported facts and review leads, not independent misconduct findings."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from collections import defaultdict
import csv,io,re,json
from .replay_evidence import exact_isin
from .publisher_scope import IST,valid_url

PIT="NSE_PIT_REPORTED_EQUITY_ROWS"
BSE="BSE_EXACT_ISIN_PDF_LEAD"
NSE_PDF="NSE_EXACT_ISIN_PDF_LEAD"
DEALS="OFFICIAL_DEAL_SIDES_EXACT_ISIN"
SHARED_DEALS="OFFICIAL_SHARED_DEAL_FILE"
NOTICE="Reported public disclosures only. No inferred institutional intent, adverse verdict, or complete disclosure coverage. Revised or conflicting observations require review."
def norm(s):
    return " ".join(s.split()).casefold()
def day(s):
    for fmt in ("%d-%m-%Y","%d-%b-%Y","%Y-%m-%d","%d/%m/%Y","%d %b %Y"):
        try:return datetime.strptime(s,fmt).date()
        except ValueError:pass
    raise ValueError("DISCLOSURE_DATE")
def qty(s):
    if not re.fullmatch(r"(?:[0-9]{1,15}|[0-9]{1,3}(?:,[0-9]{3}){1,4})",s):raise ValueError("DISCLOSURE_QUANTITY")
    return int(s.replace(",",""))
def amount(s):
    if not re.fullmatch(r"(?:[0-9]{1,15}|[0-9]{1,3}(?:,[0-9]{3}){1,4})(?:\.[0-9]{1,4})?",s):raise ValueError("DISCLOSURE_VALUE")
    return Decimal(s.replace(",",""))
def digest(v):
    return sha256(json.dumps(v,separators=(",",":"),sort_keys=True).encode()).hexdigest()

def pit_html(raw,isin,today):
    from .nse_pledge_filings import Tables
    if not exact_isin(isin) or not isinstance(raw,bytes) or not 0<len(raw)<=4_000_000:raise ValueError("PIT_INPUT")
    parser=Tables();parser.feed(raw.decode("utf-8-sig"));parser.close()
    meta=defaultdict(set)
    for table in parser.tables:
        for row in table:
            if len(row)==2 and norm(row[0]) in ("isin code","nse symbol","date of filing","disclosure under regulation","revised filing"):
                meta[norm(row[0])].add(row[1])
    def one(k):
        if len(meta[k])!=1:raise ValueError("PIT_METADATA")
        return next(iter(meta[k]))
    if one("isin code")!=isin or norm(one("disclosure under regulation")) not in ("regulation 7 (2)","regulation 7 (3)"):raise ValueError("PIT_IDENTITY")
    filed=day(one("date of filing"));symbol=one("nse symbol");revised=norm(one("revised filing"))
    if not today-timedelta(days=365)<=filed<=today or not re.fullmatch(r"[A-Z0-9._&-]{1,50}",symbol) or revised not in ("yes","no"):raise ValueError("PIT_SCOPE")
    tables=[]
    for table in parser.tables:
        headers=" ".join(norm(x) for row in table[:3] for x in row)
        if all(v in headers for v in ("type of instrument","category of person","securities acquired / disposed","transaction type","date of intimation to company")):
            tables.append(table)
    if len(tables)!=1:raise ValueError("PIT_LAYOUT")
    rows=[];skipped=0;seen=set()
    for r in tables[0]:
        if not r or not re.fullmatch(r"[0-9]{1,6}",r[0]):continue
        if len(r)!=24 or r[0] in seen:raise ValueError("PIT_ROW_LAYOUT")
        seen.add(r[0])
        if len(seen)>1000:raise ValueError("PIT_ROW_LIMIT")
        if norm(r[1])!="equity":skipped+=1;continue
        prior=qty(r[6]);quantity=qty(r[8]);value=amount(r[9]);post=qty(r[11])
        side=norm(r[10]);mode=norm(r[15]);start=day(r[13]);end=day(r[14]);notified=day(r[16])
        if not start<=end<=notified<=filed or quantity<=0:raise ValueError("PIT_DATES_OR_QUANTITY")
        if side in ("buy","sell"):
            if post!=prior+(quantity if side=="buy" else -quantity):raise ValueError("PIT_SHARE_RECONCILIATION")
        elif side not in ("pledge","revoke","invocation","pledge release"):skipped+=1;continue
        # Deliberately exclude personal names, CIN/DIN, notes and raw text.
        category=norm(r[3])
        category=category if category in ("promoter","promoter group","director","designated person","immediate relative","key managerial personnel") else "other"
        market=mode in ("market purchase","market sale","on market","on-market") and side in ("buy","sell") and r[22] in ("NSE","BSE")
        rows.append({"row":int(r[0]),"category":category,"side":side.upper(),"quantity":quantity,"reported_value_inr":str(value),
            "prior_shares":prior,"post_shares":post,"from_date":start.isoformat(),"to_date":end.isoformat(),
            "mode":mode if mode in ("market purchase","market sale","on market","on-market","esop","pledge release","off market","off-market","gift") else "other",
            "market_transaction":market,"venue":r[22] if r[22] in ("NSE","BSE") else None})
    if not seen:raise ValueError("PIT_NO_ROWS")
    return {"isin":isin,"symbol":symbol,"filing_date":filed.isoformat(),"revised":revised=="yes","rows":rows,
            "non_equity_or_unsupported_rows":skipped,"qualified":False,"notice":NOTICE}

def bse_pdf_text(text,isin,today,publisher="BSE"):
    """Only exact ISIN on a dated cover and explicit subject. No guessed scrip mapping."""
    if publisher not in ("NSE","BSE") or not exact_isin(isin) or not isinstance(text,str) or len(text)>200000:raise ValueError("BSE_COVER")
    from .official_announcement_leads import TOPICS
    identities=set(re.findall(r"\bINE[A-Z0-9]{9}\b",text))
    addressee=r"\b(?:BSE Limited|BSE Ltd\.?|Bombay Stock Exchange)\b" if publisher=="BSE" else r"\b(?:National Stock Exchange of India|NSE Limited|NSE Ltd\.?)\b"
    if identities!={isin} or not re.search(r"\bISIN(?:\s+Code)?\s*[:\-]?\s*"+re.escape(isin)+r"\b",text,re.I) or not re.search(addressee,text,re.I):raise ValueError("BSE_IDENTITY")
    subjects=list(re.finditer(r"(?im)^\s*(?:subject|sub\.?)[ \t]*[:\-][ \t]*",text))
    if len(subjects)!=1:raise ValueError("BSE_SUBJECT")
    # Header date only: never confuse a date mentioned in the body or the
    # outgoing auditor's letter with the filing cover date.
    header=text[:subjects[0].start()]
    dates=set()
    pattern=r"(?:[0-9]{1,2}[-/.][0-9]{1,2}[-/.]20[0-9]{2}|[0-9]{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\s+20[0-9]{2}|[A-Za-z]{3,9}\s+[0-9]{1,2},\s+20[0-9]{2})"
    for match in re.findall(r"(?im)^[ \t]*(?:(?:date|dated)[ \t]*:?[ \t]*)?("+pattern+r")[ \t]*$",header):
        match=re.sub(r"(?<=\d)(?:st|nd|rd|th)\b","",match,flags=re.I)
        for fmt in ("%d-%m-%Y","%d/%m/%Y","%d.%m.%Y","%d %B %Y","%d %b %Y","%B %d, %Y","%b %d, %Y"):
            try:dates.add(datetime.strptime(match,fmt).date())
            except ValueError:pass
    recent={d for d in dates if today-timedelta(days=30)<=d<=today}
    if len(recent)!=1:raise ValueError("BSE_DATE_AMBIGUOUS")
    remainder=text[subjects[0].end():].lstrip()
    lines=[]
    for line in remainder.splitlines()[:5]:
        line=line.strip()
        if not line or re.match(r"(?i)^(?:ref\b|dear\b|pursuant\b|this is\b|with reference\b|we wish\b)",line):break
        lines.append(line)
    subject=" ".join(" ".join(lines).split())
    if not 4<=len(subject)<=250:raise ValueError("BSE_SUBJECT")
    topics=sorted(k for k,v in TOPICS.items() if re.search(v,subject,re.I))
    # Literal subject semantics only; a resignation at a subsidiary is not
    # a resignation at the listed issuer. No misconduct or sentiment inference.
    semantics=[]
    if "AUDITOR" in topics and re.search(r"\bresign(?:ation|ed|s)?\b",subject,re.I):
        scope="SUBSIDIARY" if re.search(r"\bsubsidiar(?:y|ies)\b",subject,re.I) else "SCOPE_UNVERIFIED"
        semantics.append({"kind":"AUDITOR_RESIGNATION_SUBJECT","scope":scope})
    # Explicit scoped topic phrases are leads even when the body is ambiguous.
    for topic,kind,pattern in (("GOING_CONCERN","GOING_CONCERN_SUBJECT",r"\bgoing concern\b"),("RELATED_PARTY","RELATED_PARTY_TRANSACTION_SUBJECT",r"\brelated party\s+transactions?\b"),("REGULATORY","REGULATORY_ORDER_SUBJECT",r"\b(?:penalty|regulatory order|show cause)\b")):
        if topic in topics and re.search(pattern,subject,re.I):semantics.append({"kind":kind,"scope":"SCOPE_UNVERIFIED"})
    return {"isin":isin,"document_date":next(iter(recent)).isoformat(),"subject":subject,"topics":topics,"semantic_leads":semantics,
            "publication_time":None,"qualified":False,"notice":NOTICE+" Document date is not exchange broadcast time."}

def deals_csv(raw,isin,today,kind,bindings=None):
    bindings=bindings or {}
    if not exact_isin(isin) or kind not in ("BULK","BLOCK") or not isinstance(raw,bytes) or not 0<len(raw)<=2_000_000:raise ValueError("DEAL_INPUT")
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""))
    # Exact historical circular and modern public report headers. Reject
    # duplicates after canonicalization, and never use client code or remarks.
    aliases={"date":"date of trade","security name":"scrip name","buy/sell":"buy (b) / sell (s)","buy / sell":"buy (b) / sell (s)",
             "trade price / wght. avg. price":"trade price / weighted average trade price","trade price / wght.avg. price":"trade price / weighted average trade price"}
    fields=[aliases.get(norm(v),norm(v)) for v in next(reader,[])]
    required={"date of trade","symbol","scrip name","client name","buy (b) / sell (s)","quantity traded","trade price / weighted average trade price"}
    if len(fields)!=len(set(fields)) or not required<=set(fields) or set(fields)-required-{"isin","remarks"}:raise ValueError("DEAL_EXPORT_SCHEMA")
    rows=[];seen=set();unbound=0
    for index,values in enumerate(reader):
        if index>=10000 or len(values)!=len(fields):raise ValueError("DEAL_EXPORT_LIMIT")
        r=dict(zip(fields,values))
        explicit=r.get("isin","").strip()
        if explicit and explicit!=isin:continue
        d=day(r["date of trade"].strip());symbol=r["symbol"].strip()
        binding=bindings.get((d.isoformat(),symbol))
        if not explicit and not binding:unbound+=1;continue
        side=r["buy (b) / sell (s)"].strip().upper();q=qty(r["quantity traded"].strip());p=amount(r["trade price / weighted average trade price"].strip())
        if not today-timedelta(days=120)<=d<today or side not in ("B","S","BUY","SELL") or q<=0 or p<=0 or not re.fullmatch(r"[A-Z0-9._&-]{1,50}",symbol):raise ValueError("DEAL_EXPORT_ROW")
        side="BUY" if side in ("B","BUY") else "SELL"
        client=r["client name"]
        if not 1<=len(client)<=180:raise ValueError("DEAL_CLIENT")
        ident=digest([isin,d.isoformat(),symbol,kind,client.casefold(),side,q,str(p.normalize())])
        if ident in seen:raise ValueError("DEAL_DUPLICATE")
        seen.add(ident)
        rows.append({"id":ident,"trade_date":d.isoformat(),"symbol":symbol,"side":side,"quantity":q,"price_inr":str(p),"reported_value_inr":str(p*q),"identity_basis":"EXPLICIT_ISIN" if explicit else "SAME_DATE_OFFICIAL_CASH_ARCHIVE","identity_source_sha256":None if explicit else binding})
    return {"isin":isin,"deal_type":kind,"rows":rows[:200],"matched_count":len(rows),"unattributed_count":unbound,"qualified":False,"notice":NOTICE+" Bulk and block sides are not additive; no counterparty classification."}

def current(data,isin,instant):
    from .publisher_integration import select
    from . import finsight_governance
    groups={};bindings=None
    for objective,status in (("GOVERNANCE_FILING",finsight_governance.STATUS),("INSIDER_DISCLOSURE",PIT),("COMPANY_ANNOUNCEMENT",BSE),("BULK_DEALS",DEALS),("BLOCK_DEALS",DEALS)):
        selected=[]
        for r in select(data,isin,objective,instant):
            v=r.get("observation") or {}
            if (r.get("status")!=status and not (objective=="COMPANY_ANNOUNCEMENT" and r.get("status")==NSE_PDF)) or v.get("isin")!=isin or v.get("qualified") is not False:continue
            if status==DEALS:
                valid=[]
                for item in v.get("rows",[]):
                    if item.get("identity_basis")=="EXPLICIT_ISIN":valid.append(item)
                    elif item.get("identity_basis")=="SAME_DATE_OFFICIAL_CASH_ARCHIVE":
                        if bindings is None:
                            from . import dated_source_identity
                            bindings=dated_source_identity.read(isin,instant.astimezone(IST).date())
                        if bindings.get((item["trade_date"],item["symbol"]))==item.get("identity_source_sha256"):valid.append(item)
                v={**v,"rows":valid,"matched_count":len(valid)}
            selected.append({**v,"source_url":r["url"],"source_sha256":r["sha256"],"publisher":r["publisher"]})
        # Do not aggregate revisions or duplicate source rows.
        unique={r["source_sha256"]:r for r in selected}
        groups[objective]={"status":"REPORTED_OBSERVATIONS" if unique else "AWAITING_AUTHORIZED_EVIDENCE",
                           "receipts":list(unique.values())[:20]}
    return {"groups":groups,"qualified":False,"notice":NOTICE}
