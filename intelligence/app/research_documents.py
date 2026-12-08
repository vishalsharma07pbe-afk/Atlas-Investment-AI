"""Durable work and provenance for allowlisted public document discovery."""
from contextlib import closing
from datetime import timedelta
from email.utils import parsedate_to_datetime
import json
import re
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


PACE = timedelta(hours=6)
GLOBAL_SPACING = timedelta(minutes=1)
RETENTION = timedelta(days=30)
LEASE = timedelta(minutes=5)
PUBLISHER_DENIALS = (401, 403, 429, 503)


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS public_research_documents(
        url TEXT PRIMARY KEY, publisher TEXT NOT NULL, last_seen REAL NOT NULL,
        due REAL NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        token TEXT, lease REAL, receipt TEXT, reason TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS public_research_document_targets(
        identity TEXT NOT NULL, url TEXT NOT NULL, last_seen REAL NOT NULL,
        PRIMARY KEY(identity,url))""")
    db.execute("""CREATE TABLE IF NOT EXISTS public_research_document_versions(
        url TEXT NOT NULL, sha256 TEXT NOT NULL, first_seen REAL NOT NULL,
        PRIMARY KEY(url,sha256))""")
    db.execute("""CREATE TABLE IF NOT EXISTS public_research_document_cooldown(
        publisher TEXT PRIMARY KEY, until_at REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS public_research_plans(
        identity TEXT NOT NULL, objective TEXT NOT NULL, last_seen REAL NOT NULL,
        attempted REAL, due REAL NOT NULL, lease REAL, token TEXT,
        status TEXT NOT NULL, links TEXT NOT NULL DEFAULT '[]',
        PRIMARY KEY(identity,objective))""")
    db.execute("""CREATE TABLE IF NOT EXISTS public_research_search_rotation(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")


def _search_lead(db, due):
    """Bound current-watch priority while retaining broad evidence progress.

    Lower ranks are current watches/corrections; rank >=2 is background.
    Count a model search claim, not each objective in the same scheme batch.
    The rotation is durable and inside the existing lease transaction.
    """
    priority = [row for row in due if row[1] < 2]
    broad = [row for row in due if row[1] >= 2]
    saved = db.execute("SELECT priority_streak FROM public_research_search_rotation WHERE singleton=1").fetchone()
    streak = saved[0] if saved else 0
    pool = priority if priority and (not broad or streak < 2) else broad
    # Within the priority lane retain oldest-first progress, then rank.
    chosen = min(pool)
    db.execute("INSERT OR REPLACE INTO public_research_search_rotation VALUES(1,?)",
               (min(2, streak+1) if chosen[1] < 2 else 0,))
    return chosen


def _publisher(url):
    host = urlsplit(url).hostname
    if host.endswith((".nseindia.in", ".nseindia.com")) or host in ("nseindia.in", "nseindia.com"):
        return "nseindia"
    return host.removeprefix("www.").removeprefix("portal.").removeprefix("archives.")


def remember(connect, identities, urls, instant):
    with closing(connect()) as db, db:
        _table(db)
        _remember(db, identities, urls, instant)


def _remember(db, identities, urls, instant):
    stamp = instant.timestamp()
    cutoff = (instant - RETENTION).timestamp()
    db.executemany("""INSERT INTO public_research_documents
            (url,publisher,last_seen,due,status) VALUES (?,?,?,?,'PENDING')
            ON CONFLICT(url) DO UPDATE SET last_seen=max(last_seen,excluded.last_seen)""",
        ((url, _publisher(url), stamp, stamp) for url in urls))
    db.executemany("""INSERT INTO public_research_document_targets VALUES (?,?,?)
            ON CONFLICT(identity,url) DO UPDATE SET last_seen=max(last_seen,excluded.last_seen)""",
        ((identity, url, stamp) for identity in identities for url in urls))
    db.execute("DELETE FROM public_research_document_targets WHERE last_seen<?", (cutoff,))
    db.execute("DELETE FROM public_research_documents WHERE last_seen<? AND coalesce(lease,0)<=?", (cutoff, stamp))
    db.execute("DELETE FROM public_research_document_versions WHERE first_seen<?", (cutoff,))
    db.execute("DELETE FROM public_research_document_cooldown WHERE until_at<=?", (stamp,))


def _candidates(db, identities, instant, *, limit=120):
    if not identities:
        return ()
    if len(identities)>900:
        # Keep the queue portable across SQLite builds with a 999-variable
        # limit while preserving every saved public identity.
        db.execute("CREATE TEMP TABLE IF NOT EXISTS active_research_identities(identity TEXT PRIMARY KEY)")
        db.execute("DELETE FROM active_research_identities")
        db.executemany("INSERT OR IGNORE INTO active_research_identities VALUES (?)",((identity,) for identity in identities))
        target="EXISTS (SELECT 1 FROM public_research_document_targets t JOIN active_research_identities a ON a.identity=t.identity WHERE t.url=d.url AND t.last_seen>=?)"
        args=((instant - RETENTION).timestamp(),)
    else:
        params = ",".join("?" for _ in identities)
        target=f"EXISTS (SELECT 1 FROM public_research_document_targets t WHERE t.url=d.url AND t.identity IN ({params}) AND t.last_seen>=?)"
        args=(*identities,(instant - RETENTION).timestamp())
    bounded = " LIMIT 120" if limit == 120 else ""
    return db.execute(f"""SELECT d.url,d.publisher,d.status,d.due,coalesce(d.lease,0),
        d.receipt,d.attempts,coalesce(c.until_at,0),d.reason
        FROM public_research_documents d
        LEFT JOIN public_research_document_cooldown c ON c.publisher=d.publisher
        WHERE {target}
        ORDER BY d.due,d.rowid{bounded}""", args)


def claim(connect, identities, instant, permitted):
    stamp = instant.timestamp()
    with closing(connect()) as db, db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        paced = db.execute("SELECT until_at FROM public_research_document_cooldown WHERE publisher='*'").fetchone()
        if paced and paced[0] > stamp:
            return None
        # The display view is bounded, but a work claim must walk past older
        # denied or cooling leads so they cannot starve later permitted URLs.
        for url, publisher, _, due, lease, receipt, attempts, blocked, _ in _candidates(db, identities, instant, limit=None):
            if max(due, lease, blocked) > stamp or not permitted(url):
                continue
            token = uuid4().hex
            db.execute("UPDATE public_research_documents SET status='RUNNING',token=?,lease=? WHERE url=?",
                       (token, (instant + LEASE).timestamp(), url))
            # A lost worker may be resumed after its lease. Successful and failed
            # network attempts both consume the existing six-hour work slot.
            db.execute("INSERT OR REPLACE INTO public_research_document_cooldown VALUES ('*',?)",
                       ((instant + LEASE).timestamp(),))
            return url, publisher, token, attempts, json.loads(receipt) if receipt else None
    return None


def retry(error, instant, attempts):
    wait = timedelta(hours=min(6 * 2 ** min(attempts, 4), 72))
    if not isinstance(error, httpx.HTTPStatusError):
        return instant + wait, "RETRIEVAL_FAILED", None
    code = error.response.status_code
    if code not in PUBLISHER_DENIALS:
        return instant + wait, "HTTP_" + str(code), None
    deadline = instant + max(wait, PACE)
    hint = error.response.headers.get("Retry-After", "")
    try:
        parsed = (instant + timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}", hint)
                  else parsedate_to_datetime(hint))
        if parsed.tzinfo is not None:
            deadline = max(deadline, parsed)
    except (ValueError, TypeError, OverflowError):
        pass
    return deadline, "HTTP_" + str(code), deadline


def finish(connect, work, instant, receipt, error=None):
    url, publisher, token, attempts, previous = work
    status = "RETRIEVED" if receipt else "RETRY_PENDING"
    due, reason, blocked = (instant + timedelta(days=1), None, None) if receipt else retry(error, instant, attempts)
    if receipt and previous and previous["sha256"] != receipt["sha256"]:
        receipt = dict(receipt, supersedes_sha256=previous["sha256"])
    with closing(connect()) as db, db:
        changed = db.execute("""UPDATE public_research_documents SET status=?,due=?,
            attempts=?,token=NULL,lease=NULL,receipt=coalesce(?,receipt),reason=?
            WHERE url=? AND token=? AND lease>?""", (status, due.timestamp(), 0 if receipt else attempts+1,
            json.dumps(receipt, allow_nan=False) if receipt else None, reason, url, token, instant.timestamp())).rowcount
        if not changed:
            return False
        db.execute("INSERT OR REPLACE INTO public_research_document_cooldown VALUES ('*',?)",
                   ((instant + GLOBAL_SPACING).timestamp(),))
        db.execute("""INSERT INTO public_research_document_cooldown VALUES (?,?) ON CONFLICT(publisher)
            DO UPDATE SET until_at=max(until_at,excluded.until_at)""",
            (publisher, (instant + PACE).timestamp()))
        if blocked:
            db.execute("""INSERT INTO public_research_document_cooldown VALUES (?,?) ON CONFLICT(publisher)
                DO UPDATE SET until_at=max(until_at,excluded.until_at)""", (publisher, blocked.timestamp()))
        if receipt:
            db.execute("INSERT OR IGNORE INTO public_research_document_versions VALUES (?,?,?)",
                       (url, receipt["sha256"], instant.timestamp()))
        return True


def defer(connect, work, instant, delay):
    with closing(connect()) as db, db:
        if db.execute("""UPDATE public_research_documents SET status='PENDING',due=?,token=NULL,lease=NULL
                         WHERE url=? AND token=? AND lease>?""",
                      ((instant+delay).timestamp(),work[0],work[2],instant.timestamp())).rowcount:
            db.execute("DELETE FROM public_research_document_cooldown WHERE publisher='*'")


def current(connect, identities, instant, *, limit=120):
    with closing(connect()) as db:
        _table(db)
        return list(_candidates(db, identities, instant, limit=limit))


def pending_identities(connect, instant):
    with closing(connect()) as db:
        _table(db)
        return [row[0] for row in db.execute("""SELECT DISTINCT t.identity FROM public_research_document_targets t
            JOIN public_research_documents d ON d.url=t.url
            WHERE t.last_seen>=? AND d.status IN ('PENDING','RETRY_PENDING','RUNNING')
            ORDER BY t.identity""", ((instant-RETENTION).timestamp(),))]


def document_identities(connect, instant):
    with closing(connect()) as db:
        _table(db)
        return [row[0] for row in db.execute("""SELECT DISTINCT identity FROM public_research_document_targets
            WHERE last_seen>=? ORDER BY identity""", ((instant-RETENTION).timestamp(),))]


def targets_for_url(connect, url, instant):
    with closing(connect()) as db:
        _table(db)
        return [row[0] for row in db.execute("""SELECT identity FROM public_research_document_targets
            WHERE url=? AND last_seen>=? ORDER BY identity""", (url,(instant-RETENTION).timestamp()))]


def claim_search(connect, targets, instant):
    """Claim a single dated search independently of changes in the watchlist."""
    stamp = instant.timestamp()
    with closing(connect()) as db, db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        db.executemany("""INSERT INTO public_research_plans(identity,objective,last_seen,due,status)
            VALUES (?,?,?,?,'PENDING') ON CONFLICT(identity,objective)
            DO UPDATE SET last_seen=max(last_seen,excluded.last_seen)""",
            ((identity, objective, stamp, stamp) for identity, objective in targets))
        db.execute("DELETE FROM public_research_plans WHERE last_seen<? AND coalesce(lease,0)<=?",
                   ((instant-RETENTION).timestamp(),stamp))
        if db.execute("SELECT 1 FROM public_research_plans WHERE lease>? LIMIT 1",(stamp,)).fetchone():
            return None
        due = [(attempted, targets[identity, objective], identity, objective)
               for identity, objective, attempted in db.execute("""SELECT identity,objective,coalesce(attempted,0)
                   FROM public_research_plans WHERE due<=?""", (stamp,)) if (identity, objective) in targets]
        if not due:
            return None
        _, _, identity, objective = _search_lead(db, due)
        token=uuid4().hex
        db.execute("""UPDATE public_research_plans SET status='RUNNING',attempted=?,lease=?,token=?
            WHERE identity=? AND objective=?""",(stamp,(instant+LEASE).timestamp(),token,identity,objective))
    return identity,objective,token


def claim_search_batch(connect, targets, instant, maximum=3):
    """Atomically claim scheme objectives for one exact public identity.

    Issuer filing objectives stay separate: their typed annual/quarterly
    extractor must receive one unambiguous objective for each cited URL.
    Different schemes never share an un-attributed model search result.
    """
    if not 1 <= maximum <= 3:
        raise ValueError("SEARCH_BATCH_SIZE")
    stamp = instant.timestamp()
    with closing(connect()) as db, db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        db.executemany("""INSERT INTO public_research_plans(identity,objective,last_seen,due,status)
            VALUES (?,?,?,?,'PENDING') ON CONFLICT(identity,objective)
            DO UPDATE SET last_seen=max(last_seen,excluded.last_seen)""",
            ((identity, objective, stamp, stamp) for identity, objective in targets))
        db.execute("DELETE FROM public_research_plans WHERE last_seen<? AND coalesce(lease,0)<=?",
                   ((instant-RETENTION).timestamp(), stamp))
        if db.execute("SELECT 1 FROM public_research_plans WHERE lease>? LIMIT 1", (stamp,)).fetchone():
            return []
        due = [(attempted, targets[identity, objective], identity, objective)
               for identity, objective, attempted in db.execute("""SELECT identity,objective,coalesce(attempted,0)
                   FROM public_research_plans WHERE due<=?""", (stamp,)) if (identity, objective) in targets]
        if not due:
            return []
        _, _, identity, lead_objective = _search_lead(db, due)
        selected = sorted(row for row in due if row[2] == identity and
                          (lead_objective.startswith("SCHEME_") and row[3].startswith("SCHEME_")
                           or row[3] == lead_objective))[:maximum]
        work = []
        for _, _, _, objective in selected:
            token = uuid4().hex
            db.execute("""UPDATE public_research_plans SET status='RUNNING',attempted=?,lease=?,token=?
                WHERE identity=? AND objective=?""", (stamp, (instant+LEASE).timestamp(), token, identity, objective))
            work.append((identity, objective, token))
        return work


def finish_search(connect, work, instant, status, urls, approved_urls=()):
    delay = (timedelta(hours=1) if status == "BUDGET_DEFERRED" else
             timedelta(days=1) if status in ("LEADS_FOUND", "NO_OFFICIAL_CITATIONS") else PACE)
    with closing(connect()) as db, db:
        changed = db.execute("""UPDATE public_research_plans SET status=?,links=?,due=?,lease=NULL,token=NULL
            WHERE identity=? AND objective=? AND token=? AND lease>?""",
            (status,json.dumps(urls),(instant+delay).timestamp(),*work,instant.timestamp())).rowcount
        if changed and approved_urls:
            _remember(db, (work[0],), approved_urls, instant)
        return bool(changed)


def search_status(connect, targets, instant):
    if not targets:
        return []
    with closing(connect()) as db:
        _table(db)
        rows = db.execute("""SELECT identity,objective,status,links,attempted,due FROM public_research_plans
            WHERE last_seen>=? ORDER BY identity,objective""", ((instant-RETENTION).timestamp(),))
        return [row for row in rows if (row[0], row[1]) in targets]
