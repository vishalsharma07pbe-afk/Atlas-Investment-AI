"""Positive BSE action evidence from an explicitly authorized exact-identity export.

No guessed code-to-ISIN association, adjustment factor, or completeness claim.
A source lacking a reported ISIN remains a receipt for manual identity review.
"""
import csv,io,re
from contextlib import closing
from datetime import date,datetime,timedelta
from hashlib import sha256
from .official_corporate_actions import isin_valid,terms,IST,HISTORY

STATUS="BSE_EXACT_ACTION_OBSERVATIONS"
REQUIRED={"Security Code","ISIN","Ex Date","Purpose"}
MAX_ROWS=50000

def action_kinds(subject):
    kinds=[k for k,p in (("DIVIDEND",r"\bdividend\b"),("BONUS",r"\bbonus\b"),
          ("SPLIT",r"\b(?:split|sub[ -]?division)\b"),("RIGHTS",r"\brights?\b")) if re.search(p,subject,re.I)]
    return kinds or ["OTHER"]

def action_day(value):
    if not isinstance(value,str):raise ValueError("BSE_ACTION_DATE")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):return date.fromisoformat(value)
    if re.fullmatch(r"\d{2}-[A-Za-z]{3}-\d{4}",value):return datetime.strptime(value,"%d-%b-%Y").date()
    raise ValueError("BSE_ACTION_DATE")

def parse(raw,identity,today):
    if not isin_valid(identity) or not isinstance(raw,bytes) or not 0<len(raw)<=8_000_000:raise ValueError("BSE_ACTION_SCOPE")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    headers=reader.fieldnames or []
    if len(headers)!=len(set(headers)) or not REQUIRED<=set(headers):raise ValueError("BSE_ACTION_IDENTITY_SCHEMA")
    bindings={};reverse={};out={}
    for n,row in enumerate(reader,1):
        if n>MAX_ROWS or None in row or any(v is None for v in row.values()):raise ValueError("BSE_ACTION_ROWS")
        code,isin=row["Security Code"].strip(),row["ISIN"].strip()
        if not re.fullmatch(r"[0-9]{6}",code) or not isin_valid(isin):raise ValueError("BSE_ACTION_IDENTITY")
        day=action_day(row["Ex Date"].strip())
        # Exact dated code/ISIN must be unambiguous across the supplied document.
        if bindings.setdefault((day,code),isin)!=isin or reverse.setdefault((day,isin),code)!=code:
            raise ValueError("BSE_ACTION_IDENTITY_CONFLICT")
        if isin!=identity or not today-timedelta(days=HISTORY)<=day<=today:continue
        subject=row["Purpose"].strip()
        if not 1<=len(subject)<=500:raise ValueError("BSE_ACTION_SUBJECT")
        key=(day.isoformat(),code,sha256(subject.encode()).hexdigest())
        out[key]={"date":key[0],"security_code":code,"subject":subject,"subject_sha256":key[2],
                  "action_types":action_kinds(subject),"reported_terms":terms(subject),
                  "adjustment_eligible":False,"settlement_verified":False}
    if not out:raise ValueError("BSE_ACTION_NO_EXACT_POSITIVE")
    return {"isin":identity,"events":[out[k] for k in sorted(out)],"qualified":False,
            "identity_basis":"EXPLICIT_DATED_BSE_CODE_AND_ISIN","coverage_verified":False}

def retain(db,row,receipt):
    """Called inside the existing fenced publisher-success transaction."""
    if (receipt.get("status")!=STATUS or row["publisher"]!="BSE" or
        row["objective"]!="CORPORATE_ACTION" or receipt.get("identity")!=row["identity"]):return
    value=receipt["observation"]
    if value["isin"]!=row["identity"] or value["qualified"] is not False:raise ValueError("BSE_ACTION_SCOPE")
    db.execute("""CREATE TABLE IF NOT EXISTS bse_publisher_action_archive(
      isin TEXT NOT NULL,event_date TEXT NOT NULL,security_code TEXT NOT NULL,subject TEXT NOT NULL,
      subject_hash TEXT NOT NULL,source_hash TEXT NOT NULL,observed_at TEXT NOT NULL,
      url TEXT NOT NULL,root_url TEXT NOT NULL,
      PRIMARY KEY(isin,event_date,security_code,subject_hash,source_hash,url,root_url))""")
    db.executemany("INSERT OR IGNORE INTO bse_publisher_action_archive VALUES(?,?,?,?,?,?,?,?,?)",
      ((value["isin"],v["date"],v["security_code"],v["subject"],v["subject_sha256"],receipt["sha256"],
        receipt["retrieved_at"],row["url"],row["root_url"]) for v in value["events"]))
    floor=(datetime.fromisoformat(receipt["retrieved_at"]).astimezone(IST).date()-timedelta(days=HISTORY)).isoformat()
    db.execute("DELETE FROM bse_publisher_action_archive WHERE event_date<?",(floor,))

def events(connect,identities,instant):
    from . import trusted_publisher_recovery as p
    wanted={i for i in identities if isin_valid(i)}
    if not wanted or len(wanted)>40000:return {}
    grants=[g for g in p.manifest(instant) if g["publisher"]=="BSE" and g["objective"]=="CORPORATE_ACTION"]
    if not grants:return {}
    today=instant.astimezone(IST).date();first=today-timedelta(days=HISTORY);found={}
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bse_publisher_action_archive'").fetchone():return {}
        for i,d,c,s,h,source,stamp,url,root in db.execute("""SELECT isin,event_date,security_code,subject,subject_hash,
          source_hash,observed_at,url,root_url FROM bse_publisher_action_archive WHERE event_date BETWEEN ? AND ?""",
          (first.isoformat(),today.isoformat())):
            if i not in wanted:continue
            try:
                observed=datetime.fromisoformat(stamp);day=date.fromisoformat(d)
                if (observed.tzinfo is None or observed>instant or day>observed.astimezone(IST).date()
                    or not re.fullmatch(r"[0-9]{6}",c) or not 1<=len(s)<=500
                    or sha256(s.encode()).hexdigest()!=h or not re.fullmatch(r"[a-f0-9]{64}",source)):continue
                if not p.active({"publisher":"BSE","objective":"CORPORATE_ACTION","identity":i,
                    "url":url,"root_url":root,"kind":"DOCUMENT"},grants):continue
            except (ValueError,TypeError,KeyError,AttributeError):continue
            for kind in action_kinds(s):found.setdefault(i,set()).add((d,kind))
    return {i:[{"date":d,"action_type":k} for d,k in sorted(rows)] for i,rows in found.items()}
