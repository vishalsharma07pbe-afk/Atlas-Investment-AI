"""Persistent bounded scheduler ledger for existing research functions.

One active claim per processing group. A finite lease recovers interrupted
attempts; this is a local coordinator, not a distributed exactly-
once execution guarantee. Existing provider-specific claims remain authoritative.
No private identities, inputs, results, or raw exception messages are stored.
"""
from contextlib import closing,contextmanager
from pathlib import Path
import os,stat
from datetime import datetime, timezone
from uuid import uuid4
import json
from math import isfinite

LEASE_SECONDS=1800
POLL_SECONDS=5
RECOVERY_TTL_SECONDS=1800
RECOVERY_PRIORITY_WINDOW_SECONDS=120
AUXILIARY=("PORTFOLIO_REVIEW","INSTITUTIONAL_FLOWS","WATCH_OUTCOMES",
           "COMPANY_EVIDENCE","COMPANY_NEWS","STRATEGY_REPLAY","AI_REVIEW")


def definitions(sections):
    return {"CALENDAR_CONTEXT":-10,"PORTFOLIO_REVIEW":0, **{"SECTION:"+s:10+i for i,s in enumerate(sections)},
            "INSTITUTIONAL_FLOWS":30,"WATCH_OUTCOMES":31,"COMPANY_EVIDENCE":32,
            "COMPANY_NEWS":33,"STRATEGY_REPLAY":34,"FUND_DISCLOSURES":35,"FUND_PORTFOLIOS":36,"FUND_COMPANY_EVIDENCE":37,"DEAL_REPORTS":38,"GLOBAL_FX":39,"AI_REVIEW":40,"GLOBAL_OIL":41,"GLOBAL_YIELDS":42,
            "GLOBAL_SP500":43,"GLOBAL_DJIA":44,"GLOBAL_NASDAQCOM":45,"GLOBAL_NIKKEI225":46,"GLOBAL_GOLD":47,"GLOBAL_SILVER":48,
            "RELEASE_FED":49,"RELEASE_ECB":50,"RELEASE_BLS_CPI":51,"RELEASE_BLS_PPI":52,"RELEASE_BLS_JOBS":53,"ECONOMIC_CALENDAR":54,"MARKET_REGIME":55,"PUBLIC_RESEARCH_ALERTS":56,"AMFI_EQUITY_CAP":57,"NSE_SURVEILLANCE":58,"NSE_PLEDGE_FILINGS":59,"NSE_FINANCIAL_FILINGS":60,"SECTOR_BENCHMARKS":61,"FUND_WATCH_OUTCOMES":62,"FUND_AI_REVIEW":63,"OFFICIAL_TRI_DOWNLOAD":64,"OFFICIAL_AMC_FACTSHEETS":65,"FORWARD_EARNINGS_BASELINE":66,"OFFICIAL_AMFI_TER":67,"INVESTMENT_ANALYST_AI":68,"INVESTMENT_ANALYST_SOURCES":69,"MULTI_STRATEGY_PUBLICATION":70,"NSE_FINAL_CLOSE":71,"OFFICIAL_CORPORATE_ACTIONS":72,"TRUSTED_PUBLISHER_RECOVERY":73}


CORE_JOBS=frozenset(("CALENDAR_CONTEXT","SECTION:NSE","SECTION:BSE","SECTION:LARGE_CAP",
    "SECTION:MID_CAP","SECTION:SMALL_CAP","COMPANY_EVIDENCE","FUND_COMPANY_EVIDENCE",
    "FUND_DISCLOSURES","FUND_PORTFOLIOS","OFFICIAL_AMFI_TER","OFFICIAL_TRI_DOWNLOAD",
    "OFFICIAL_AMC_FACTSHEETS","NSE_FINANCIAL_FILINGS","NSE_PLEDGE_FILINGS","STRATEGY_REPLAY","FORWARD_EARNINGS_BASELINE",
    "INVESTMENT_ANALYST_AI","INVESTMENT_ANALYST_SOURCES","MULTI_STRATEGY_PUBLICATION","NSE_FINAL_CLOSE",
    "OFFICIAL_CORPORATE_ACTIONS","TRUSTED_PUBLISHER_RECOVERY"))

def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS research_job_state(
        job TEXT PRIMARY KEY, priority INTEGER NOT NULL, status TEXT NOT NULL,
        next_due REAL NOT NULL, attempted_at REAL, finished_at REAL,
        last_completed_at REAL, lease_until REAL, claim_id TEXT,
        failures INTEGER NOT NULL DEFAULT 0, interrupted INTEGER NOT NULL DEFAULT 0,
        error_code TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS research_job_rotation(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),core_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS research_recovery_demand(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), observed_at REAL NOT NULL,payload TEXT NOT NULL)""")


LOCAL_SCANS = frozenset(("SECTION:NSE", "SECTION:BSE"))
PRIVATE_REVIEW = frozenset(("PORTFOLIO_REVIEW",))
AI_WORK = frozenset(("AI_REVIEW", "FUND_AI_REVIEW", "INVESTMENT_ANALYST_AI",
                     "INVESTMENT_ANALYST_SOURCES"))


def _group(job):
    return ("LOCAL_SCANS" if job in LOCAL_SCANS else
            "PRIVATE_REVIEW" if job in PRIVATE_REVIEW else
            "AI_WORK" if job in AI_WORK else "RESEARCH")


def record_recovery(connect,jobs,lifecycle,instant):
    """Worker-only aggregate demand; no identities or private/provider payloads."""
    demand={}
    if lifecycle.get("status")=="CURRENT_REVIEW":
        for row in lifecycle.get("recovery",[]):
            if not isinstance(row,dict):continue
            job=row.get("job");count=row.get("affected_candidates")
            if (isinstance(job,str) and job in CORE_JOBS and job in jobs
                and type(count) is int and 0<count<=500):
                demand[job]=max(demand.get(job,0),count)
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO research_recovery_demand VALUES(1,?,?)
            ON CONFLICT(singleton) DO UPDATE SET observed_at=excluded.observed_at,payload=excluded.payload
            WHERE excluded.observed_at>research_recovery_demand.observed_at""",
            (instant,json.dumps(demand,sort_keys=True,separators=(",",":"))))

def _recovery(db,instant):
    row=db.execute("SELECT observed_at,payload FROM research_recovery_demand WHERE singleton=1").fetchone()
    if not row or not 0<=instant-row[0]<RECOVERY_TTL_SECONDS:return {}
    try:
        raw=json.loads(row[1])
        return {k:v for k,v in raw.items() if k in CORE_JOBS and type(v) is int and 0<v<=500}
    except (TypeError,ValueError,AttributeError):return {}

def claim(connect, jobs, instant, group=None):
    # A local scan only reads stored prices. Keep provider and AI work serialized
    # under existing budgets while allowing a price scan to finish independently.
    if group not in (None, "LOCAL_SCANS", "PRIVATE_REVIEW", "AI_WORK", "RESEARCH"):
        raise ValueError("INVALID_JOB_GROUP")
    if group is not None:
        jobs = {j: priority for j, priority in jobs.items() if _group(j)==group}
    if not jobs:
        return None
    with closing(connect()) as db, db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        for job,priority in jobs.items():
            db.execute("""INSERT INTO research_job_state(job,priority,status,next_due)
                VALUES(?,?,'PENDING',0) ON CONFLICT(job) DO UPDATE SET priority=excluded.priority""",(job,priority))
        db.execute("""UPDATE research_job_state SET status='INTERRUPTED',claim_id=NULL,lease_until=NULL,
            next_due=?,interrupted=interrupted+1,error_code='LEASE_EXPIRED'
            WHERE status='RUNNING' AND lease_until<=?""",(instant,instant))
        running = db.execute("SELECT job FROM research_job_state WHERE status='RUNNING'").fetchall()
        if any(group is None or _group(row["job"])==group for row in running):
            return None
        rows=db.execute("""SELECT job,next_due,status FROM research_job_state WHERE next_due<=?
                           ORDER BY next_due,priority,job""",(instant,)).fetchall()
        due=[r["job"] for r in rows if r["job"] in jobs]
        if not due:return None
        core=[j for j in due if j in CORE_JOBS]
        other=[j for j in due if j not in CORE_JOBS]
        rotation=db.execute("SELECT core_streak FROM research_job_rotation WHERE singleton=1").fetchone()
        streak=rotation[0] if rotation else 0
        # Alternate bounded core recovery with all other due work. Keep the
        # oldest-due order inside each lane, never shorten a job's cadence.
        lane=core if core and (not other or streak<2) else other
        job=lane[0]
        # Within a small window of the oldest due job, prefer an existing
        # authorized worker with more unresolved current public candidates.
        # Never change next_due, shorten cooldowns or displace the older lane.
        demand=_recovery(db,instant)
        indexed={r["job"]:r for r in rows}
        oldest=indexed[job]["next_due"]
        if (indexed[job]["status"] not in ("FAILED","INTERRUPTED","DISABLED_OR_NOT_AUTHORIZED")
                and (oldest==0 or instant-oldest<=RECOVERY_PRIORITY_WINDOW_SECONDS)):
            eligible=[j for j in lane if indexed[j]["next_due"]<=oldest+RECOVERY_PRIORITY_WINDOW_SECONDS
                and indexed[j]["status"] not in ("FAILED","INTERRUPTED","DISABLED_OR_NOT_AUTHORIZED")]
            if eligible:
                job=max(eligible,key=lambda j:demand.get(j,0))
        if group not in ("LOCAL_SCANS", "PRIVATE_REVIEW", "AI_WORK"):
            db.execute("INSERT OR REPLACE INTO research_job_rotation VALUES(1,?)",
                       (min(2,streak+1) if job in CORE_JOBS else 0,))
        token=uuid4().hex
        db.execute("""UPDATE research_job_state SET status='RUNNING',attempted_at=?,lease_until=?,
                      claim_id=?,error_code=NULL WHERE job=?""",(instant,instant+LEASE_SECONDS,token,job))
        return job,token


def finish(connect,job,token,instant,interval,status):
    if status not in ("PASS_COMPLETED","FAILED","WAITING_EVIDENCE","DISABLED_OR_NOT_AUTHORIZED"):
        raise ValueError("INVALID_JOB_STATUS")
    with closing(connect()) as db,db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT failures FROM research_job_state WHERE job=? AND status='RUNNING' AND claim_id=?",
                       (job,token)).fetchone()
        if row is None:
            return False
        failures=row["failures"]+1 if status=="FAILED" else 0
        # Failure never triggers a busy loop; cap backoff at the normal cadence.
        delay=min(interval,60*2**min(failures-1,8)) if failures else interval
        if status=="WAITING_EVIDENCE" and (job.startswith("GLOBAL_") or job.startswith("RELEASE_") or job=="ECONOMIC_CALENDAR"):
            delay=min(interval,900)
        elif status=="WAITING_EVIDENCE" and job in ("COMPANY_EVIDENCE","FUND_COMPANY_EVIDENCE","INVESTMENT_ANALYST_AI","INVESTMENT_ANALYST_SOURCES","STRATEGY_REPLAY","NSE_FINAL_CLOSE"):
            # A truthful no-evidence outcome must not inadvertently increase
            # the existing provider request budget.
            delay=interval
        elif status=="WAITING_EVIDENCE":
            # Semiannual AMFI publication can lag the period boundary. Avoid
            # minute-by-minute download retries while retaining waiting status.
            delay=min(interval,21600 if job=="AMFI_EQUITY_CAP" else 3600 if job in ("NSE_SURVEILLANCE","NSE_PLEDGE_FILINGS","NSE_FINANCIAL_FILINGS","OFFICIAL_TRI_DOWNLOAD","OFFICIAL_AMC_FACTSHEETS","OFFICIAL_AMFI_TER","FUND_DISCLOSURES","FUND_PORTFOLIOS") else 60)
        db.execute("""UPDATE research_job_state SET status=?,next_due=?,finished_at=?,
            last_completed_at=CASE WHEN ?='PASS_COMPLETED' THEN ? ELSE last_completed_at END,
            claim_id=NULL,lease_until=NULL,failures=?,error_code=?
            WHERE job=? AND claim_id=?""",
            (status,instant+delay,instant,status,instant,failures,
             "RESEARCH_JOB_FAILED" if status=="FAILED" else None,job,token))
        return True


@contextmanager
def local_scan_guard(database_path):
    """Serialize cooperating local scan processes on the same local volume.

    The kernel releases the lock when a process dies, unlike the durable
    SQLite claim. Never unlink the lock file: its inode is the shared guard.
    On unsupported platforms retain existing lease recovery without early
    reclamation. The managed deployment is Linux/macOS, not a distributed
    filesystem or a concurrent mixed-version deployment.
    """
    try:
        import fcntl
    except ImportError:
        yield None
        return
    path=Path(database_path).resolve()
    path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(str(path)+".local-scans.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC,0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):raise ValueError("INVALID_LOCAL_SCAN_LOCK")
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True
    finally:
        os.close(fd)


def recover_local_scan_claims(connect,instant):
    """Call only while exclusively holding local_scan_guard.

    No provider, AI or private job is accelerated. Preserve completed states,
    failure backoff, stored research payloads and ordinary lease checks.
    """
    with closing(connect()) as db,db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        return db.execute("""UPDATE research_job_state
            SET status='INTERRUPTED',claim_id=NULL,lease_until=NULL,
                next_due=?,interrupted=interrupted+1,error_code='LOCAL_SCAN_OWNER_EXITED'
            WHERE job IN ('SECTION:NSE','SECTION:BSE') AND status='RUNNING'
              AND attempted_at<=?""",(instant,instant)).rowcount


def request_action_rescan(connect,exchanges,instant):
    """Advance only successful local market scans, with a two-minute floor.
    Do not override failed-job backoff, running leases, or existing earlier due times.
    """
    with closing(connect()) as db,db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        for exchange in set(exchanges)&{"NSE","BSE"}:
            db.execute("""UPDATE research_job_state
                SET next_due=min(next_due,max(?,coalesce(finished_at,?)+120))
                WHERE job=? AND status='PASS_COMPLETED'""",
                (instant,instant,"SECTION:"+exchange))


def request_fund_rescan(connect,categories,supported,instant):
    """Re-evaluate changed exact fee evidence, with a five-minute scan floor.

    Never override a failed or running job, nor advance a publisher worker.
    Existing fund adapters still apply their own cache and pacing constraints.
    """
    with closing(connect()) as db,db:
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        for category in set(categories)&set(supported)-{"NSE","BSE"}:
            db.execute("""UPDATE research_job_state
                SET next_due=min(next_due,max(?,coalesce(finished_at,?)+300))
                WHERE job=? AND status='PASS_COMPLETED'""",
                (instant,instant,"SECTION:"+category))


def _stamp(value):
    return datetime.fromtimestamp(value,timezone.utc).isoformat() if value is not None else None


def status(connect,jobs,instant):
    with closing(connect()) as db:
        _table(db)
        indexed={r["job"]:r for r in db.execute("SELECT * FROM research_job_state")}
        demand=_recovery(db,instant)
    items=[]
    for job in jobs:
        row=indexed.get(job)
        state=row["status"] if row else "PENDING"
        lease_expired=state=="RUNNING" and row["lease_until"]<=instant
        if lease_expired:
            state="INTERRUPTED"
        items.append({"job":job,"status":state,
            "processing_group":_group(job),
            "active_seconds":max(0,int(instant-row["attempted_at"])) if state=="RUNNING" else None,
            "overdue_seconds":max(0,int(instant-row["next_due"])) if row and row["next_due"]>0 and state!="RUNNING" else None,
            "attempted_at":_stamp(row["attempted_at"]) if row else None,
            "last_completed_at":_stamp(row["last_completed_at"]) if row else None,
            "next_due_at":_stamp(row["next_due"]) if row and row["next_due"]>0 and state!="RUNNING" else None,
            "recovery_candidate_count":demand.get(job,0),
            "consecutive_failures":row["failures"] if row else 0,
            "interrupted_attempts":row["interrupted"] if row else 0,
            "error_code":"LEASE_EXPIRED" if lease_expired else row["error_code"] if row else None})
    return {"status":"PERSISTED_LOCAL_JOB_LEDGER","jobs":items,
            "notice":"PASS_COMPLETED means the scheduled function returned, not that a provider supplied evidence. Source readiness and provider-specific states remain authoritative. Expired claims are retried. Stored equity scans and other research have separate bounded workers."}
