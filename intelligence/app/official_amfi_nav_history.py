"""Dated original AMFI export for monthly issuer NAV reconciliation."""
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
import re
import sqlite3
import time
from zoneinfo import ZoneInfo

import httpx

from . import nav_catalog, official_amfi_ssd as ssd
from .entitlement_registry import within_source_grant

URL = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx"
HEADER = "Scheme Code;NAV Name;Plan;Option;ISIN Div Payout/ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date"
MAX_BYTES = 8_000_000
IST = ZoneInfo("Asia/Kolkata")


def parse(raw, day):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("AMFI_HISTORY_DOWNLOAD_SIZE")
    lines = raw.decode("utf-8-sig").splitlines()
    if not lines or lines[0].strip() != HEADER or len(lines) > 40_000:
        raise ValueError("AMFI_HISTORY_HEADER")
    rows, seen, conflicts = {}, set(), set()
    published_date = day.strftime("%d-%b-%Y")
    for line in lines[1:]:
        if ";" not in line:
            continue
        row = [field.strip() for field in line.split(";")]
        if len(row) != 8 or not re.fullmatch(r"[1-9][0-9]{5,8}", row[0]) or row[7] != published_date:
            raise ValueError("AMFI_HISTORY_ROW_SCOPE")
        code, _, plan, option, isin, reinvestment, nav, _ = row
        if code in seen:
            conflicts.add(code)
        seen.add(code)
        if plan.upper() not in ("DIRECT", "DIRECT PLAN") or option.upper() not in ("GROWTH", "GROWTH OPTION", "DIRECT GROWTH", "DIRECT GROWTH OPTION"):
            continue
        if (reinvestment not in ("", "-") or not re.fullmatch(r"INF[A-Z0-9]{9}", isin)
                or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,8})?", nav) or Decimal(nav) <= 0):
            conflicts.add(code)
            continue
        rows[code] = (isin, nav)
    result = {code: value for code, value in rows.items() if code not in conflicts}
    if not result:
        raise ValueError("AMFI_HISTORY_NO_EXACT_GROWTH")
    return result


def fetch(day):
    scope = day.strftime("%d-%b-%Y")
    deadline = time.monotonic() + 25
    with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", URL, params={"frmdt": scope, "todt": scope},
                headers={"Accept": "text/plain", "User-Agent": "ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            result = bytearray()
            for chunk in response.iter_bytes():
                if time.monotonic() > deadline or len(result) + len(chunk) > MAX_BYTES:
                    raise ValueError("AMFI_HISTORY_DOWNLOAD_LIMIT")
                result.extend(chunk)
    return bytes(result)


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS official_amfi_nav_history (
        nav_date TEXT PRIMARY KEY, attempted_at REAL NOT NULL, status TEXT NOT NULL,
        source_hash TEXT, payload TEXT)""")


def refresh(instant, days, *, connect, loader=fetch):
    if not within_source_grant("AMFI_NAV_HISTORY"):
        return False
    today = instant.astimezone(IST).date()
    requested = sorted({day.isoformat() for day in days if 0 <= (today - day).days <= 67}, reverse=True)
    if not requested:
        return False
    now = instant.timestamp()
    with nav_catalog._LOCK, closing(connect()) as db, db:
        _table(db);ssd._table(db);db.execute("BEGIN IMMEDIATE")
        hold = db.execute("SELECT until FROM official_amfi_ter_cooldown WHERE singleton=1").fetchone()
        if hold and hold[0] > now:
            return False
        existing = {row["nav_date"]: row for row in db.execute("SELECT nav_date,attempted_at,status FROM official_amfi_nav_history")}
        due = [key for key in requested if key not in existing or existing[key]["attempted_at"] <= now -
               (7 * 86400 if existing[key]["status"] == "AVAILABLE" else 86400)]
        if not due:
            return False
        key = min(due, key=lambda date: existing[date]["attempted_at"] if date in existing else 0)
        db.execute("INSERT OR REPLACE INTO official_amfi_nav_history VALUES(?,?,'RUNNING',NULL,NULL)", (key, now))
        db.execute("""INSERT INTO official_amfi_ter_cooldown VALUES(1,?)
            ON CONFLICT(singleton) DO UPDATE SET until=MAX(until,excluded.until)""", (now + 900,))
    parsed, digest, blocked = None, None, now + 900
    try:
        day = date.fromisoformat(key)
        raw = loader(day)
        parsed = parse(raw, day)
        digest = sha256(raw).hexdigest()
    except httpx.HTTPStatusError as error:
        from .official_amfi_ter import failure_reason
        status = failure_reason(error)
        if error.response.status_code in (401, 403, 429) or error.response.is_redirect or error.response.status_code >= 500:
            blocked = now + 21600
        retry = error.response.headers.get("Retry-After", "")
        try:
            deadline = instant + timedelta(seconds=int(retry)) if re.fullmatch(r"[0-9]{1,12}", retry) else parsedate_to_datetime(retry)
            if deadline.tzinfo is not None:
                blocked = max(blocked, deadline.timestamp())
        except (ValueError, TypeError, OverflowError):
            pass
    except (OSError, httpx.RequestError):
        status, blocked = "TRANSPORT_UNAVAILABLE", now + 21600
    except (ValueError, TypeError):
        status = "RESPONSE_SCHEMA_OR_SCOPE_INVALID"
    else:
        status = "AVAILABLE"
    with nav_catalog._LOCK, closing(connect()) as db, db:
        changed = db.execute("""UPDATE official_amfi_nav_history SET status=?,source_hash=?,payload=?
            WHERE nav_date=? AND attempted_at=? AND status='RUNNING'""",
            (status, digest, json.dumps(parsed) if parsed else None, key, now)).rowcount
        if changed:
            db.execute("UPDATE official_amfi_ter_cooldown SET until=MAX(until,?) WHERE singleton=1", (blocked,))
            db.execute("DELETE FROM official_amfi_nav_history WHERE attempted_at < ?", (now - 75 * 86400,))
    return bool(changed and parsed)


def observations(instant, days, connect):
    if not days or not within_source_grant("AMFI_NAV_HISTORY"):
        return {}
    now = instant.timestamp()
    try:
        with nav_catalog._LOCK, closing(connect()) as db:
            _table(db)
            rows = db.execute("""SELECT * FROM official_amfi_nav_history WHERE status='AVAILABLE'
                AND attempted_at BETWEEN ? AND ?""", (now - 14 * 86400, now)).fetchall()
        return {row["nav_date"]: (row["source_hash"], json.loads(row["payload"])) for row in rows
                if row["nav_date"] in days and re.fullmatch(r"[a-f0-9]{64}", row["source_hash"] or "")}
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return {}
