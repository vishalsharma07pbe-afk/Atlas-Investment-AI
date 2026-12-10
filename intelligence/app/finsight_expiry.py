"""Observed NIFTY index futures expiry sessions from scoped official final files.

This is market-level calendar context for cash equities, not derivatives
trading, stock contract membership, or a predicted expiry effect.
"""
import csv
import io
import re
import zipfile
from datetime import date
from statistics import median,mean
from .publisher_scope import valid_url

STATUS="NSE_NIFTY_FUTURES_FILE_OBSERVATION"
NOTICE="Observed NIFTY futures expiry-file context, not stock derivatives membership, complete expiry calendar, or causal evidence. Cash-equity returns only; no signal."
MAX_ZIP=8_000_000
MAX_CSV=24_000_000

def parse(raw,url,today):
    if not valid_url(url,"NSE") or not isinstance(raw,bytes) or not 0<len(raw)<=MAX_ZIP:
        raise ValueError("EXPIRY_SOURCE")
    name=url.rsplit("/",1)[-1]
    match=re.fullmatch(r"BhavCopy_NSE_FO_0_0_0_(\d{8})_F_0000\.csv\.zip",name)
    if not match:
        raise ValueError("EXPIRY_FILENAME")
    text=match[1];day=date(int(text[:4]),int(text[4:6]),int(text[6:]))
    if not date(2024,7,8)<=day<today:
        raise ValueError("EXPIRY_DATE")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members=archive.infolist()
            if len(members)!=1 or members[0].filename!=name[:-4] or members[0].is_dir() or members[0].file_size>MAX_CSV:
                raise ValueError("EXPIRY_ARCHIVE")
            with archive.open(members[0]) as stream:
                content=stream.read(MAX_CSV+1)
            if len(content)>MAX_CSV:
                raise ValueError("EXPIRY_ARCHIVE")
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:
        raise ValueError("EXPIRY_ARCHIVE") from exc
    reader=csv.reader(io.StringIO(content.decode("utf-8-sig"),newline=""))
    fields=[v.strip().casefold() for v in next(reader,[])]
    required={"traddt","bizdt","sgmt","src","fininstrmtp","tckrsymb","xprydt","fininstrmactlxprydt"}
    if len(fields)!=len(set(fields)) or not required<=set(fields):
        raise ValueError("EXPIRY_SCHEMA")
    found=False;contracts=0
    for index,values in enumerate(reader):
        if index>=150000 or len(values)!=len(fields):
            raise ValueError("EXPIRY_ROWS")
        r=dict(zip(fields,values))
        if r["traddt"]!=day.isoformat() or r["bizdt"]!=day.isoformat() or r["src"]!="NSE" or r["sgmt"]!="FO":
            raise ValueError("EXPIRY_FILE_SCOPE")
        if r["fininstrmtp"]!="IDF" or r["tckrsymb"]!="NIFTY":
            continue
        original=date.fromisoformat(r["xprydt"]);actual=date.fromisoformat(r["fininstrmactlxprydt"])
        if actual>original or actual<day or (original-actual).days>14:
            raise ValueError("EXPIRY_CONTRACT_DATE")
        contracts+=1
        if actual==day:found=True
    if not contracts:
        raise ValueError("EXPIRY_CONTRACTS_MISSING")
    return {"status":STATUS,"session_date":day.isoformat(),"observed_expiry":found,"nifty_futures_rows":contracts,
            "qualified":False,"notice":NOTICE}

def study(rows,data,instant):
    from . import publisher_integration
    result={"status":"INSUFFICIENT_OBSERVED_EXPIRIES","events":[],"qualified":False,"notice":NOTICE}
    if not isinstance(rows,list) or not 253<=len(rows)<=500:
        return result
    # The calling price experiment has already checked exact identity, adjusted
    # provenance, sessions and recorded corporate actions for this full window.
    receipts=publisher_integration.select(data,"NSE","EXPIRY_CONTEXT",instant)
    dates={}
    for r in receipts:
        v=r.get("observation") or {}
        if r.get("status")!=STATUS or v.get("qualified") is not False or v.get("observed_expiry") is not True:
            continue
        dates.setdefault(v["session_date"],set()).add(r["sha256"])
    index={r["trade_date"]:i for i,r in enumerate(rows)}
    for day,hashes in sorted(dates.items()):
        i=index.get(day)
        if i is None or i<5 or i+1>=len(rows) or len(hashes)!=1:
            continue
        try:
            pre=float(rows[i-1]["close"])/float(rows[i-5]["close"])-1
            around=float(rows[i+1]["close"])/float(rows[i-1]["close"])-1
        except (TypeError,ValueError,KeyError,ArithmeticError):
            continue
        if not -1<pre<3 or not -1<around<3:
            continue
        result["events"].append({"session_date":day,"pre_expiry_return_percent":round(100*pre,4),
                                 "around_expiry_return_percent":round(100*around,4),"source_sha256":next(iter(hashes))})
    events=result["events"]
    if len(events)>=6:
        result.update(status="DESCRIPTIVE_OBSERVED_EXPIRY_SAMPLE",event_count=len(events),
                      median_pre_return_percent=round(median(v["pre_expiry_return_percent"] for v in events),4),
                      median_around_return_percent=round(median(v["around_expiry_return_percent"] for v in events),4))
    return result
