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
# Additional official membership facts, separate from the original dataset.
IDEA_REVOCATION = "https://www.niftyindices.com/Press_Release/ind_prs25092024.pdf"
MSUMI_ADMISSION = "https://www.niftyindices.com/Press_Release/ind_prs01092022.pdf"
# Trading-label relationships only; these do not establish price or ISIN continuity.
BROAD_ALIAS_REVIEW = (
    ("CENTURYTEX", "ABREL", "2024-10-10", "https://www.msei.in/SX-Content/Circulars/2024/October/Circular-16112.pdf"),
    ("IIFLWAM", "360ONE", "2023-01-23", "https://scriplens.in/archive/IIFLWAM/"),
    ("PAPERPROD", "HUHTAMAKI", "2020-11-26", "https://www.msei.in/SX-Content/Circulars/2020/November/Circular-9751.pdf"),
    ("SUVENPHAR", "COHANCE", "2025-05-19", "https://nsearchives.nseindia.com/content/circulars/CML67967.pdf"),
    ("MAHINDCIE", "CIEINDIA", "2023-06-19", "https://archives.nseindia.com/content/circulars/CML57090.pdf"),
    ("ANGELBRKG", "ANGELONE", "2021-11-11", "https://www.steelcitynettrade.com/Circulars/Change%20in%20name%20and%20symbol%20of%20Angel%20Broking%20Limited.pdf"),
    ("SWANENERGY", "SWANCORP", "2025-09-04", "https://nsearchives.nseindia.com/content/circulars/CML69907.pdf"),
    ("MFL", "EPIGRAL", "2023-09-11", "https://noticeblue.com/circulars/951d7965-1c1d-49fb-92dc-84c6ad997ae1"),
    ("HBLPOWER", "HBLENGINE", "2024-12-23", "https://nsearchives.nseindia.com/content/circulars/CML65633.pdf"),
    ("GET&D", "GVT&D", "2024-11-05", "https://nsearchives.nseindia.com/content/circulars/CML64784.pdf"),
    ("AKZOINDIA", "JSWDULUX", "2026-04-15", "https://nsearchives.nseindia.com/content/circulars/CML73652.pdf"),
)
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
    # The September 2024 IDEA exclusion was revoked before its effective
    # date. Restore the source's continuous interval as a retrospective
    # candidate, not an independent assertion of complete history.
    idea = sorted((r for r in indices[221] if r[0] == "IDEA"), key=lambda r:r[1])
    if len(idea) != 2 or idea[0][2] != date(2024, 9, 30) or idea[1][1] != date(2026, 9, 30) or idea[1][2] is not None:
        raise ValueError("IDEA_REVOCATION_SOURCE_CHANGED")
    indices[221] = [r for r in indices[221] if r[0] != "IDEA"]
    indices[221].append(("IDEA", idea[0][1], None, "official_revocation_correction", IDEA_REVOCATION))
    changes.append({"index_id": 221, "symbol": "IDEA", "field": "revoked_exclusion",
                    "original": "2024-09-30/2026-09-30", "corrected": None,
                    "source_url": IDEA_REVOCATION, "release_date": "2024-09-25"})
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
                    if (doc["source_pdf"] == "ind_prs23082024.pdf" and index == 221
                            and side == "excluded" and symbol == "IDEA"):
                        # Official revocation substitutes Prism Johnson. Its
                        # missing interval remains a discrepancy, not a pass.
                        expected[index, day, side].add("PRSMJOHNSN")
                        continue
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


def broad_identity_review(loaded, reconciliation):
    """Expose overlapping renamed ticker intervals and original evidence.

    An exact inclusion/exclusion is a dated fact, not a complete interval.
    Both the original conflict and its source are retained until a complete
    membership sequence can be reconstructed from dated facts.
    """
    rows = loaded["indices"][221]
    broad = reconciliation["indices"][221]
    unmatched = {symbol for item in broad["discrepancies"]
                 for symbol in item["interval_only_symbols"] + item["announcement_only_symbols"]}
    aliases = []
    for old, new, effective, source in BROAD_ALIAS_REVIEW:
        older = [r for r in rows if r[0] == old]
        newer = [r for r in rows if r[0] == new]
        if old not in unmatched or not older or not newer:
            continue
        pairs = [(a, b) for a in older for b in newer
                 if (a[2] is None or b[1] < a[2]) and (b[2] is None or a[1] < b[2])]
        if pairs:
            aliases.append({"old_symbol": old, "new_symbol": new, "rename_effective": effective,
                            "source_url": source, "overlapping_interval_pairs": len(pairs),
                            "status": "OVERLAPPING_ALIAS_INTERVALS_REQUIRE_RECONSTRUCTION"})
    return {"status": "PARTIAL_SOURCE_RECONCILIATION", "qualified": False,
            "alias_conflicts": aliases,
            # The derived corpus creates apparent new member intervals on the
            # legal merger dates. The exchange listing circulars establish
            # later trading-label dates, not new index admission dates.
            "merger_boundary_review": [
                {"derived_symbol": "LTM", "derived_interval_start": "2022-11-14",
                 "old_trading_symbol": "LTI", "new_trading_symbol": "LTIM",
                 "rename_effective": "2022-12-05", "notice_date": "2022-11-25",
                 "source_url": "https://archives.nseindia.com/content/circulars/CML54604.pdf",
                 "status": "MERGER_DATE_NOT_VERIFIED_INDEX_ADMISSION"},
                {"derived_symbol": "PVRINOX", "derived_interval_start": "2023-02-06",
                 "old_trading_symbol": "PVR", "new_trading_symbol": "PVRINOX",
                 "rename_effective": "2023-05-12", "notice_date": "2023-05-08",
                 "source_url": "https://www.steelcitynettrade.com/Circulars/Change%20in%20name%20and%20symbol%20of%20PVR%20Limited.pdf",
                 "status": "MERGER_DATE_NOT_VERIFIED_INDEX_ADMISSION"}],
            "confirmed_missing_events": [
                {"symbol": "MSUMI", "side": "included", "effective_date": "2022-09-30",
                 "release_date": "2022-09-01", "source_url": MSUMI_ADMISSION,
                 "status": "INCLUSION_CONFIRMED_INTERVAL_END_UNVERIFIED"},
                {"symbol": "PRSMJOHNSN", "side": "excluded", "effective_date": "2024-09-30",
                 "release_date": "2024-09-25", "source_url": IDEA_REVOCATION,
                 "status": "EXCLUSION_CONFIRMED_INTERVAL_START_UNVERIFIED"}],
            "notice": "Confirmed official event facts do not establish missing historical interval endpoints. "
                      "Ticker relationships are not historical ISIN or price continuity."}


def reconstruct_alias_candidates(loaded, documents, reconciliation):
    """Repair duplicate-label membership hypotheses from dated events.

    This is an alternative research reconstruction, NOT independent validation.
    A source-derived endpoint and alternating event sequence constrain the
    proposed intervals. Missing events and inferred initial membership remain
    explicit. Historical trade symbols are never substituted in price joins.
    """
    rows = loaded["indices"][221]
    candidates = []
    unresolved = []
    repaired_symbols = set()
    review = broad_identity_review(loaded, reconciliation)
    for conflict in review["alias_conflicts"]:
        old, new = conflict["old_symbol"], conflict["new_symbol"]
        names = {old, new}
        source_rows = [r for r in rows if r[0] in names]
        endpoint = any(r[1] <= CUTOFF and (r[2] is None or CUTOFF < r[2])
                       for r in source_rows)
        events = []
        for doc in documents:
            if doc["source_pdf"] == "ind_prs18022020.pdf":
                continue
            for event in doc["events"]:
                if event["index_id"] != 221:
                    continue
                for side in ("included", "excluded"):
                    for symbol in sorted(names.intersection(event[side])):
                        events.append({"date": doc["effective_date"], "side": side,
                                       "reported_symbol": symbol, "source_url": doc["source_url"],
                                       "release_date": doc["release_date"]})
        events.sort(key=lambda e: e["date"])
        if (not events or any(a["date"] >= b["date"] or a["side"] == b["side"]
                              for a, b in zip(events, events[1:]))
                or (events[-1]["side"] == "included") != endpoint):
            unresolved.append(old)
            continue
        # When the earliest known event is an exclusion, initial membership
        # is only an inferred baseline. Do not manufacture an admission date.
        start = START.isoformat() if events[0]["side"] == "excluded" else None
        basis = "INFERRED_START_OF_RESEARCH_WINDOW" if start else None
        intervals = []
        for event in events:
            if event["side"] == "included":
                start, basis = event["date"], "DATED_DERIVED_ANNOUNCEMENT"
            else:
                intervals.append({"from": start, "through_exclusive": event["date"],
                                  "start_basis": basis, "end_source_url": event["source_url"]})
                start, basis = None, None
        if start is not None:
            intervals.append({"from": start, "through_exclusive": None,
                              "start_basis": basis,
                              "observed_through": CUTOFF.isoformat(),
                              "end_basis": "SOURCE_DERIVED_ENDPOINT_ONLY"})
        candidates.append({**conflict, "status": "DERIVED_EVENT_RECONSTRUCTION",
                           "interval_candidates": intervals, "events": events,
                           "source_endpoint_member": endpoint,
                           "source_interval_count": len(source_rows),
                           "qualified": False})
        repaired_symbols.update(names)
    remaining = []
    for discrepancy in reconciliation["indices"][221]["discrepancies"]:
        left = set(discrepancy["interval_only_symbols"]) - repaired_symbols
        right = set(discrepancy["announcement_only_symbols"]) - repaired_symbols
        if left or right:
            remaining.append({**discrepancy, "interval_only_symbols": sorted(left),
                              "announcement_only_symbols": sorted(right)})
    return {"status": "DERIVED_ALIAS_RECONSTRUCTION_AVAILABLE" if candidates else "AWAITING_EVIDENCE",
            "qualified": False, "independently_verified": False,
            "candidate_count": len(candidates), "candidates": candidates,
            "unreconstructed_aliases": unresolved, "remaining_discrepancies": remaining,
            "remaining_discrepancy_dates": sorted({r["date"] for r in remaining}),
            "notice": "Candidate repairs only, based on the same derived source events. "
                      "Do not substitute these intervals for verified point-in-time membership or price continuity."}


def research_report():
    """Aggregate evidence only, intentionally not a replay or allocation input."""
    try:
        source = load()
        updated = corrected(source)
        result = audit(source)
        documents = load_events()
        result["reconciliation"] = reconcile(updated, documents)
        result["corrected_coverage"] = audit(updated)["indices"]
        result["broad_identity_review"] = broad_identity_review(updated, result["reconciliation"])
        result["alias_reconstruction"] = reconstruct_alias_candidates(updated, documents, result["reconciliation"])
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
