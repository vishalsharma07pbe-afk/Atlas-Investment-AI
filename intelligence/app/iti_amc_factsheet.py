"""ITI AMC monthly observations through its public digital factsheet catalog."""
from calendar import month_name, monthrange
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
import re
import sqlite3
import time
from urllib.parse import urljoin, urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx

from . import nav_catalog
from .fund_local_evidence import INDEXES, unique

VERSION = "ITI-AMC-FACTSHEET-1"
CATALOG = "https://itiamc.com/jeeth/api/v1/catalog/digitalfactsheet"
ORIGIN = "https://www.itiamc.com/"
IST = ZoneInfo("Asia/Kolkata")
MAX_BYTES = 1_000_000
HOSTS = {"www.itiamc.com", "itiamc.com"}
SCHEMES = {
    "Large-Cap": ("ITI Large Cap Fund", "LARGE_CAP", "large cap fund"),
    "Mid-Cap": ("ITI Mid Cap Fund", "MID_CAP", "mid cap fund"),
    "Small-Cap": ("ITI Small Cap Fund", "SMALL_CAP", "small cap fund"),
    "Flexi-Cap": ("ITI Flexi Cap Fund", "FLEXI_CAP", "flexi cap fund"),
    "Large-Mid-Cap-Fund": ("ITI Large & Mid Cap Fund", "LARGE_MID_CAP", "large & mid cap fund"),
    "Multi-Cap": ("ITI Multi Cap Fund", "MULTI_CAP", "multicap fund"),
}
BENCHMARK_NAMES = {**{name: name for name in INDEXES},
    "NIFTY 500 TOTAL RETURN INDEX": "NIFTY 500 TRI",
    "NIFTY LARGE MIDCAP 250 TOTAL RETURN INDEX": "NIFTY LARGEMIDCAP 250 TRI",
    "NIFTY 500 MULTICAP 50:25:25 TRI": "NIFTY MULTICAP 50:25:25 TRI"}


def location(url, today):
    if not isinstance(url, str) or len(url) > 240:
        raise ValueError("ITI_URL")
    target = urlsplit(url)
    pattern = r"/digitalfactsheet/([A-Za-z]+)(20[0-9]{2})/(?:index\.html|innerpages/([A-Za-z-]+)\.html)?"
    match = re.fullmatch(pattern, target.path)
    if target.scheme != "https" or target.netloc not in HOSTS or target.query or target.fragment or not match:
        raise ValueError("ITI_URL")
    if match[3] is not None and match[3] not in SCHEMES:
        raise ValueError("ITI_SCHEME_LINK")
    try:
        month = list(month_name).index(match[1])
        year = int(match[2])
        end = date(year, month, monthrange(year, month)[1])
    except (ValueError, IndexError):
        raise ValueError("ITI_MONTH") from None
    if not 0 <= (today - end).days <= 60:
        raise ValueError("ITI_MONTH")
    return end, match[3]


def _html(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("ITI_SIZE")
    return raw.decode("utf-8-sig")


def catalog_link(raw, today):
    payload = json.loads(_html(raw), object_pairs_hook=unique)
    rows = payload["data"]["digitalFactsheetReturnValue"]
    if type(payload.get("status")) is not int or payload["status"] != 0 or not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("ITI_CATALOG_SCHEMA")
    found = {}
    for row in rows:
        url = urljoin(ORIGIN, row["digitalFactsheetUrl"])
        try:
            period, slug = location(url, today)
        except ValueError:
            continue
        if slug is None:
            canonical = url if url.endswith("/index.html") else url + "index.html"
            found.setdefault(period, set()).add(canonical)
    if not found or len(found[max(found)]) != 1:
        raise ValueError("ITI_CATALOG_LATEST")
    return next(iter(found[max(found)]))


class Document(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.headings = {"h1": [], "h2": []}
        self.links = []
        self.nav_rows = []
        self.nav_section = False
        self.row = self.cell = self.heading = None
        self.ignored = 0
        self.feed(_html(raw))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.ignored += 1
        if self.ignored:
            return
        if tag in self.headings:
            self.heading = (tag, [])
        if tag == "a":
            href = dict(attrs).get("href")
            if href and len(href) <= 240:
                self.links.append(href)
        if tag == "tr":
            self.row = []
        if tag in ("td", "th") and self.row is not None:
            self.cell = []
        if tag in ("br", "p") and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.ignored:
            return
        for parts in (self.cell, self.heading[1] if self.heading else None):
            if parts is not None:
                parts.append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.ignored:
            self.ignored -= 1
            return
        if self.ignored:
            return
        if self.heading and self.heading[0] == tag:
            heading = " ".join("".join(self.heading[1]).split())
            self.headings[tag].append(heading)
            if tag == "h2":
                self.nav_section = heading.startswith("NAV as on ")
            self.heading = None
        if tag in ("td", "th") and self.row is not None and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            if self.nav_section:
                self.nav_rows.append(self.row)
            self.row = self.cell = None


def scheme_links(raw, index, today):
    period, slug = location(index, today)
    if slug is not None:
        raise ValueError("ITI_INDEX_LINK")
    links = {}
    for href in Document(raw).links:
        candidate = urljoin(index, href)
        try:
            candidate_period, key = location(candidate, today)
        except ValueError:
            continue
        if key and candidate_period == period and urlsplit(candidate).netloc == urlsplit(index).netloc:
            links.setdefault(key, set()).add(candidate)
    return {key: next(iter(links[key])) for key in SCHEMES if len(links.get(key, ())) == 1}


def _day(value):
    value = re.sub(r"^(\d{1,2})(?:st|nd|rd|th) ", r"\1 ", value)
    value = re.sub(r"^Sept ", "Sep ", value)
    for fmt in ("%d-%b-%y", "%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError("ITI_DATE")


def parse(raw, url, today):
    period, key = location(url, today)
    if not key:
        raise ValueError("ITI_SCHEME_LINK")
    name, category, expected_category = SCHEMES[key]
    document = Document(raw)
    if document.headings["h1"] != [name]:
        raise ValueError("ITI_HEADING")

    def one(label):
        matches = [row[1] for row in document.rows if len(row) == 2 and row[0].casefold().rstrip(":") == label]
        return matches[0] if len(matches) == 1 else None

    if (one("category of scheme") or "").casefold() != expected_category:
        raise ValueError("ITI_CATEGORY")
    benchmark = BENCHMARK_NAMES[(one("benchmark") or "").upper()]
    nav_headings = [text.removeprefix("NAV as on ") for text in document.headings["h2"] if text.startswith("NAV as on ")]
    if len(nav_headings) != 1:
        raise ValueError("ITI_NAV_DATE")
    nav_day = datetime.strptime(nav_headings[0], "%B %d, %Y").date()
    if not 0 <= (period - nav_day).days <= 7:
        raise ValueError("ITI_NAV_DATE")
    direct = []
    plan_header = ["", "Regular Plan (in Rs.)", "Direct Plan (in Rs.)"]
    for prior, row in zip(document.nav_rows, document.nav_rows[1:]):
        if prior == plan_header and len(row) == 3 and row[0].casefold().rstrip(":") == "growth":
            direct.append(row[2])
    if len(direct) != 1 or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,8})?", direct[0]) or Decimal(direct[0]) <= 0:
        raise ValueError("ITI_DIRECT_GROWTH_NAV")
    inception = _day(one("inception date (date of allotment)") or "")
    if not date(1990, 1, 1) <= inception <= nav_day:
        raise ValueError("ITI_INCEPTION_DATE")
    manager_label = one("fund manager") or ""
    positions = re.findall(r"((?:Mr|Ms|Mrs)\. [A-Za-z][A-Za-z .'-]{1,70}?)\s*\(Since ([0-9][A-Za-z0-9 -]{2,25})\)", manager_label, re.I)
    managers = []
    for manager, stamp in positions:
        try:
            since = _day(stamp)
            if inception <= since <= period:
                managers.append({"name": manager, "since": since.isoformat()})
        except ValueError:
            continue
    if not 1 <= len(managers) <= 6 or len({m["name"] for m in managers}) != len(managers):
        managers = []
    aum = one("aum (in rs. cr)")
    if aum and re.fullmatch(r"(?:[0-9]{1,9}|[0-9]{1,3}(?:,[0-9]{3}){1,2})(?:\.[0-9]{1,4})?", aum):
        aum = float(aum.replace(",", ""))
    else:
        aum = None
    concentration = {}
    for count in (5, 10):
        weight = one(f"% of top {count} holdings")
        if weight and re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,4})? ?%", weight) and float(weight.rstrip("%")) <= 100:
            concentration[f"top_{count}_weight_percent"] = float(weight.rstrip("%"))
    if concentration.get("top_5_weight_percent", 0) > concentration.get("top_10_weight_percent", 100):
        concentration = {}
    return {"scheme_name": name, "category": category, "portfolio_date": period.isoformat(),
            "nav_date": nav_day.isoformat(), "nav": direct[0], "benchmark": benchmark,
            "inception_date": inception.isoformat(), "fund_managers": managers,
            "aum_cr_all_plans": aum, "publisher_reported_concentration": concentration,
            "riskometer": None, "benchmark_riskometer": None,
            "base_expense_percent": None, "ter_percent": None,
            "source_url": url, "source_sha256": sha256(raw).hexdigest(), "methodology": VERSION}


def fetch(url, today):
    if url != CATALOG:
        location(url, today)
    deadline = time.monotonic() + 25
    with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
        if url == CATALOG:
            method, body, accept = "POST", {"year": ""}, "application/json"
        else:
            method, body, accept = "GET", None, "text/html"
        with client.stream(method, url, json=body, headers={"Accept": accept, "User-Agent": "ATLAS-Research/2.0"}) as response:
            response.raise_for_status()
            result = bytearray()
            for part in response.iter_bytes():
                if time.monotonic() > deadline or len(result) + len(part) > MAX_BYTES:
                    raise ValueError("ITI_DOWNLOAD_LIMIT")
                result.extend(part)
    return bytes(result)


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS iti_amc_factsheet_attempts (
        url TEXT PRIMARY KEY, attempted_at REAL NOT NULL, status TEXT NOT NULL,
        lease_token TEXT NOT NULL, payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS iti_amc_factsheet_cooldown (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), until REAL NOT NULL)""")


def _recent(row, now, hours):
    return row and 0 <= now - row["attempted_at"] <= hours * 3600 and row["status"] == "AVAILABLE"


def refresh(instant, *, connect, loader=fetch):
    """One official publisher request per due pass, with a durable publisher hold."""
    today = instant.astimezone(IST).date()
    now = instant.timestamp()
    with nav_catalog._LOCK, closing(connect()) as db, db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        hold = db.execute("SELECT until FROM iti_amc_factsheet_cooldown WHERE singleton=1").fetchone()
        if hold and hold[0] > now:
            return False
        records = {row["url"]: row for row in db.execute("SELECT * FROM iti_amc_factsheet_attempts")}
        catalog = records.get(CATALOG)
        if not catalog or catalog["attempted_at"] <= now - 86400:
            url, transform = CATALOG, catalog_link
        elif _recent(catalog, now, 24):
            url = json.loads(catalog["payload"])
            if not _recent(records.get(url), now, 24):
                if url in records and records[url]["attempted_at"] > now - 21600:
                    return False
                transform = lambda raw, day: scheme_links(raw, url, day)
            else:
                links = json.loads(records[url]["payload"])
                due = [source for source in links.values() if source not in records or records[source]["attempted_at"] <= now - 86400]
                if not due:
                    return bool(links)
                url = min(due, key=lambda source: records[source]["attempted_at"] if source in records else 0)
                transform = lambda raw, day: parse(raw, url, day)
        else:
            return False
        token = uuid4().hex
        db.execute("INSERT OR REPLACE INTO iti_amc_factsheet_attempts VALUES(?,?,'RUNNING',?,NULL)", (url, now, token))
        db.execute("INSERT OR REPLACE INTO iti_amc_factsheet_cooldown VALUES(1,?)", (now + 900,))
    status, result, blocked = "AVAILABLE", None, now + 900
    try:
        result = transform(loader(url, today), today)
        if not result:
            raise ValueError("ITI_NO_SUPPORTED_DOCUMENTS")
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        status = {401: "ACCESS_DENIED", 403: "ACCESS_DENIED", 429: "RATE_LIMITED"}.get(
            code, "PUBLISHER_UNAVAILABLE" if 500 <= code <= 599 else "HTTP_REJECTED")
        if status != "HTTP_REJECTED" or error.response.is_redirect:
            blocked = now + 21600
        hint = error.response.headers.get("Retry-After", "")
        try:
            if re.fullmatch(r"[0-9]{1,12}", hint):
                blocked = max(blocked, now + int(hint))
            else:
                until = parsedate_to_datetime(hint)
                if until.tzinfo is not None:
                    blocked = max(blocked, until.timestamp())
        except (TypeError, ValueError, OverflowError):
            pass
    except (OSError, httpx.RequestError):
        status, blocked = "TRANSPORT_UNAVAILABLE", now + 21600
    except (ValueError, TypeError, KeyError, AttributeError, InvalidOperation):
        status = "RESPONSE_SCHEMA_OR_SCOPE_INVALID"
    with nav_catalog._LOCK, closing(connect()) as db, db:
        changed = db.execute("""UPDATE iti_amc_factsheet_attempts SET status=?,payload=?
            WHERE url=? AND lease_token=? AND status='RUNNING'""",
            (status, json.dumps(result, allow_nan=False) if status == "AVAILABLE" else None, url, token)).rowcount
        if changed:
            db.execute("UPDATE iti_amc_factsheet_cooldown SET until=MAX(until,?) WHERE singleton=1", (blocked,))
            db.execute("DELETE FROM iti_amc_factsheet_attempts WHERE attempted_at < ?", (now - 90 * 86400,))
    return bool(changed and status == "AVAILABLE")


def cached(instant, connect):
    now = instant.timestamp()
    today = instant.astimezone(IST).date()
    try:
        with nav_catalog._LOCK, closing(connect()) as db:
            _table(db)
            rows = {row["url"]: row for row in db.execute("SELECT * FROM iti_amc_factsheet_attempts WHERE attempted_at BETWEEN ? AND ?", (now - 48 * 3600, now))}
        catalog = rows.get(CATALOG)
        if not _recent(catalog, now, 48):
            return {}
        index = json.loads(catalog["payload"])
        current = rows.get(index)
        if not _recent(current, now, 48):
            return {}
        sources = json.loads(current["payload"])
        results = {}
        for key, url in sources.items():
            row = rows.get(url)
            if _recent(row, now, 48):
                evidence = json.loads(row["payload"])
                period, slug = location(url, today)
                if (slug == key and evidence.get("source_url") == url and evidence.get("methodology") == VERSION
                        and evidence.get("portfolio_date") == period.isoformat()
                        and (evidence.get("scheme_name"), evidence.get("category")) == SCHEMES[key][:2]):
                    results[evidence["scheme_name"]] = (evidence, datetime.fromtimestamp(row["attempted_at"], instant.tzinfo).isoformat())
        return results
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error):
        return {}
