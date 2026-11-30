"""Local persistent, rate-limited delivery of strict *watch-only* research.

The adapter must use an authorized TradingView connection and implement an
idempotent ensure-symbol operation, not an unconditional add. No provider
credentials, private portfolio information or trading operations enter this queue.
"""
import calendar
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from time import monotonic

WATCHLIST = "TV-Suggestion"
MIN_INTERVAL = 60
MAX_ATTEMPTS = 5


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Invalid session date")
    return date.fromisoformat(value)


def section_name(day):
    suffix = "th" if 11 <= day.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day.day % 10, "th")
    return f"{day.day}{suffix} {calendar.month_name[day.month]} {day.year}"


def strict_symbols(report, today, expected_session):
    """Mirror existing strict export gates, plus require the expected session."""
    session = _date(expected_session)
    if not 1 <= (today - session).days <= 4:
        raise ValueError("Research is not current")
    if (not isinstance(report, dict) or report.get("status") != "JOINT_SCREEN_MATCHES"
            or report.get("qualification_eligible") is not False):
        raise ValueError("Only strict research watches are supported")
    count, rows = report.get("matched_count"), report.get("items")
    if type(count) is not int or count < 1 or not isinstance(rows, list) or len(rows) != min(count, 10):
        raise ValueError("Invalid ranked sample")
    companies, symbols = set(), []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid row")
        proof = row.get("strict_fip_evidence")
        governance = row.get("governance_review")
        venue = row.get("company_venue_context")
        isin, exchange, symbol = row.get("isin"), row.get("exchange"), row.get("symbol")
        if (type(row.get("id")) is not int or row["id"] < 1
                or not isinstance(isin, str) or not re.fullmatch(r"INE[A-Z0-9]{9}", isin)
                or exchange not in ("NSE", "BSE") or not isinstance(symbol, str)
                or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,49}", symbol)
                or row.get("status") != "SCREEN_MATCH_ONLY"
                or row.get("adjustment_status") != "ADJUSTED" or row.get("as_of") != expected_session
                or not isinstance(proof, dict) or proof.get("status") != "FIP_PRICE_MATCH"
                or proof.get("adjustment_status") != "ADJUSTED"
                or proof.get("calendar_status") != "STORED_SESSIONS_MATCHED"
                or proof.get("as_of") != expected_session
                or not isinstance(governance, dict) or governance.get("findings") != []
                or not isinstance(venue, dict) or venue.get("review_findings") != []):
            raise ValueError("Strict watch evidence missing")
        target = exchange + ":" + symbol
        if isin in companies or target in symbols:
            raise ValueError("Duplicate issuer or symbol")
        companies.add(isin)
        symbols.append(target)
    return symbols


class Queue:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Only public symbols and delivery state, never authentication material.
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS batch(
                    day TEXT PRIMARY KEY, session TEXT NOT NULL, section TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS item(
                    day TEXT NOT NULL, rank INTEGER NOT NULL, symbol TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'PENDING', attempts INTEGER NOT NULL DEFAULT 0,
                    due REAL NOT NULL DEFAULT 0, PRIMARY KEY(day, rank), UNIQUE(day, symbol));
                CREATE TABLE IF NOT EXISTS throttle(id INTEGER PRIMARY KEY CHECK(id=1), due REAL NOT NULL);
                INSERT OR IGNORE INTO throttle VALUES(1,0);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=2)
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, report, today, expected_session):
        symbols = strict_symbols(report, today, expected_session)
        day = today.isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT session FROM batch WHERE day=?", (day,)).fetchone()
            if prior:
                existing = [r[0] for r in db.execute("SELECT symbol FROM item WHERE day=? ORDER BY rank", (day,))]
                if prior[0] != expected_session or existing != symbols:
                    raise ValueError("Daily snapshot is immutable; no silent replacement")
                return len(existing)
            db.execute("INSERT INTO batch VALUES(?,?,?)", (day, expected_session, section_name(today)))
            db.executemany("INSERT INTO item(day,rank,symbol) VALUES(?,?,?)",
                           [(day, rank, symbol) for rank, symbol in enumerate(symbols, 1)])
        return len(symbols)

    def status(self):
        with self.connect() as db:
            return [{"day": r[0], "rank": r[1], "symbol": r[2], "state": r[3],
                     "attempts": r[4], "next_attempt_epoch": r[5]}
                    for r in db.execute("SELECT day,rank,symbol,state,attempts,due FROM item ORDER BY day DESC,rank")]

    def step(self, adapter, now, today, expected_session, elapsed_clock=monotonic):
        """At most one call; persist throttle before I/O; no stale watch publication.

        Adapter response: {'status': 'PRESENT'|'RATE_LIMITED'|'RETRY'|'DENIED',
        'retry_after_seconds': optional positive number}. PRESENT must mean the
        exact symbol was verified in the exact section. Adapter must be bounded
        and idempotent because a crash can occur after a remote success.
        """
        if adapter is None:
            return "ADAPTER_NOT_CONFIGURED"
        if not 1 <= (today - _date(expected_session)).days <= 4:
            return "SESSION_NOT_CURRENT"
        day = today.isoformat()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # Old pending selections never spill into a later dated section.
            db.execute("UPDATE item SET state='EXPIRED' WHERE day<>? AND state IN ('PENDING','IN_FLIGHT')", (day,))
            batch = db.execute("SELECT section,session FROM batch WHERE day=?", (day,)).fetchone()
            if not batch or batch[1] != expected_session:
                return "NO_CURRENT_BATCH"
            if db.execute("SELECT due FROM throttle WHERE id=1").fetchone()[0] > now:
                return "THROTTLED"
            row = db.execute("SELECT rank,symbol,attempts FROM item WHERE day=? AND state IN ('PENDING','IN_FLIGHT') AND due<=? ORDER BY rank LIMIT 1", (day, now)).fetchone()
            if not row:
                return "NO_DUE_WORK"
            rank, symbol, attempts = row
            if attempts >= MAX_ATTEMPTS:
                db.execute("UPDATE item SET state='FAILED' WHERE day=? AND rank=?", (day, rank))
                return "ATTEMPTS_EXHAUSTED"
            attempts += 1
            # 5-minute crash recovery lease; global throttle prevents overlap.
            db.execute("UPDATE throttle SET due=? WHERE id=1", (now + 300,))
            db.execute("UPDATE item SET state='IN_FLIGHT',attempts=?,due=? WHERE day=? AND rank=?",
                       (attempts, now + 300, day, rank))
        started = elapsed_clock()
        try:
            result = adapter(WATCHLIST, batch[0], symbol)
            status = result.get("status")
            if status not in ("PRESENT", "RATE_LIMITED", "RETRY", "DENIED"):
                status = "RETRY"
            retry = result.get("retry_after_seconds", 0)
            if type(retry) not in (int, float) or not 0 <= retry <= 86400:
                retry = 86400
        except Exception:
            status, retry = "RETRY", 0
        # Measure cooldown from completion, not request start.
        finished = now + max(0, elapsed_clock() - started)
        delay = max(MIN_INTERVAL, retry)
        if status in ("RATE_LIMITED", "RETRY"):
            delay = max(delay, min(3600, 300 * 2 ** (attempts - 1)))
        elif status == "DENIED":
            delay = max(delay, 3600)
        state = ("DELIVERED" if status == "PRESENT" else "BLOCKED" if status == "DENIED"
                 else "FAILED" if attempts >= MAX_ATTEMPTS else "PENDING")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            updated = db.execute("UPDATE item SET state=?,due=? WHERE day=? AND rank=? AND state='IN_FLIGHT' AND attempts=?",
                                 (state, finished + delay, day, rank, attempts)).rowcount
            if updated:
                db.execute("UPDATE throttle SET due=? WHERE id=1", (finished + delay,))
                # Authorization rejection pauses all outstanding work in the batch.
                if status == "DENIED":
                    db.execute("UPDATE item SET state='BLOCKED' WHERE day=? AND state='PENDING'", (day,))
        return status
