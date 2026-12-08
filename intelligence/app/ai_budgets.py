"""SQLite-backed per-provider rolling minute and UTC-day request budgets.

Reservation is atomic across processes sharing one local SQLite database. A reserved
request is charged even if the provider fails; this prevents retry storms.
"""
from datetime import datetime, timezone
from pathlib import Path
import os
import sqlite3

DB_PATH = Path(os.getenv("ATLAS_AI_BUDGET_DB_PATH", "/app/ingestion-data/ai_budgets.sqlite3"))
DEFAULT_LIMITS = {
    "OLLAMA": (120, 10000),
    "GEMINI": (2, 30),
    "GROQ": (5, 100),
    "OPENAI": (0, 0),
    "XAI": (0, 0),
    "CHATGPT_PLAN": (1, 8),
}
COOLDOWN_SECONDS = {"RATE_LIMITED": 60, "PROVIDER_BUSY": 120, "PROVIDER_TIMEOUT": 120}

def limits(provider):
    if provider not in DEFAULT_LIMITS:
        raise ValueError("UNKNOWN_AI_PROVIDER")
    defaults = DEFAULT_LIMITS[provider]
    result = []
    for suffix, default in zip(("RPM","RPD"),defaults):
        raw = os.getenv("ATLAS_"+provider+"_"+suffix,str(default))
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError("INVALID_AI_BUDGET") from exc
        if not 0 <= value <= 100000:
            raise ValueError("INVALID_AI_BUDGET")
        result.append(value)
    return tuple(result)

def _db():
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(str(DB_PATH),timeout=10,isolation_level=None)
    db.execute("PRAGMA busy_timeout=10000")
    db.execute("""CREATE TABLE IF NOT EXISTS ai_request_budget(
        provider TEXT NOT NULL, window TEXT NOT NULL, bucket TEXT NOT NULL,
        count INTEGER NOT NULL, PRIMARY KEY(provider,window,bucket))""")
    db.execute("""CREATE TABLE IF NOT EXISTS ai_provider_cooldown(
        provider TEXT PRIMARY KEY, until_utc REAL NOT NULL, reason TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ai_provider_verified(
        provider TEXT PRIMARY KEY, model TEXT NOT NULL, accepted_at TEXT NOT NULL)""")
    return db

def record_success(provider, model, now=None):
    """Persist only model identity and accepted schema/citation time."""
    if provider not in DEFAULT_LIMITS or not isinstance(model,str) or not 2<=len(model)<=100:
        raise ValueError("INVALID_VERIFIED_PROVIDER")
    instant=now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("NAIVE_BUDGET_TIME")
    with _db() as db:
        db.execute("""INSERT INTO ai_provider_verified(provider,model,accepted_at) VALUES(?,?,?)
            ON CONFLICT(provider) DO UPDATE SET model=excluded.model,accepted_at=excluded.accepted_at""",
            (provider,model,instant.astimezone(timezone.utc).isoformat()))

def last_success(provider,model,now=None):
    if provider not in DEFAULT_LIMITS or not isinstance(model,str):return None
    instant=now or datetime.now(timezone.utc)
    try:
        with _db() as db:
            row=db.execute("SELECT model,accepted_at FROM ai_provider_verified WHERE provider=?",(provider,)).fetchone()
        if not row or row[0]!=model:return None
        accepted=datetime.fromisoformat(row[1])
        if accepted.tzinfo is None or not 0<=(instant-accepted).total_seconds()<=30*86400:return None
        return accepted.astimezone(timezone.utc).isoformat()
    except (OSError,sqlite3.Error,ValueError,TypeError,OverflowError):return None

def defer(provider, reason, now=None, *, retry_after_seconds=None):
    """Persist bounded transport cooldown without prompts or provider response text."""
    if provider not in DEFAULT_LIMITS or reason not in COOLDOWN_SECONDS:
        return False
    if retry_after_seconds is not None and (type(retry_after_seconds) is not int or not 0<=retry_after_seconds<=86400):
        raise ValueError("INVALID_PROVIDER_RETRY_AFTER")
    instant=now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("NAIVE_BUDGET_TIME")
    until=instant.timestamp()+max(COOLDOWN_SECONDS[reason],retry_after_seconds or 0)
    with _db() as db:
        db.execute("""INSERT INTO ai_provider_cooldown(provider,until_utc,reason) VALUES(?,?,?)
            ON CONFLICT(provider) DO UPDATE SET until_utc=max(until_utc,excluded.until_utc),reason=excluded.reason""",
            (provider,until,reason))
    return True

def reserve(provider, now=None, *, daily_headroom=0):
    rpm,rpd=limits(provider)
    if type(daily_headroom) is not int or daily_headroom<0:
        raise ValueError("INVALID_BUDGET_HEADROOM")
    if not rpm or rpd<=daily_headroom:
        return False
    instant=now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("NAIVE_BUDGET_TIME")
    utc=instant.astimezone(timezone.utc)
    minute=utc.strftime("%Y-%m-%dT%H:%M")
    day=utc.strftime("%Y-%m-%d")
    with _db() as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            cooldown=db.execute("SELECT until_utc FROM ai_provider_cooldown WHERE provider=?",(provider,)).fetchone()
            if cooldown and cooldown[0]>instant.timestamp():
                db.rollback()
                return False
            counts=[]
            for window,bucket in (("minute",minute),("day",day)):
                row=db.execute("""SELECT count FROM ai_request_budget
                    WHERE provider=? AND window=? AND bucket=?""",(provider,window,bucket)).fetchone()
                counts.append(row[0] if row else 0)
            if counts[0]>=rpm or counts[1]>=rpd-daily_headroom:
                db.rollback()
                return False
            for window,bucket in (("minute",minute),("day",day)):
                db.execute("""INSERT INTO ai_request_budget(provider,window,bucket,count)
                    VALUES(?,?,?,1) ON CONFLICT(provider,window,bucket)
                    DO UPDATE SET count=count+1""",(provider,window,bucket))
            # Keep recent buckets only. Budget records contain no prompts or credentials.
            db.execute("DELETE FROM ai_request_budget WHERE window='day' AND bucket<?",
                       (utc.date().isoformat(),))
            db.execute("DELETE FROM ai_request_budget WHERE window='minute' AND bucket<?",
                       ((utc.replace(second=0,microsecond=0)).strftime("%Y-%m-%dT%H:%M"),))
            db.commit()
            return True
        except Exception:
            db.rollback()
            raise

def usage(provider, now=None):
    rpm,rpd=limits(provider)
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    with _db() as db:
        minute=db.execute("""SELECT count FROM ai_request_budget WHERE
            provider=? AND window='minute' AND bucket=?""",
            (provider,instant.strftime("%Y-%m-%dT%H:%M"))).fetchone()
        day=db.execute("""SELECT count FROM ai_request_budget WHERE
            provider=? AND window='day' AND bucket=?""",
            (provider,instant.strftime("%Y-%m-%d"))).fetchone()
        cooldown=db.execute("SELECT until_utc,reason FROM ai_provider_cooldown WHERE provider=?",(provider,)).fetchone()
    return {"provider":provider,"rpm_limit":rpm,"rpd_limit":rpd,
            "minute_used":minute[0] if minute else 0,
            "day_used":day[0] if day else 0,
            "cooldown_until":datetime.fromtimestamp(cooldown[0],timezone.utc).isoformat() if cooldown and cooldown[0]>instant.timestamp() else None,
            "cooldown_reason":cooldown[1] if cooldown and cooldown[0]>instant.timestamp() else None}
