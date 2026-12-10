"""Read already-authorized immutable official cash listing evidence."""
from datetime import date,timedelta
import re
from fastapi import HTTPException
from .market_client import backend_json
from .replay_evidence import exact_isin

def read(isin,today,loader=None):
    if not exact_isin(isin):return {}
    try:
        data=(loader or backend_json)("/api/v1/market-data/dated-cash-identities?isin="+isin)
        if data.get("isin")!=isin or data.get("status")!="DATED_ARCHIVE_IDENTITIES":return {}
        rows=data.get("items")
        if not isinstance(rows,list) or len(rows)>240:return {}
        result={};conflicts=set()
        for r in rows:
            day=date.fromisoformat(r["trade_date"])
            if r["isin"]!=isin or not today-timedelta(days=120)<=day<today:continue
            if not re.fullmatch(r"[A-Za-z0-9._&-]{1,50}",r["symbol"]) or not re.fullmatch(r"[a-f0-9]{64}",r["source_sha256"]):continue
            key=(day.isoformat(),r["symbol"])
            if key in result and result[key]!=r["source_sha256"]:conflicts.add(key)
            result[key]=r["source_sha256"]
        return {k:v for k,v in result.items() if k not in conflicts}
    except (HTTPException,OSError,ValueError,TypeError,KeyError,AttributeError):return {}
