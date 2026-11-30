"""Public scan completeness, independent of portfolio suitability and performance."""
from datetime import date

STOCK_VENUES = ("NSE", "BSE")
CORE_FUNDS = ("LARGE_CAP", "MID_CAP", "SMALL_CAP")


def _fresh(stamp, today, minimum, maximum):
    try:
        return minimum <= (today - date.fromisoformat(stamp)).days <= maximum
    except (ValueError, TypeError):
        return False


def _section_state(name, sections, today):
    matches = [s for s in sections if isinstance(s, dict) and s.get("section") == name]
    if len(matches) != 1:
        return "UNAVAILABLE"
    section = matches[0]
    status = section.get("status")
    if status != "READY":
        return status if status in ("DISABLED", "FAILED", "PENDING", "STALE") else "UNAVAILABLE"
    result = section.get("result")
    if not isinstance(result, dict):
        return "INSUFFICIENT_EVIDENCE"
    if name in STOCK_VENUES:
        coverage = result.get("discovery_coverage") or {}
        if (isinstance(coverage, dict) and coverage.get("scan_complete") is True
                and coverage.get("calendar_checked_on") == today.isoformat()
                and coverage.get("calendar_status") == "PUBLISHED_SESSION"
                and _fresh(coverage.get("expected_session"), today, 1, 4)
                and type(coverage.get("expected_session_count")) is int and coverage["expected_session_count"] > 0
                and type(coverage.get("annual_depth_count")) is int and coverage["annual_depth_count"] > 0):
            return "COMPLETE"
    else:
        peer = result.get("historical_research_shortlist") or {}
        if (isinstance(peer, dict) and peer.get("methodology") == "MF-MATCHED-PEER-1"
                and peer.get("category") == result.get("category") == name
                and peer.get("status") in ("HISTORICAL_SHORTLIST_AVAILABLE", "NO_HISTORICAL_MATCHES")
                and _fresh(peer.get("last_date"), today, 0, 7)
                and type(peer.get("matched_count")) is int and peer["matched_count"] >= 5):
            return "COMPLETE"
    return "INSUFFICIENT_EVIDENCE"


def summarize(snapshot, report, today):
    sections = snapshot.get("sections") or []
    funds = report.get("funds") or []
    counts = {"stocks": len(report.get("stocks") or []),
              "core_funds": sum(len(g.get("items") or []) for g in funds if isinstance(g, dict))}
    result = {}
    for domain, names in (("stocks", STOCK_VENUES), ("core_funds", CORE_FUNDS)):
        states = {key: _section_state(key, sections, today) for key in names}
        if snapshot.get("enabled") is not True:
            state = "DISABLED"
        elif snapshot.get("research_date") != today.isoformat():
            state = "STALE"
        elif report.get("status") not in ("RESEARCH_AVAILABLE", "NO_SUPPORTED_CANDIDATES"):
            state = "UNAVAILABLE"
        elif any(value != "COMPLETE" for value in states.values()):
            state = "PARTIAL" if "COMPLETE" in states.values() else "INSUFFICIENT_EVIDENCE"
        elif counts[domain]:
            state = "WATCHES_AVAILABLE"
        elif domain == "stocks" and ((snapshot.get("multi_strategy") or {}).get("status") != "NO_SUPPORTED_MATCHES"
                or (snapshot.get("steady_momentum") or {}).get("status") != "NO_SCREEN_MATCHES"):
            state = "INSUFFICIENT_EVIDENCE"
        elif domain == "core_funds" and any(
                s["result"]["historical_research_shortlist"]["status"] != "NO_HISTORICAL_MATCHES"
                for s in sections if s.get("section") in names):
            state = "INSUFFICIENT_EVIDENCE"
        else:
            state = "COMPLETED_NO_MATCHES"
        result[domain] = {"state": state, "candidates": counts[domain], "sections": states}
    return result
