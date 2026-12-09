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
        rows = loaded["indices"][index]
        changes = Counter()
        for _, start, end, _, _ in rows:
            if end is not None and end <= START:
                continue
            changes[max(START, start)] += 1
            if end is not None:
                changes[end] -= 1
        active_count = 0
        for offset in range((CUTOFF - START).days + 1):
            day = START + timedelta(days=offset)
            active_count += changes[day]
            if day.weekday() < 5:
                counts[active_count] += 1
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


# Source-backed corrections are kept separate from the immutable third-party
# interval snapshot. A printed release date is not a verified publication time.
EVENT_FILES = (
    "nse_membership_events_2020_2021.json",
    "nse_membership_events_2022_2023.json",
    "nse_membership_events_2023_2026.json",
)
EVENT_VERSION = "ATLAS-DERIVED-MEMBERSHIP-EVENTS-1"
VERIFIED_RELEASE_DATES = {
    "ind_prs09012020.pdf": "2020-01-09",
    "ind_prs18022020.pdf": "2020-02-18",
    "ind_prs16032020.pdf": "2020-03-16",
    "ind_prs10062020.pdf": "2020-06-10",
    "ind_prs02072020_1.pdf": "2020-07-02",
    "ind_prs20082020.pdf": "2020-08-20",
    "ind_prs07092020.pdf": "2020-09-07",
    "ind_prs26102020.pdf": "2020-10-26",
    "ind_prs18112020.pdf": "2020-11-18",
    "ind_prs23022021.pdf": "2021-02-23",
    "ind_prs22042021.pdf": "2021-04-22",
    "ind_prs15062021.pdf": "2021-06-15",
}
# These exchange documents establish trading-symbol changes only; they do not
# authorize splicing price series, establish ISIN continuity, or equate
# merging companies. MSUMI is a distinct issuer and is deliberately not aliased.
SYMBOL_CHANGES = (
    ("INFRATEL", "INDUSTOWER", "2020-12-18", "2020-12-14",
     "https://nsearchives.nseindia.com/content/circulars/CML46631.pdf"),
    ("ZOMATO", "ETERNAL", "2025-04-09", "2025-04-03",
     "https://nsearchives.nseindia.com/content/circulars/CML67420.pdf"),
    ("LTIM", "LTM", "2026-02-27", "2026-02-23",
     "https://nsearchives.nseindia.com/content/circulars/CML72948.pdf"),
    ("BURGERKING", "RBA", "2022-02-17", "2022-02-11",
     "https://archives.nseindia.com/content/circulars/CML51298.pdf"),
    ("MOTHERSUMI", "MOTHERSON", "2022-06-09", "2022-06-03",
     "https://nsearchives.nseindia.com/corporate/MOTHERSUMI_06062022184302_Disclosure.pdf"),
    ("GMRINFRA", "GMRAIRPORT", "2024-12-11", "2024-12-05",
     "https://nsearchives.nseindia.com/content/circulars/CML65429.pdf"),
)
REVOCATION_2024 = "https://nsearchives.nseindia.com/web/sites/default/files/2024-03/ind_prs19032024.pdf"
ACCELERATION = "https://www.niftyindices.com/Press_Release/ind_prs16032020.pdf"
CANCELLATION = "https://www.niftyindices.com/Press_Release/ind_prs13052020.pdf"


def load_events(folder=PATH.parent):
    documents = []
    seen = set()
    for filename in EVENT_FILES:
        root = json.loads(bounded_read(folder / filename, 500_000), object_pairs_hook=_unique)
        if (root.get("methodology") != EVENT_VERSION or root.get("source_repository") != SOURCE_REPOSITORY
                or root.get("source_revision") != SOURCE_REVISION or root.get("data_license") != "CC0-1.0"):
            raise ValueError("EVENT_PROVENANCE")
        expected = root["expected_files"]
        if (not isinstance(expected, list) or len(expected) != 15 or len(set(expected)) != 15
                or root["missing_files"] != [] or len(root["documents"]) != 15
                or {v["source_pdf"] for v in root["documents"]} != set(expected)):
            raise ValueError("EVENT_COVERAGE")
        for item in root["documents"]:
            name = item["source_pdf"]
            if (not re.fullmatch(r"ind_prs\d{8}(?:_\d+)?\.pdf", name)
                    or name in seen or item["source_url"] != "https://niftyindices.com/Press_Release/" + name
                    or not re.fullmatch(r"[a-f0-9]{40}", item["source_blob_sha1"])):
                raise ValueError("EVENT_DOCUMENT")
            seen.add(name)
            supplied = item["publication_date"]
            verified = VERIFIED_RELEASE_DATES.get(name)
            if verified and supplied is not None and supplied != verified:
                raise ValueError("PUBLICATION_DATE_CONFLICT")
            printed = _day(verified or supplied)
            effective = _day(item["effective_date"])
            if not START <= effective <= CUTOFF or printed > effective:
                raise ValueError("EVENT_DATE")
            events = item["events"]
            if not isinstance(events, list) or not 1 <= len(events) <= 2:
                raise ValueError("EVENT_SCOPE")
            for event in events:
                if event.get("index_id") not in TARGETS:
                    raise ValueError("EVENT_INDEX")
                for key in ("included", "excluded"):
                    values = event[key]
                    if (not isinstance(values, list) or len(values) > 200
                            or not all(isinstance(s, str) and re.fullmatch(r"[A-Z0-9&._-]{1,40}", s) for s in values)):
                        raise ValueError("EVENT_SYMBOL")
            documents.append({**item, "release_date": printed.isoformat(),
                              "release_date_basis": "OFFICIAL_PRINTED_DATE_REVIEWED" if verified else "DERIVED_PARSED_DATE"})
    if len(documents) != 45 or not set(VERIFIED_RELEASE_DATES) <= seen:
        raise ValueError("EVENT_COVERAGE")
    return documents


def corrected(loaded):
    """Apply exact interval boundary corrections, not inferred missing members."""
    indices = {k: list(v) for k, v in loaded["indices"].items()}
    changes = []
    old, new = date(2020, 3, 27), date(2020, 3, 19)
    for index, symbol, field in ((217, "YESBANK", "end"), (217, "SHREECEM", "start"),
                                 (221, "SWSOLAR", "start")):
        matches = [i for i, row in enumerate(indices[index])
                   if row[0] == symbol and row[2 if field == "end" else 1] == old]
        if len(matches) != 1:
            raise ValueError("CORRECTION_SOURCE_CHANGED")
        i = matches[0]
        s, start, end, basis, url = indices[index][i]
        if field == "end":
            end = new
        else:
            start, basis, url = new, "official_boundary_correction", ACCELERATION
        if end is not None and start >= end:
            raise ValueError("CORRECTION_INTERVAL")
        indices[index][i] = (s, start, end, basis, url)
        changes.append({"index_id": index, "symbol": symbol, "field": field,
                        "original": old.isoformat(), "corrected": new.isoformat(),
                        "source_url": ACCELERATION, "release_date": "2020-03-16"})
    # This exact short-lived interval originated solely in the February 18
    # March 27 proposal. The May 13 notice expressly voided that review.
    # No other interval is deleted or guessed merely to fix cardinality.
    phantom = ("FSC", date(2020, 3, 27), date(2020, 3, 31), "press_release",
               "https://niftyindices.com/Press_Release/ind_prs18022020.pdf")
    if indices[221].count(phantom) != 1:
        raise ValueError("CANCELED_INTERVAL_SOURCE_CHANGED")
    indices[221].remove(phantom)
    changes.append({"index_id": 221, "symbol": "FSC", "field": "canceled_interval",
                    "original": "2020-03-27/2020-03-31", "corrected": None,
                    "source_url": CANCELLATION, "release_date": "2020-05-13"})
    return {**loaded, "indices": indices, "corrections": changes}


def reconcile(loaded, documents):
    """Compare actual interval transitions to derived announcement facts.

    The canceled March 27 review is not an executed rebalance. No baseline
    snapshot is authenticated by this procedure. Preserve unmatched changes;
    never discard a constituent merely to reach a target cardinality.
    """
    actual = defaultdict(set)
    expected = defaultdict(set)
    for index, rows in loaded["indices"].items():
        for symbol, start, end, _, _ in rows:
            if START <= start <= CUTOFF:
                actual[index, start.isoformat(), "included"].add(symbol)
            if end and START <= end <= CUTOFF:
                actual[index, end.isoformat(), "excluded"].add(symbol)
    for doc in documents:
        if doc["source_pdf"] == "ind_prs18022020.pdf":
            continue  # superseded / canceled: March 16 and May 13 notices
        day = doc["effective_date"]
        for event in doc["events"]:
            index = event["index_id"]
            for side in ("included", "excluded"):
                for symbol in event[side]:
                    # IREDA's proposed inclusion and VGUARD's exclusion
                    # were expressly revoked before the March 28, 2024 review.
                    if (doc["source_pdf"] == "ind_prs28022024.pdf" and index == 221
                            and day == "2024-03-28" and (side, symbol) in
                            (("included", "IREDA"), ("excluded", "VGUARD"))):
                        continue
                    # Retrospective symbol comparison, only when an actual
                    # interval boundary uses the documented successor label.
                    # No aliasing of prices, mergers or distinct securities.
                    for old, new, effective, _, _ in SYMBOL_CHANGES:
                        if (symbol == old and day < effective
                                and new in actual[index, day, side]
                                and old not in actual[index, day, side]):
                            symbol = new
                            break
                    expected[index, day, side].add(symbol)
    result = {}
    for index in TARGETS:
        matching = interval_only = event_only = 0
        discrepancy_dates = set()
        discrepancies = []
        observed_dates = set()
        for key in sorted(actual.keys() | expected.keys()):
            if key[0] != index:
                continue
            a, b = actual[key], expected[key]
            matching += len(a & b)
            interval_only += len(a - b)
            event_only += len(b - a)
            observed_dates.add(key[1])
            if a != b:
                discrepancy_dates.add(key[1])
                discrepancies.append({"date": key[1], "side": key[2],
                                      "interval_only_symbols": sorted(a - b),
                                      "announcement_only_symbols": sorted(b - a)})
        result[index] = {"matching_symbol_transitions": matching,
                         "interval_only_transitions": interval_only,
                         "announcement_only_transitions": event_only,
                         "transition_dates": len(observed_dates),
                         "matching_transition_dates": len(observed_dates - discrepancy_dates),
                         "discrepancy_dates": sorted(discrepancy_dates),
                         "discrepancies": discrepancies,
                         "status": "DERIVED_TRANSITIONS_RECONCILED" if not discrepancy_dates else "UNRESOLVED_TRANSITIONS",
                         "qualified": False}
    return {"methodology": "ATLAS-MEMBERSHIP-RECONCILIATION-1", "qualified": False,
            "source_document_count": len(documents),
            "official_printed_date_review_count": sum(d["release_date_basis"] == "OFFICIAL_PRINTED_DATE_REVIEWED" for d in documents),
            "derived_date_count": sum(d["release_date_basis"] == "DERIVED_PARSED_DATE" for d in documents),
            "boundary_corrections": sum(r["field"] in ("start", "end") for r in loaded.get("corrections", [])),
            "canceled_intervals": sum(r["field"] == "canceled_interval" for r in loaded.get("corrections", [])),
            "corrections": loaded.get("corrections", []),
            "canceled_review_source": CANCELLATION,
            "revoked_review_source": REVOCATION_2024,
            "verified_symbol_change_count": len(SYMBOL_CHANGES),
            "indices": result,
            "notice": "Transition agreement with derived records and reviewed exchange symbol-change documents is not complete point-in-time membership, baseline verification, ISIN continuity or an official index backtest."}


def research_report():
    """Aggregate evidence only, intentionally not a replay or allocation input."""
    try:
        source = load()
        updated = corrected(source)
        result = audit(source)
        result["reconciliation"] = reconcile(updated, load_events())
        result["corrected_coverage"] = audit(updated)["indices"]
        result["replay_readiness"] = {"status": "AWAITING_HISTORICAL_SECURITY_IDENTITIES_AND_COMPLETE_CORPUS",
                                      "qualified": False, "membership_attested": False,
                                      "narrow_transition_status": result["reconciliation"]["indices"][217]["status"],
                                      "broad_transition_status": result["reconciliation"]["indices"][221]["status"]}
        return result
    except (OSError, ValueError, TypeError, KeyError, OverflowError, AttributeError):
        return {"methodology": VERSION, "status": "INVALID_OR_MISSING_DERIVED_MEMBERSHIP",
                "qualified": False, "notice": NOTICE}


if __name__ == "__main__":
    try:
        report = research_report()
        print(json.dumps(report, indent=2, sort_keys=True))
        if report["status"] != "DERIVED_MEMBERSHIP_OBSERVED":
            raise SystemExit(1)
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        print(json.dumps({"status": "INVALID_OR_MISSING_DERIVED_MEMBERSHIP", "qualified": False}))
        raise SystemExit(1)
