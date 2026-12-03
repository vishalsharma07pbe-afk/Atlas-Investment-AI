"""Prospective shadow study of the public analyst's adjusted joint stock screen."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
from math import sqrt
from statistics import mean
import json
import re

from . import decision_quality as quality, performance_protection, policy_release, watch_outcomes
from . import research_reliability
from .replay_evidence import exact_isin

VERSION = "ADJUSTED-JOINT-ELITE-SHADOW-1"
HORIZON = "STOCK_POLICY_SHADOW_1"
DAYS = 60


def proposal(row, report, today):
    """A paper proposal can never authorize an allocation or change a research action."""
    decision = quality.obj(row.get("decision_quality"))
    protection = quality.obj(report.get("performance_protection"))
    policy = quality.obj(report.get("decision_quality"))
    filing = quality.obj(row.get("filing_context"))
    growth = quality.obj(row.get("growth_outlook"))
    observed = row.get("as_of")
    release = quality.obj(quality.obj(report.get("stock_shadow_study")).get("policy_release"))
    try:
        expires = (date.fromisoformat(observed) + timedelta(days=4)).isoformat()
    except (TypeError, ValueError):
        expires = None
    if release.get("methodology") == policy_release.VERSION and release.get("state") == "RETIRED":
        state, reason = "HOLD", "POLICY_RETIRED"
    elif not quality.fresh(observed, today, 1, 4) or report.get("research_date") != today.isoformat():
        state, reason = "EXPIRED", "STALE_OBSERVATION"
    elif decision.get("state") == "REVIEW_REQUIRED" or decision.get("adverse_findings"):
        state, reason = "CANCEL", "ADVERSE_EVIDENCE"
    elif (policy.get("methodology") != quality.VERSION or policy.get("status") is not None or policy.get("qualified") is not False
          or protection.get("methodology") != performance_protection.VERSION
          or protection.get("status") not in ("NO_OBSERVED_HOLD", "ACTIVE_HOLDS")
          or protection.get("qualified") is not False or not isinstance(protection.get("held_scopes"), list)
          or any(scope not in performance_protection.SCOPES for scope in protection["held_scopes"])
          or protection["status"] != ("ACTIVE_HOLDS" if protection["held_scopes"] else "NO_OBSERVED_HOLD")
          or {"STOCK", "EARNINGS"}.intersection(protection["held_scopes"])
          or policy.get("stock_allocation_hold") or policy.get("forecast_allocation_hold")):
        state, reason = "HOLD", "PROTECTION_UNAVAILABLE_OR_HELD"
    elif row.get("tier") != "ADJUSTED_JOINT" or row.get("horizon") != "ELITE":
        state, reason = "HOLD", "OUTSIDE_STRATEGY_SCOPE"
    elif (report.get("status") == "RESEARCH_AVAILABLE" and row.get("qualified") is False
          and row.get("action") == "RESEARCH_FOR_ENTRY" and not row.get("allocation_evidence_hold")
          and decision == quality.stock(row, today) and decision.get("state") == "PRIORITY_RESEARCH"
          and filing.get("status") == "CORROBORATED_REPORTED_QUARTER" and filing.get("period")
          and filing["period"] == growth.get("observed_quarter")):
        state, reason = "SHADOW_ENTRY", "COMPLETE_RESEARCH_CASE"
    else:
        state, reason = "HOLD", "EVIDENCE_INCOMPLETE"
    return {"version": VERSION, "state": state, "reason": reason, "valid_through": expires,
            "horizon_days": DAYS, "qualified": False, "release": "RETIRED" if reason == "POLICY_RETIRED" else "SHADOW_ONLY"}


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS stock_shadow_publications(
        id INTEGER PRIMARY KEY, policy TEXT NOT NULL, isin TEXT NOT NULL, instrument_id INTEGER NOT NULL,
        captured_at TEXT NOT NULL, day TEXT NOT NULL, fingerprint TEXT NOT NULL, evidence TEXT NOT NULL)""")
    db.execute("""CREATE INDEX IF NOT EXISTS stock_shadow_latest
        ON stock_shadow_publications(policy,isin,id DESC)""")
    db.execute("""CREATE INDEX IF NOT EXISTS stock_shadow_day
        ON stock_shadow_publications(policy,day)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS stock_shadow_immutable BEFORE UPDATE ON stock_shadow_publications
        BEGIN SELECT RAISE(ABORT,'immutable shadow publication'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS stock_shadow_no_delete BEFORE DELETE ON stock_shadow_publications
        BEGIN SELECT RAISE(ABORT,'immutable shadow publication'); END""")


def _freeze(row, decision):
    fields = ("isin", "id", "exchange", "symbol", "tier", "horizon", "as_of", "close", "action", "price_plan",
              "research_thesis", "valuation_scenario", "growth_outlook", "filing_context", "decision_quality",
              "risk", "allocation_evidence_hold", "regime_priority", "observed_facts")
    return {**{key: row.get(key) for key in fields}, "policy": decision, "alternative": "RETAIN_CASH",
            "comparison": "NIFTY_50_PRICE_INDEX", "entry_basis": "FIRST_COMPLETED_CLOSE_AFTER_PUBLICATION",
            "cost_bps_per_side": 30, "stress_bps_per_side": 60}


def publish(report, connect, instant):
    today = instant.astimezone(watch_outcomes.IST).date()
    policy_release.refresh(VERSION, report, connect, instant, today, prospective_baskets)
    if report.get("research_date") != today.isoformat() or report.get("status") != "RESEARCH_AVAILABLE":
        return 0
    captured = 0
    with closing(connect()) as db, db:
        _table(db)
        watch_outcomes._table(db)
        db.execute("BEGIN IMMEDIATE")
        release = policy_release._latest(db, VERSION)
        if release and release["state"] == "RETIRED":
            return 0
        for row in quality.rows(report.get("stocks")):
            if not isinstance(row, dict) or row.get("qualified") is not False or not exact_isin(row.get("isin")):
                continue
            if (type(row.get("id")) is not int or row["id"] <= 0 or row.get("exchange") not in ("NSE", "BSE")
                    or not re.fullmatch(r"[A-Z0-9._&-]{1,50}", str(row.get("symbol", "")))
                    or not quality.num(row.get("close"), .0001, 1e9)):
                continue
            evidence = _freeze(row, proposal(row, report, today))
            serialized = json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False)
            fingerprint = sha256(serialized.encode()).hexdigest()
            previous = db.execute("""SELECT captured_at,day,fingerprint FROM stock_shadow_publications
                WHERE policy=? AND isin=? ORDER BY id DESC LIMIT 1""", (VERSION, row["isin"])).fetchone()
            if previous and (previous["captured_at"] >= instant.isoformat()
                             or (previous["day"] == today.isoformat() and previous["fingerprint"] == fingerprint)):
                continue
            db.execute("""INSERT INTO stock_shadow_publications
                (policy,isin,instrument_id,captured_at,day,fingerprint,evidence) VALUES(?,?,?,?,?,?,?)""",
                (VERSION, row["isin"], row["id"], instant.isoformat(), today.isoformat(), fingerprint, serialized))
            anchor = {key: row[key] for key in ("isin", "exchange", "symbol")}
            db.execute("""INSERT OR IGNORE INTO watch_outcomes
                (instrument_id,horizon,observed_date,published_at,maturity_date,evidence) VALUES(?,?,?,?,?,?)""",
                (row["id"], HORIZON, today.isoformat(), instant.isoformat(), (today+timedelta(days=DAYS)).isoformat(),
                 json.dumps(anchor)))
            captured += 1
    return captured


def independent_review(entry_dates):
    """Select dates chronologically before inspecting their complete equal-weight basket."""
    selected, next_day = [], None
    for day, returns in sorted(entry_dates.items()):
        if next_day is None or day >= next_day:
            selected.append(mean(returns) if all(value is not None for value in returns) else None)
            next_day = day + timedelta(days=DAYS + 8)
    values = [value for value in selected if value is not None]
    n = len(values)
    limits = None
    if n:
        # Wilson interval for positive stress-excess days, descriptive across disjoint windows.
        z = 1.96
        rate = sum(value > 0 for value in values) / n
        margin = z * sqrt(rate * (1-rate)/n + z*z/(4*n*n))
        limits = [max(0, (rate + z*z/(2*n) + shift)/(1+z*z/n)) for shift in (-margin, margin)]
        limits[1] = min(1, limits[1])
    status = "AWAITING_NONOVERLAPPING_EVIDENCE"
    if n >= 5 and n >= .8 * len(selected):
        status = "ADVERSE_REVIEW" if mean(values) <= 0 else "DESCRIPTIVE_EVIDENCE"
        if limits[0] > .5 and mean(values) > 0:
            status = "HISTORICAL_AND_TOTAL_RETURN_VALIDATION_REQUIRED"
    return {"status": status, "eligible_nonoverlapping_dates": len(selected), "complete_dates": n,
            "positive_stress_excess_fraction_95pct_interval": limits,
            "mean_stress_excess_pp": mean(values) if n else None, "minimum_complete_dates": 5,
            "minimum_coverage": .8, "lower_interval_threshold": .5, "stress_bps_per_side": 60}


def prospective_baskets(db, observed_through, declared_at):
    """Frozen first-publication dates and exact observed maturities, before any return calculation."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_shadow_publications'").fetchone():
        return []
    groups = defaultdict(list)
    seen = set()
    maturity_cutoff = observed_through-timedelta(days=DAYS+8)
    rows = db.execute("""SELECT s.isin,s.instrument_id,s.day,s.captured_at,s.evidence AS publication,s.fingerprint,
                       w.evidence,w.status,w.outcome,w.attempted_at
        FROM stock_shadow_publications s LEFT JOIN watch_outcomes w ON w.instrument_id=s.instrument_id
            AND w.observed_date=s.day AND w.horizon=?
        WHERE s.policy=? AND s.day BETWEEN ? AND ? ORDER BY s.day,s.id LIMIT 20000""",
        (HORIZON, VERSION, max(observed_through-timedelta(days=365),
                              declared_at.astimezone(watch_outcomes.IST).date()).isoformat(), maturity_cutoff.isoformat())).fetchall()
    if len(rows) >= 20000:
        return []
    for row in rows:
        key = row["isin"], row["day"]
        if key in seen:
            continue
        seen.add(key)
        captured = datetime.fromisoformat(row["captured_at"])
        if captured.tzinfo is None or captured < declared_at:
            continue
        publication = row["publication"]
        if sha256(publication.encode()).hexdigest() != row["fingerprint"]:
            return []
        frozen = json.loads(publication)
        if frozen.get("isin") != row["isin"] or frozen.get("id") != row["instrument_id"]:
            return []
        if frozen["policy"]["state"] != "SHADOW_ENTRY":
            continue
        day = date.fromisoformat(row["day"])
        outcome = None
        if row["attempted_at"] and research_reliability._stamp(row["attempted_at"]) <= observed_through:
            anchor = json.loads(row["evidence"] or "{}")
            if (anchor.get("isin") == row["isin"]
                    and research_reliability._outcome(row, day, day+timedelta(days=DAYS), observed_through) is not None):
                outcome = policy_release.fingerprint(json.loads(row["outcome"]))
        groups[day].append((row["isin"], row["instrument_id"], row["fingerprint"], outcome))
    baskets = []
    next_day = None
    for day, entries in sorted(groups.items()):
        if next_day is None or day >= next_day:
            baskets.append({"day": day.isoformat(), "fingerprint": policy_release.fingerprint(sorted(entries)),
                            "all_outcomes_verified": all(entry[-1] for entry in entries)})
            next_day = day + timedelta(days=DAYS+8)
    return baskets


def summary(connect, today, *, instant=None, report=None):
    """Count first observation per issuer/day; revisions stay available for as-issued audit."""
    counts = Counter()
    seen = set()
    excess = []
    entry_dates = defaultdict(list)
    with closing(connect()) as db:
        release = policy_release.status(db, VERSION, today, prospective_baskets, instant=instant, report=report)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_shadow_publications'").fetchone():
            records = db.execute("""SELECT s.id,s.isin,s.day,json_extract(s.evidence,'$.policy.state') AS state,w.evidence,w.status,w.outcome
                FROM stock_shadow_publications s LEFT JOIN watch_outcomes w ON w.instrument_id=s.instrument_id
                AND w.observed_date=s.day AND w.horizon=?
                WHERE s.policy=? AND s.day BETWEEN ? AND ? ORDER BY s.day,s.id""",
                (HORIZON, VERSION, (today-timedelta(days=365)).isoformat(), today.isoformat()))
            for record in records:
                issuer_day = (record["isin"], record["day"])
                if issuer_day in seen:
                    counts["revisions"] += 1
                    continue
                seen.add(issuer_day)
                day = date.fromisoformat(record["day"])
                maturity = day + timedelta(days=DAYS)
                state = record["state"]
                counts["published"] += 1
                counts["shadow_entries" if state == "SHADOW_ENTRY" else "abstentions"] += 1
                if today <= maturity + timedelta(days=7):
                    counts["immature"] += 1
                    continue
                counts["mature"] += 1
                anchor = json.loads(record["evidence"] or "{}")
                ret = research_reliability._outcome(record, day, maturity, today) if anchor.get("isin") == record["isin"] else None
                index_change = research_reliability._index_change(record, ret) if ret is not None else None
                if state == "SHADOW_ENTRY":
                    stress = None if index_change is None else 100*((1+ret)*.994**2-1-index_change)
                    entry_dates[day].append(stress)
                if ret is None:
                    counts["unobservable"] += 1
                    continue
                counts["observed"] += 1
                if index_change is not None:
                    counts["matched"] += 1
                    if state == "SHADOW_ENTRY":
                        excess.append(100*((1+ret)*.997**2-1-index_change))
    return {"version": VERSION, "release": "RETIRED" if release["state"] == "RETIRED" else "SHADOW_ONLY", "qualified": False,
            **{key: counts[key] for key in ("published", "revisions", "shadow_entries", "abstentions",
                "immature", "mature", "unobservable", "observed", "matched")},
            "matched_entry_count": len(excess),
            "mean_entry_net_price_index_excess_pp": sum(excess)/len(excess) if excess else None,
            "uncertainty_status": "OVERLAPPING_ISSUER_DAY_OBSERVATIONS",
            "prospective_review": independent_review(entry_dates),
            "promotion_status": release["reason"], "policy_release": release}
