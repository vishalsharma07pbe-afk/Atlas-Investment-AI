"""Fail-closed source entitlement manifest and ingestion authorization preflight.

User-supplied declarations are evidence to review, NOT proof of a live connection.
This module never fetches market data or activates any provider.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import re

PATH = Path(os.getenv("ATLAS_ENTITLEMENT_MANIFEST", "/app/entitlements/sources.json"))
MAX_BYTES = 64_000
SOURCE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,39}$")
ALLOWED_DATASETS = {"EQUITY_QUOTES", "EQUITY_DAILY", "MF_NAV", "INSTITUTIONAL_FLOWS", "GLOBAL_NEWS"}
SOURCE_DATASETS = {
    "NSE_FINANCIAL_FILINGS": ("NSE", "EQUITY_FILINGS"), "NSE_FINANCIAL_INDEX": ("NSE", "FILING_DIRECTORY"),
    "NSE_SHAREHOLDING": ("NSE", "SHAREHOLDING"), "NSE_SURVEILLANCE": ("NSE", "SURVEILLANCE"),
    "NSE_CORPORATE_ACTIONS": ("NSE", "CORPORATE_ACTIONS"), "BSE_CORPORATE_ACTIONS": ("BSE", "CORPORATE_ACTIONS"),
    "NSE_DAILY_FINAL": ("NSE", "EQUITY_DAILY"), "BSE_DAILY_FINAL": ("BSE", "EQUITY_DAILY"),
    "NSE_LISTINGS": ("NSE", "LISTING_MASTER"), "AMFI_TER": ("INDIA", "FUND_FEES"),
    "AMC_FACTSHEET": ("INDIA", "FUND_FACTSHEET"), "NIFTY_TRI": ("INDIA", "BENCHMARK_TRI"),
    "NIFTY_TRI_WEBSITE": ("INDIA", "BENCHMARK_WEBSITE"),
    "AMFI_NAV_HISTORY": ("INDIA", "MF_NAV"),
}
ALLOWED_DATASETS.update(dataset for _, dataset in SOURCE_DATASETS.values())
ALLOWED_MODES = {"MANUAL_IMPORT", "AUTOMATED_FETCH", "STREAM"}
ALLOWED_PURPOSES = {"PERSONAL_RESEARCH", "REDISTRIBUTION"}
REQUIRED = {"source_id", "dataset", "mode", "purpose", "permission_reference",
            "valid_until", "reviewed_at"}

def _date(value):
    if not isinstance(value, str):
        raise ValueError("INVALID_DATE")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("INVALID_DATE") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("DATE_REQUIRES_TIMEZONE")
    return result.astimezone(timezone.utc)

def validate_manifest(raw):
    if not isinstance(raw, dict) or set(raw) != {"version", "sources"} or type(raw["version"]) is not int or raw["version"] not in (1, 2):
        raise ValueError("INVALID_MANIFEST_VERSION")
    sources = raw["sources"]
    if not isinstance(sources, list) or len(sources) > 100:
        raise ValueError("INVALID_SOURCE_COUNT")
    seen = set()
    normalized = []
    scoped = raw["version"] == 2
    fields = REQUIRED | {"account", "venue", "provider", "rights", "revoked"} if scoped else REQUIRED
    for entry in sources:
        if not isinstance(entry, dict) or set(entry) != fields:
            raise ValueError("INVALID_SOURCE_FIELDS")
        sid = entry["source_id"]
        if not isinstance(sid, str) or not SOURCE_RE.fullmatch(sid) or sid in seen:
            raise ValueError("INVALID_OR_DUPLICATE_SOURCE_ID")
        seen.add(sid)
        if (entry["dataset"] not in ALLOWED_DATASETS or
            entry["mode"] not in ALLOWED_MODES or entry["purpose"] not in ALLOWED_PURPOSES):
            raise ValueError("INVALID_SCOPE")
        if scoped:
            permission = entry["rights"]
            if (not all(isinstance(entry[key], str) and SOURCE_RE.fullmatch(entry[key]) for key in ("account", "venue", "provider"))
                    or type(entry["revoked"]) is not bool or not isinstance(permission, list)
                    or any(right not in ("HISTORICAL_USE", "LOCAL_RETENTION", "OWNER_DISPLAY") for right in permission)
                    or len(set(permission)) != len(permission)):
                raise ValueError("INVALID_GRANT_SCOPE")
        reference = entry["permission_reference"]
        if not isinstance(reference, str) or not 8 <= len(reference) <= 200:
            raise ValueError("INVALID_PERMISSION_REFERENCE")
        # Do not return the reference: it may include confidential contractual details.
        reviewed = _date(entry["reviewed_at"])
        expires = _date(entry["valid_until"])
        if reviewed > datetime.now(timezone.utc):
            raise ValueError("FUTURE_REVIEW_DATE")
        if scoped and expires <= reviewed:
            raise ValueError("INVALID_GRANT_PERIOD")
        normalized.append({"source_id": sid, "dataset": entry["dataset"],
                           "mode": entry["mode"], "purpose": entry["purpose"],
                           "valid_until": expires.isoformat(),
                           "reviewed_at": reviewed.isoformat()})
        if scoped:
            normalized[-1].update({key: entry[key] for key in ("account", "provider", "venue", "rights", "revoked")})
    return normalized

def load_manifest(path=None):
    target = Path(path) if path is not None else PATH
    try:
        with target.open("rb") as source:
            data = source.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return [], "MANIFEST_TOO_LARGE"
        raw = json.loads(data.decode("utf-8"))
        return validate_manifest(raw), None
    except FileNotFoundError:
        return [], "MANIFEST_NOT_CONFIGURED"
    except (OSError, UnicodeError, ValueError, TypeError):
        return [], "MANIFEST_INVALID"

def entitlement_preflight(dataset, mode, purpose="PERSONAL_RESEARCH", now=None, path=None):
    if dataset not in ALLOWED_DATASETS or mode not in ALLOWED_MODES or purpose not in ALLOWED_PURPOSES:
        raise ValueError("INVALID_REQUESTED_SCOPE")
    now = now or datetime.now(timezone.utc)
    entries, error = load_manifest(path)
    matches = [e for e in entries if (e["dataset"], e["mode"], e["purpose"]) == (dataset, mode, purpose)]
    valid = [e for e in matches if not e.get("revoked") and _date(e["reviewed_at"]) <= now < _date(e["valid_until"])]
    return {"dataset": dataset, "mode": mode, "purpose": purpose,
            "status": "DECLARATION_PRESENT_REQUIRES_INDEPENDENT_VERIFICATION" if valid else "BLOCKED",
            "automatic_collection_enabled": False, "live_market_data_connected": False,
            "independently_verified": False,
            "blockers": ([error] if error else []) + (
                ["NO_MATCHING_ENTITLEMENT_DECLARATION"] if not matches else
                ["ENTITLEMENT_REVOKED"] if all(e.get("revoked") for e in matches) else
                ["ENTITLEMENT_EXPIRED"] if not valid else
                ["INDEPENDENT_ENTITLEMENT_VERIFICATION_REQUIRED", "PROVIDER_AUTHENTICATION_NOT_VERIFIED",
                 "ADAPTER_NOT_ACTIVATED"]),
            "matching_declarations": len(matches),
            "unexpired_declarations": len(valid),
            "notice": "A local declaration is not authorization or proof of provider connectivity."}

def entitlement_summary(path=None):
    entries, error = load_manifest(path)
    now = datetime.now(timezone.utc)
    return {"status": "BLOCKED" if error else "REVIEW_REQUIRED",
            "manifest_error": error,
            "sources": [{**{k:v for k,v in entry.items() if k != "account"}, "expired": _date(entry["valid_until"]) <= now,
                         "independently_verified": False, "automatic_collection_enabled": False}
                        for entry in entries],
            "automatic_collection_enabled": False,
            "live_market_data_connected": False,
            "notice": "Declarations are unverified; no automatic ingestion is authorized."}


def within_source_grant(provider, *, now=None, path=None):
    """An additional scoped restriction on a separately enabled and permitted adapter.

    Configuring an account binds reads and collection to its current manifest.
    Removing the file or reverting to a v1 declaration then fails closed.
    Installations using legacy source-specific operator declarations retain their gates.
    """
    account = os.getenv("ATLAS_SOURCE_GRANT_ACCOUNT", "").strip()
    if not account:
        return True
    venue, dataset = SOURCE_DATASETS[provider]
    instant = now or datetime.now(timezone.utc)
    entries, error = load_manifest(path)
    if error:
        return False
    scoped = [e for e in entries if e.get("account") == account and e.get("provider") == provider
              and e.get("venue") == venue and e["dataset"] == dataset
              and e["mode"] == "AUTOMATED_FETCH" and e["purpose"] == "PERSONAL_RESEARCH"
              and _date(e["reviewed_at"]) <= instant < _date(e["valid_until"])]
    return (bool(scoped) and not any(e["revoked"] for e in scoped)
            and any({"HISTORICAL_USE", "LOCAL_RETENTION", "OWNER_DISPLAY"} <= set(e["rights"]) for e in scoped))
