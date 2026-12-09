"""Pinned, CC0 third-party derived membership facts for research preparation.

Not an official index feed, a complete replay corpus, or proof that a member
was knowable on a historical date. Never infer ISIN or historical symbol
continuity from today's catalogue. No network or allocation access.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import json
import re

from .independent_valuation import bounded_read
from .long_history_validation import _unique

PATH = Path(__file__).with_name("reference_data") / "nse_membership_20261207.json"
VERSION = "ATLAS-DERIVED-MEMBERSHIP-1"
SOURCE_REVISION = "fd17eecdf34d336bc031252b9d1070e2c3a1a516"
SOURCE_BLOB = "0b5c298c9e26ef4199ec6c6bc56adbbdbc030c18"
SOURCE_REPOSITORY = "aditya-jha/nse-historical-membership"
SOURCE_PATH = "index_history/data/index_membership_history.csv"
START = date(2020, 1, 1)
CUTOFF = date(2026, 12, 7)
TARGETS = {217: 50, 221: 500}
COLUMNS = ["index_id", "symbol", "valid_from", "valid_to_exclusive", "source", "source_url"]
SOURCE_TYPES = {"snapshot_floor", "press_release", "merger", "snapshot"}
NOTICE = ("Retrospective derived symbol membership only. No membership-known-on dates, "
          "historical ISIN mapping, trading calendar, returns, terminal events, source completeness "
          "or official index qualification established.")


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("MEMBERSHIP_DATE")
    return date.fromisoformat(value)


def parse(raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 500_000:
        raise ValueError("MEMBERSHIP_SIZE")
    root = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(root, dict) or root.get("methodology") != VERSION
            or root.get("source_revision") != SOURCE_REVISION
            or root.get("source_blob_sha1") != SOURCE_BLOB
            or root.get("source_repository") != SOURCE_REPOSITORY
            or root.get("source_path") != SOURCE_PATH
            or root.get("data_license") != "CC0-1.0"
            or root.get("observation_cutoff") != CUTOFF.isoformat()
            or root.get("columns") != COLUMNS):
        raise ValueError("MEMBERSHIP_PROVENANCE")
    rows = root.get("rows")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
        raise ValueError("MEMBERSHIP_ROWS")
    grouped = defaultdict(list)
    for row in rows:
        if not isinstance(row, list) or len(row) != len(COLUMNS):
            raise ValueError("MEMBERSHIP_ROW")
        index, symbol, start, end, basis, url = row
        if (type(index) is not int or index not in TARGETS
                or not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9&._-]{1,40}", symbol)
                or not isinstance(basis, str) or basis not in SOURCE_TYPES
                or (url is not None and (not isinstance(url, str) or len(url) > 1000
                    or not url.startswith(("https://niftyindices.com/", "https://www.nseindia.com/"))))):
            raise ValueError("MEMBERSHIP_IDENTITY")
        start = _day(start)
        end = _day(end) if end is not None else None
        if start > CUTOFF or end is not None and end <= start:
            raise ValueError("MEMBERSHIP_INTERVAL")
        grouped[(index, symbol)].append((start, end, basis, url))
    counts = Counter()
    by_index = {index: [] for index in TARGETS}
    for (index, symbol), intervals in sorted(grouped.items()):
        intervals.sort(key=lambda item: item[0])
        previous = None
        for start, end, basis, url in intervals:
            if previous is not None and (previous[1] is None or previous[1] > start):
                raise ValueError("OVERLAPPING_MEMBERSHIP_INTERVAL")
            previous = (start, end)
            counts[index] += 1
            by_index[index].append((symbol, start, end, basis, url))
    if dict(counts) != {217: 84, 221: 1170}:
        raise ValueError("MEMBERSHIP_SNAPSHOT_COUNT")
    return {"indices": by_index, "sha256": sha256(raw).hexdigest()}


def load(path=PATH):
    return parse(bounded_read(path, 500_000))


def members_on(loaded, index, day):
    """Effective-date retrospective members, NOT historical availability."""
    if index not in TARGETS or type(day) is not date or not START <= day <= CUTOFF:
        raise ValueError("MEMBERSHIP_SCOPE")
    return {symbol: {"effective_from": start.isoformat(),
                     "effective_to_exclusive": end.isoformat() if end else None,
                     "source": basis, "source_url": url}
            for symbol, start, end, basis, url in loaded["indices"][index]
            if start <= day and (end is None or day < end)}


def audit(loaded):
    result = {}
    for index, target in TARGETS.items():
        counts = Counter()
        days = (CUTOFF - START).days + 1
        for offset in range(days):
            day = START + timedelta(days=offset)
            if day.weekday() < 5:
                counts[len(members_on(loaded, index, day))] += 1
        rows = loaded["indices"][index]
        result[index] = {"target": target, "intervals": len(rows),
                         "distinct_symbols": len({row[0] for row in rows}),
                         "weekdays_checked": sum(counts.values()),
                         "weekdays_at_target": counts[target],
                         "min_members": min(counts), "max_members": max(counts),
                         "count_distribution": dict(sorted(counts.items())),
                         "source_counts": dict(Counter(row[3] for row in rows)),
                         "membership_count_consistent": len(counts) == 1 and target in counts}
    return {"methodology": VERSION, "status": "DERIVED_MEMBERSHIP_OBSERVED",
            "qualified": False, "source_revision": SOURCE_REVISION,
            "source_blob_sha1": SOURCE_BLOB, "snapshot_sha256": loaded["sha256"],
            "from": START.isoformat(), "through": CUTOFF.isoformat(),
            "indices": result, "notice": NOTICE}


if __name__ == "__main__":
    try:
        print(json.dumps(audit(load()), indent=2, sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        print(json.dumps({"status": "INVALID_OR_MISSING_DERIVED_MEMBERSHIP", "qualified": False}))
        raise SystemExit(1)
