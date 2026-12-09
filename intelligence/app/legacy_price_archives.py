"""Offline legacy NSE cash-market archive evidence, including inactive ISINs.

Reads operator-authorized original ZIPs only. No network, current symbol lookup,
price adjustment, automatic merger splice, inferred zero or live registry write.
"""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import csv
import json
import re
import zipfile

from . import historical_security_events as exits
from .independent_valuation import bounded_read
from .long_history_validation import _unique, permitted

VERSION = "LEGACY-NSE-RAW-EVIDENCE-1"
ROOT = Path("/app/filing-reports/historical-price-archives")
LIMIT = 8_000_000
CSV_LIMIT = 16_000_000
MONTHS = ("JAN","FEB","MAR","APR","MAY","JUN","JUL","AUG","SEP","OCT","NOV","DEC")
REQUIRED = {"SYMBOL","SERIES","OPEN","HIGH","LOW","CLOSE","TOTTRDQTY","TIMESTAMP","ISIN"}


def valid_isin(value):
    if not isinstance(value, str) or not re.fullmatch(r"INE[A-Z0-9]{8}[0-9]", value):
        return False
    digits = "".join(str(ord(c)-55) if c.isalpha() else c for c in value)
    return sum(sum(divmod(int(c)*(2 if i%2 else 1),10))
               for i,c in enumerate(reversed(digits)))%10 == 0


def names(day):
    if type(day) is not date or not date(2012,1,1) <= day < date(2024,7,8):
        raise ValueError("LEGACY_ARCHIVE_DATE")
    base = f"cm{day.day:02d}{MONTHS[day.month-1]}{day.year:04d}bhav.csv"
    return base, base+".zip"


def positive(value):
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?",value):
        raise ValueError("LEGACY_PRICE")
    result = Decimal(value)
    if result <= 0:
        raise ValueError("LEGACY_PRICE")
    return result


def parse(raw, day, targets):
    csv_name, _ = names(day)
    if not isinstance(raw,bytes) or not 0<len(raw)<=LIMIT:
        raise ValueError("LEGACY_ARCHIVE_SIZE")
    if not targets or len(targets)>3000 or not all(valid_isin(s) for s in targets):
        raise ValueError("LEGACY_TARGET_ISIN")
    with zipfile.ZipFile(BytesIO(raw)) as z:
        entries=z.infolist()
        if len(entries)!=1 or entries[0].filename!=csv_name or entries[0].is_dir() or entries[0].file_size>CSV_LIMIT:
            raise ValueError("LEGACY_ARCHIVE_ENTRY")
        with z.open(entries[0]) as stream:
            data=stream.read(CSV_LIMIT+1)
        if len(data)>CSV_LIMIT:
            raise ValueError("LEGACY_ARCHIVE_SIZE")
    reader=csv.reader(StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
    headers=[v.strip() for v in next(reader, [])]
    nonempty=[v for v in headers if v]
    if len(nonempty)!=len(set(nonempty)) or not REQUIRED<=set(nonempty):
        raise ValueError("LEGACY_SCHEMA")
    idx={h:i for i,h in enumerate(headers) if h}
    rows={}
    seen_isins=set()
    digest=sha256(raw).hexdigest()
    date_text=f"{day.day:02d}-{MONTHS[day.month-1]}-{day.year:04d}"
    for n,cells in enumerate(reader):
        if n>=50000:raise ValueError("LEGACY_ROW_LIMIT")
        if not cells or all(not v.strip() for v in cells):continue
        if len(cells)!=len(headers):raise ValueError("LEGACY_ROW")
        def get(k):return cells[idx[k]].strip()
        if get("TIMESTAMP").upper()!=date_text:raise ValueError("LEGACY_WRONG_SESSION")
        isin=get("ISIN")
        if isin not in targets or get("SERIES") not in ("EQ","BE","BZ"):continue
        if isin in seen_isins:raise ValueError("LEGACY_AMBIGUOUS_SERIES")
        seen_isins.add(isin)
        symbol=get("SYMBOL")
        volume=get("TOTTRDQTY")
        if not re.fullmatch(r"[A-Z0-9&._-]{1,50}",symbol) or not re.fullmatch(r"[0-9]{1,15}",volume):
            raise ValueError("LEGACY_IDENTITY")
        if not int(volume):continue
        exits.assert_tradable(isin,day)
        o,h,l,c=(positive(get(k)) for k in ("OPEN","HIGH","LOW","CLOSE"))
        if not l<=min(o,c)<=max(o,c)<=h:raise ValueError("LEGACY_OHLC")
        rows[isin]={"isin":isin,"symbol":symbol,"series":get("SERIES"),"date":day.isoformat(),
                    "open":str(o),"high":str(h),"low":str(l),"close":str(c),"volume":int(volume),
                    "basis":"RAW_UNADJUSTED","archive_sha256":digest}
    return rows


def read_bundle(folder=ROOT):
    if not permitted():
        raise ValueError("LEGACY_ARCHIVES_NOT_AUTHORIZED")
    manifest=json.loads(bounded_read(folder/"manifest.json",1_000_000),object_pairs_hook=_unique)
    if manifest.get("methodology")!=VERSION or manifest.get("authorization_attested") is not True:
        raise ValueError("LEGACY_ARCHIVE_ATTESTATION")
    targets=manifest["target_isins"]
    if not isinstance(targets,list) or not 1<=len(targets)<=3000 or not all(valid_isin(s) for s in targets) or len(set(targets))!=len(targets):
        raise ValueError("LEGACY_TARGET_ISIN")
    archives=manifest["archives"]
    if not isinstance(archives,list) or not 1<=len(archives)<=3000:raise ValueError("LEGACY_ARCHIVE_COUNT")
    result={s:[] for s in targets}
    seen=set()
    total_observations=0
    for receipt in archives:
        day=date.fromisoformat(receipt["date"])
        _,filename=names(day)
        if day in seen or not re.fullmatch(r"[a-f0-9]{64}",receipt["sha256"]):
            raise ValueError("LEGACY_RECEIPT")
        seen.add(day)
        raw=bounded_read(folder/filename,LIMIT)
        if sha256(raw).hexdigest()!=receipt["sha256"]:raise ValueError("LEGACY_RECEIPT_MISMATCH")
        parsed=parse(raw,day,set(targets))
        total_observations+=len(parsed)
        if total_observations>250_000:raise ValueError("LEGACY_OBSERVATION_LIMIT")
        for isin,row in parsed.items():
            result[isin].append(row)
    return {isin:sorted(rows,key=lambda r:r["date"]) for isin,rows in result.items()}


def audit(folder=ROOT):
    data=read_bundle(folder)
    return {"methodology":VERSION,"status":"OPERATOR_ATTESTED_RAW_HISTORY_OBSERVED",
            "qualified":False,"total_return_verified":False,"terminal_proceeds_verified":False,
            "securities":[{"isin":isin,"observations":len(rows),"first":rows[0]["date"] if rows else None,
                           "last":rows[-1]["date"] if rows else None,
                           "last_scheduled_trade_observed":bool(rows and isin in exits.BY_ISIN and
                            rows[-1]["date"]==exits.BY_ISIN[isin].last_scheduled_trade_date)}
                          for isin,rows in sorted(data.items())],
            "notice":"Raw as-traded observations only; not an adjusted or complete historical return series."}


if __name__=="__main__":
    try:
        print(json.dumps(audit(),indent=2,sort_keys=True))
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError,StopIteration,csv.Error,zipfile.BadZipFile):
        print(json.dumps({"methodology":VERSION,"status":"AWAITING_VALID_AUTHORIZED_ARCHIVES","qualified":False}))
        raise SystemExit(1)
