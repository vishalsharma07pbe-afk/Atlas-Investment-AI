"""Independently reviewed release status for a frozen public research policy."""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import isfinite, sqrt
from statistics import mean
from base64 import b64decode
from zoneinfo import ZoneInfo
import json
import os
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import decision_quality, long_history_validation, official_tri, performance_protection
from .independent_valuation import bounded_read

VERSION = "STOCK-POLICY-RELEASE-1"
DIRECTORY = long_history_validation.PATH.parent
IST = ZoneInfo("Asia/Kolkata")
NOTICE = "Independent review governs public paper policy status. Owner suitability and allocation use their existing separate gates."
CRITERIA = {
    "minimum_historical_days": 1825, "minimum_held_out_days": 365, "minimum_adverse_windows": 3,
    "minimum_stress_bps_per_side": 60, "maximum_drawdown_percent": 25,
    "minimum_prospective_dates": 5, "minimum_prospective_coverage": .8,
    "minimum_positive_fraction_lower_95": .5, "approval_days": 30,
}
ACTIVE = {"APPROVED", "ROLLBACK"}
COMMANDS = {"REVIEW", "APPROVE", "SUSPEND", "ROLLBACK", "RETIRE"}


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("DUPLICATE_FIELD")
    return out


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def fingerprint(value):
    return sha256(canonical(value)).hexdigest()


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _time(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("TIMESTAMP_REQUIRES_OFFSET")
    return stamp.astimezone(timezone.utc)


def _pin():
    return os.environ.get("ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256", "").strip()


def _review_key(directory):
    pin = _pin()
    if not _digest(pin):
        raise ValueError("REVIEW_KEY_NOT_CONFIGURED")
    key = bounded_read(directory / "policy-review-public-key.bin", 32)
    if len(key) != 32 or sha256(key).hexdigest() != pin:
        raise ValueError("REVIEW_KEY_CHANGED")
    return Ed25519PublicKey.from_public_bytes(key)


def _verified(body, signature, directory):
    try:
        _review_key(directory).verify(b64decode(signature, validate=True), canonical(body))
        return True
    except (OSError, InvalidSignature, ValueError, TypeError, OverflowError):
        return False


def command(policy, instant, directory):
    if not _digest(_pin()):
        return None, None
    try:
        envelope = json.loads(bounded_read(directory / "policy-release.json", 48_000), object_pairs_hook=_unique)
        if set(envelope) != {"payload", "signature"}:
            return None, None
        body = envelope["payload"]
        if not _verified(body, envelope["signature"], directory):
            return None, None
        action = body["command"]
        fields = {"schema", "policy", "criteria_sha256", "sequence", "command", "issued_at", "expires_at"}
        if action == "APPROVE":
            fields |= {"historical_evidence", "prospective_evidence", "prospective_observed_through"}
        elif action == "ROLLBACK":
            fields.add("target_review_sha256")
            if not _digest(body.get("target_review_sha256")):
                return None, None
        if (set(body) != fields or body["schema"] != VERSION or body["policy"] != policy or body["criteria_sha256"] != fingerprint(CRITERIA)
                or type(body["sequence"]) is not int or not 1 <= body["sequence"] <= 10**9
                or action not in COMMANDS):
            return None, None
        issued, expires = _time(body["issued_at"]), _time(body["expires_at"])
        if not issued <= instant < expires <= issued + timedelta(days=CRITERIA["approval_days"]):
            return None, None
        return body, envelope["signature"]
    except (OSError, KeyError, ValueError, AttributeError, TypeError, OverflowError):
        return None, None


def _artifact(reference, directory):
    if not isinstance(reference, dict) or set(reference) != {"file", "sha256"}:
        raise ValueError("POLICY_EVIDENCE_REFERENCE")
    name, digest = reference["file"], reference["sha256"]
    if (not isinstance(name, str) or not re.fullmatch(r"policy-evidence-[a-z0-9-]{1,70}\.json", name)
            or not _digest(digest)):
        raise ValueError("POLICY_EVIDENCE_REFERENCE")
    data = bounded_read(directory / name, 500_000)
    if sha256(data).hexdigest() != digest:
        raise ValueError("POLICY_EVIDENCE_CHANGED")
    return json.loads(data, object_pairs_hook=_unique)


def _number(value, low, high):
    return type(value) in (int, float) and isfinite(value) and low <= value <= high


def _sources(document):
    primary, secondary = document["source_sha256"], document["independent_source_sha256"]
    return _digest(primary) and _digest(secondary) and primary != secondary and document["authorization_verified"] is True


def _historical(document, policy, review_date):
    first, held_out, last = (date.fromisoformat(document[k]) for k in ("start", "held_out_start", "end"))
    return (document["schema"] == "INDEPENDENT-STOCK-POLICY-HISTORY-1" and document["policy"] == policy
            and _sources(document) and document["full_policy_replay_verified"] is True
            and document["point_in_time_eligibility_verified"] is True
            and document["costs_taxes_liquidity_verified"] is True and document["benchmark"] == "NIFTY 50 TRI"
            and first < held_out < last < review_date and (last-first).days >= CRITERIA["minimum_historical_days"]
            and (last-held_out).days >= CRITERIA["minimum_held_out_days"]
            and _number(document["stress_bps_per_side"], CRITERIA["minimum_stress_bps_per_side"], 300)
            and type(document["matched_adverse_windows"]) is int
            and document["matched_adverse_windows"] >= CRITERIA["minimum_adverse_windows"]
            and _number(document["held_out_max_drawdown_percent"], -CRITERIA["maximum_drawdown_percent"], 0)
            and all(_number(document[k], .0001, 1000) for k in
                    ("held_out_stress_excess_vs_cash_pp", "held_out_stress_excess_vs_tri_pp",
                     "held_out_stress_excess_vs_equal_weight_pp")))


def _prospective(document, policy, baskets):
    if (document["schema"] != "INDEPENDENT-STOCK-POLICY-PROSPECTIVE-1" or document["policy"] != policy
            or not _sources(document) or document["benchmark"] != "NIFTY 50 TRI"
            or document["net_after_costs_taxes_verified"] is not True
            or not _number(document["stress_bps_per_side"], CRITERIA["minimum_stress_bps_per_side"], 300)):
        return False
    rows = document["baskets"]
    if not isinstance(rows, list) or len(rows) != len(baskets):
        return False
    excess = []
    for row, basket in zip(rows, baskets):
        if row["day"] != basket["day"] or row["fingerprint"] != basket["fingerprint"]:
            return False
        result = row["stress_excess_vs_tri_pp"]
        if result is None:
            if row["drawdown_percent"] is not None:
                return False
            continue
        if (not basket["all_outcomes_verified"] or not _number(result, -1000, 1000)
                or not _number(row["drawdown_percent"], -CRITERIA["maximum_drawdown_percent"], 0)):
            return False
        excess.append(result)
    count = len(excess)
    if count < CRITERIA["minimum_prospective_dates"] or count < CRITERIA["minimum_prospective_coverage"]*len(baskets):
        return False
    proportion = sum(value > 0 for value in excess) / count
    z = 1.96
    low = (proportion + z*z/(2*count) - z*sqrt(proportion*(1-proportion)/count + z*z/(4*count*count))) / (1+z*z/count)
    return mean(excess) > 0 and low > CRITERIA["minimum_positive_fraction_lower_95"]


def _approved(body, policy, directory, baskets, instant):
    try:
        historical, forward = body["historical_evidence"], body["prospective_evidence"]
        observed_through = date.fromisoformat(body["prospective_observed_through"])
        issued = _time(body["issued_at"])
        if not (historical["sha256"] != forward["sha256"] and observed_through <= issued.astimezone(IST).date()
                and 0 <= (instant.astimezone(IST).date()-observed_through).days <= CRITERIA["approval_days"]):
            return False
        return (_historical(_artifact(historical, directory), policy, issued.astimezone(IST).date())
                and _prospective(_artifact(forward, directory), policy, baskets(observed_through)))
    except (ValueError, OSError, TypeError, AttributeError, KeyError, OverflowError):
        return False


def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS stock_policy_release_events(
        id INTEGER PRIMARY KEY, policy TEXT NOT NULL, recorded_at TEXT NOT NULL,
        sequence INTEGER NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL,
        criteria_sha256 TEXT NOT NULL, review_sha256 TEXT, signer_sha256 TEXT, review_body TEXT, review_signature TEXT,
        control_body TEXT, control_signature TEXT)""")
    db.execute("""CREATE INDEX IF NOT EXISTS stock_policy_release_latest ON stock_policy_release_events(policy,id DESC)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS stock_policy_release_no_update BEFORE UPDATE ON stock_policy_release_events
        BEGIN SELECT RAISE(ABORT,'immutable policy release event'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS stock_policy_release_no_delete BEFORE DELETE ON stock_policy_release_events
        BEGIN SELECT RAISE(ABORT,'immutable policy release event'); END""")


def _latest(db, policy):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_policy_release_events'").fetchone():
        return db.execute("SELECT * FROM stock_policy_release_events WHERE policy=? ORDER BY id DESC LIMIT 1", (policy,)).fetchone()
    return None


def _declaration(db, policy):
    first = db.execute("SELECT recorded_at,criteria_sha256 FROM stock_policy_release_events WHERE policy=? ORDER BY id LIMIT 1",
                       (policy,)).fetchone()
    return _time(first["recorded_at"]) if first and first["criteria_sha256"] == fingerprint(CRITERIA) else None


def _risk(report, day, db):
    holds = decision_quality.obj(report.get("performance_protection"))
    quality = decision_quality.obj(report.get("decision_quality"))
    regime = decision_quality.obj(report.get("market_context"))
    scan = decision_quality.obj(decision_quality.obj(report.get("scan_status")).get("stocks"))
    if (report.get("research_date") != day.isoformat() or scan.get("state") not in ("COMPLETED_NO_MATCHES", "WATCHES_AVAILABLE")
            or regime.get("status") != "OBSERVED_BENCHMARK_REGIME"
            or not decision_quality.fresh(regime.get("as_of"), day, 1, 4)):
        return "CURRENT_MONITORING_EVIDENCE_REQUIRED"
    if report.get("status") == "NO_SUPPORTED_CANDIDATES" and scan["state"] == "COMPLETED_NO_MATCHES":
        held_scopes = {scope for scope, state in performance_protection.observations(report).items() if state == "ADVERSE"}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='allocation_protection_state'").fetchone():
            held_scopes.update(row[0] for row in db.execute("""SELECT scope FROM allocation_protection_state
                WHERE policy=? AND state='ADVERSE'""", (performance_protection.VERSION,)))
    elif (report.get("status") == "RESEARCH_AVAILABLE" and holds.get("methodology") == performance_protection.VERSION
          and holds.get("qualified") is False and isinstance(holds.get("held_scopes"), list)
          and all(scope in performance_protection.SCOPES for scope in holds["held_scopes"])
          and holds.get("status") == ("ACTIVE_HOLDS" if holds["held_scopes"] else "NO_OBSERVED_HOLD")
          and quality.get("methodology") == decision_quality.VERSION and quality.get("status") is None
          and quality.get("qualified") is False):
        held_scopes = set(holds["held_scopes"])
    else:
        return "CURRENT_MONITORING_EVIDENCE_REQUIRED"
    if ({"STOCK", "EARNINGS"}.intersection(held_scopes) or quality.get("stock_allocation_hold")
            or quality.get("forecast_allocation_hold")):
        return "PERFORMANCE_OR_FORECAST_HOLD"
    if regime.get("trend") not in ("RISING", "FALLING", "SIDEWAYS") or regime.get("volatility_regime") not in (
            "HIGH_HISTORICAL_VOLATILITY", "BELOW_HIGH_THRESHOLD"):
        return "CURRENT_MONITORING_EVIDENCE_REQUIRED"
    if regime["trend"] == "FALLING" and regime["volatility_regime"] == "HIGH_HISTORICAL_VOLATILITY":
        return "ADVERSE_MARKET_REGIME"
    return None


def _permitted():
    return long_history_validation.permitted() and official_tri.permitted()


def refresh(policy, report, connect, instant, day, baskets, directory=DIRECTORY):
    # Preserve a stable audit stream. A future or repeated control cannot
    # reactivate a policy following a suspension or retirement.
    body, signature = command(policy, instant, directory)
    with closing(connect()) as db, db:
        if (body is None and _latest(db, policy) is None and
                (report.get("research_date") != day.isoformat() or report.get("status") not in
                 ("RESEARCH_AVAILABLE", "NO_SUPPORTED_CANDIDATES"))):
            return
        _table(db)
        db.execute("BEGIN IMMEDIATE")
        previous = _latest(db, policy)
        if previous is None:
            # Register the exact criteria before counting any later publications, even
            # if the historical corpus and independent reviewer are still unavailable.
            db.execute("""INSERT INTO stock_policy_release_events
                (policy,recorded_at,sequence,state,reason,criteria_sha256) VALUES (?,?,0,'SHADOW_ONLY',?,?)""",
                (policy, instant.isoformat(), "PREDECLARED_AWAITING_INDEPENDENT_REVIEW", fingerprint(CRITERIA)))
            return
        old_sequence = previous["sequence"] if previous else 0
        if previous["state"] == "RETIRED" or _time(previous["recorded_at"]) >= instant:
            return
        old_state = previous["state"]
        sequence = body["sequence"] if body else old_sequence
        declared = _declaration(db, policy)
        if not declared:
            validity = "PREDECLARED_CRITERIA_NO_LONGER_MATCH"
        elif not _permitted():
            validity = "SOURCE_AUTHORIZATION_REQUIRED"
        else:
            validity = _risk(report, day, db)
        def registered_baskets(day):
            return baskets(db, day, declared)
        proof = None
        proof_signature = None
        if body and sequence > old_sequence:
            action = body["command"]
            if action == "RETIRE":
                state, reason = "RETIRED", "INDEPENDENT_RETIREMENT"
            elif action == "SUSPEND":
                state, reason = "SUSPENDED", "INDEPENDENT_SUSPENSION"
            elif (action == "APPROVE" and old_state != "SHADOW_ONLY" and not validity
                  and _approved(body, policy, directory, registered_baskets, instant)):
                state, reason, proof = "APPROVED", "INDEPENDENT_REVIEW_VERIFIED", body
                proof_signature = signature
            elif action == "ROLLBACK":
                prior = db.execute("""SELECT review_body,review_signature FROM stock_policy_release_events WHERE policy=?
                    AND state='APPROVED' AND review_sha256=? AND signer_sha256=? ORDER BY id DESC LIMIT 1""",
                    (policy, body.get("target_review_sha256"), _pin())).fetchone()
                candidate = json.loads(prior[0]) if prior else None
                if (not validity and candidate and _time(candidate["expires_at"]) > instant
                        and fingerprint(candidate) == body["target_review_sha256"] and _verified(candidate, prior[1], directory)
                        and _approved(candidate, policy, directory, registered_baskets, instant)):
                    state, reason, proof = "ROLLBACK", "PREVIOUS_APPROVAL_REVALIDATED", candidate
                    proof_signature = prior[1]
                else:
                    state, reason = "SUSPENDED", validity or "ROLLBACK_TARGET_NOT_CURRENTLY_APPROVED"
            else:
                state = "SUSPENDED" if old_state in ACTIVE else "PROMOTION_REVIEW"
                reason = validity or "INDEPENDENT_HISTORICAL_AND_PROSPECTIVE_PROOF_REQUIRED"
        elif old_state in ACTIVE:
            sequence = old_sequence
            if not validity and (not body or body.get("sequence") != old_sequence or previous["signer_sha256"] != _pin()):
                validity = "INDEPENDENT_CONTROL_EXPIRED_OR_CHANGED"
            if not validity:
                proof = json.loads(previous["review_body"])
                if (_time(proof["expires_at"]) <= instant or not _approved(proof, policy, directory, registered_baskets, instant)
                        or fingerprint(proof) != previous["review_sha256"] or not _verified(proof, previous["review_signature"], directory)
                        or (old_state == "APPROVED" and fingerprint(body) != previous["review_sha256"])
                        or (old_state == "ROLLBACK" and body.get("target_review_sha256") != previous["review_sha256"])):
                    validity = "APPROVAL_EVIDENCE_EXPIRED_OR_CHANGED"
            if not validity:
                return
            state, reason, proof = "SUSPENDED", validity, None
        else:
            return
        db.execute("""INSERT INTO stock_policy_release_events
            (policy,recorded_at,sequence,state,reason,criteria_sha256,review_sha256,signer_sha256,review_body,review_signature,
             control_body,control_signature) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (policy, instant.isoformat(), sequence, state, reason, fingerprint(CRITERIA), fingerprint(proof) if proof else None,
             _pin() if body or proof else None, canonical(proof).decode() if proof else None, proof_signature,
             canonical(body).decode() if body else None, signature))


def status(db, policy, today, baskets, directory=DIRECTORY, *, instant=None, report=None):
    last = _latest(db, policy)
    state, reason = (last["state"], last["reason"]) if last else ("SHADOW_ONLY", "AWAITING_INDEPENDENT_REVIEW")
    if state in ACTIVE:
        instant = instant or datetime.now(timezone.utc)
        body, _ = command(policy, instant, directory)
        proof = json.loads(last["review_body"])
        declared = _declaration(db, policy)
        matches = (fingerprint(body) == last["review_sha256"] if state == "APPROVED" else
                   bool(body and body.get("target_review_sha256") == last["review_sha256"]))
        if (not _permitted() or last["signer_sha256"] != _pin() or not body or body["sequence"] != last["sequence"]
                or not matches or instant >= _time(proof["expires_at"]) or instant < _time(last["recorded_at"]) or not declared
                or fingerprint(proof) != last["review_sha256"] or not _verified(proof, last["review_signature"], directory)
                or not _approved(proof, policy, directory, lambda day: baskets(db, day, declared), instant)):
            state, reason = "SUSPENDED", "INDEPENDENT_CONTROL_OR_SOURCE_UNAVAILABLE"
        elif report is not None and (risk := _risk(report, today, db)):
            state, reason = "SUSPENDED", risk
    return {"methodology": VERSION, "state": state, "reason": reason,
            "policy": policy, "criteria": CRITERIA.copy(), "criteria_sha256": fingerprint(CRITERIA),
            "review_sha256": last["review_sha256"] if last and state in ACTIVE else None,
            "qualified": False, "notice": NOTICE}
