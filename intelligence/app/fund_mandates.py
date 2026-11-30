"""Dated fund benchmark mandates in the authorized local scheme evidence export.

Each interval owns returns after its starting close through its ending close.
A change requires the old and new index marks at the same transition close.
The issuer's announcement must have been published by the starting close.
"""
import hashlib
import json
import os
import re
import stat
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

BASIS = "MATCHED_MANDATE_TRI"
SCOPE = "MANDATE_EFFECTIVE_HISTORY"
CONTEXT_FIELDS = ("mandate_isin", "mandate_scheme_code", "mandate_series_id", "mandate_segments")
NOTICE = "Exact NAV dates and gross TRI returns under the dated scheme mandate. Source mappings use operator-attested publisher documents."
MAX_INTERVALS = 32
TRANSPORTS = {"LOCAL_EXPORT", "DIRECT_CSV", "WEBSITE_JSON"}


def intervals(rows, supported, today, *, include_url=True):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_INTERVALS:
        raise ValueError("MANDATE_HISTORY")
    result = []
    previous_end = None
    for row in rows:
        start = date.fromisoformat(row["from_close"])
        end = date.fromisoformat(row["through_close"])
        published = date.fromisoformat(row["published_on"])
        if include_url:
            url = urlsplit(row["source_url"])
            if (url.scheme != "https" or not url.hostname or url.username or url.password
                    or url.port not in (443, None) or url.query or url.fragment or url.path in ("", "/")
                    or not any(url.hostname == host or url.hostname.endswith("." + host)
                               for host in ("amfiindia.com", "ppfas.com"))):
                raise ValueError("MANDATE_DOCUMENT_SOURCE")
        if (start >= end or published > start or published > today
                or previous_end is not None and start < previous_end
                or row["benchmark"] not in supported
                or not re.fullmatch(r"[a-f0-9]{64}", row["source_sha256"])):
            raise ValueError("MANDATE_INTERVAL")
        fields = ("benchmark", "from_close", "through_close", "published_on", "source_sha256")
        if include_url:
            fields += ("source_url",)
        result.append({key: row[key] for key in fields})
        previous_end = end
    return result


def verify_document(directory, digest):
    """Read a local immutable original stored by SHA-256; never fetch supplied URLs."""
    try:
        fd = os.open(Path(directory) / (digest + ".pdf"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 8_000_000:
                return False
            raw = source.read(info.st_size + 1)
        return raw.startswith(b"%PDF-") and len(raw) == info.st_size and hashlib.sha256(raw).hexdigest() == digest
    except OSError:
        return False


def series_id(segments):
    # Comparable histories share the same index schedule regardless of issuer document.
    schedule = [(s["from_close"], s["through_close"], s["benchmark"]) for s in segments]
    return hashlib.sha256(json.dumps(schedule, separators=(",", ":")).encode()).hexdigest()


def comparison(row, scheme, loaded, verified, compare):
    try:
        dates = [date.fromisoformat(point["date"]) for point in row["weekly_anchor_series"]]
        if len(dates) != 157:
            return None
        first, last = dates[0], dates[-1]
        linked = {first: 100.0}
        cursor, level = first, 100.0
        segments = []
        for interval in scheme["mandate_history"]:
            start = max(first, date.fromisoformat(interval["from_close"]))
            end = min(last, date.fromisoformat(interval["through_close"]))
            if end <= start:
                continue
            if start != cursor or interval["source_sha256"] not in verified:
                return None
            name = interval["benchmark"]
            series = loaded["indices"][name]
            base = series[start]
            for point in dates:
                if start < point <= end:
                    linked[point] = level * series[point] / base
            level *= series[end] / base
            cursor = end
            origin = loaded.get("downloaded_tri_provenance", {}).get(name)
            transport = "LOCAL_EXPORT"
            if origin:
                transport = "WEBSITE_JSON" if origin.get("status") == "AUTHORIZED_WEBSITE_JSON" else "DIRECT_CSV"
            segments.append({"benchmark": name, "from_close": start.isoformat(), "through_close": end.isoformat(),
                             "transport": transport, "published_on": interval["published_on"], "source_sha256": interval["source_sha256"]})
        if cursor != last or not segments or segments[-1]["benchmark"] != scheme["benchmark"]:
            return None
        report = compare(row, linked)
        if report:
            report.update(status=BASIS, benchmark_scope=SCOPE, benchmark=segments[-1]["benchmark"],
                          mandate_isin=scheme["isin_growth"], mandate_scheme_code=str(scheme["scheme_code"]),
                          mandate_series_id=series_id(segments), mandate_segments=segments)
        return report
    except (ValueError, TypeError, KeyError, ZeroDivisionError, OverflowError):
        return None


def valid_context(context, identifier, nav_date, isin=None):
    """Recheck the persisted scope, identity, interval chain and index transport."""
    from .fund_local_evidence import INDEXES, day
    if (context.get("benchmark_scope") != SCOPE or context.get("mandate_scheme_code") != identifier
            or not isinstance(identifier, str) or not re.fullmatch(r"[1-9][0-9]{5,8}", identifier)
            or not re.fullmatch(r"INF[A-Z0-9]{9}", str(context.get("mandate_isin", "")))
            or isin is not None and context.get("mandate_isin") != isin):
        return False
    try:
        rows = context["mandate_segments"]
        segments = intervals(rows, INDEXES, day(nav_date), include_url=False)
        return (rows[-1]["through_close"] == nav_date and rows[-1]["benchmark"] == context["benchmark"]
                and 156 * 4 <= (day(nav_date) - day(rows[0]["from_close"])).days <= 156 * 10
                and all(a["through_close"] == b["from_close"] for a, b in zip(segments, segments[1:]))
                and all(row["transport"] in TRANSPORTS for row in rows)
                and series_id(segments) == context["mandate_series_id"])
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        return False
