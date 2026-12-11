"""Aggregate-only, read-only checks of the authenticated held-stock automation contract."""
from collections import Counter

ROUTE = "/api/v1/portfolio/held-stock-automation"
HEALTH = {"NOT_STARTED", "OK", "STALE", "OUTAGE"}
STATES = {"OPEN", "PENDING_REVALIDATION", "ACKNOWLEDGED", "SUPERSEDED", "RECOVERED", "EXPIRED"}
SEVERITIES = {"URGENT", "MATERIAL", "INFO"}
ORDER_WORDS = ("buy now", "sell now", "place order", "execute")


def accept(request):
    overview = request(ROUTE)
    outcomes = request(ROUTE + "/outcomes")
    automation = overview.get("automation") or {}
    prefs = overview.get("preferences") or {}
    events = overview.get("events") or []
    briefings = overview.get("briefings") or []
    keys = [(e.get("identity_key"), e.get("kind"), e.get("signature")) for e in events]
    text = " ".join(str(e.get("summary", "")).lower() for e in events) + " ".join(
        str(b.get("content", "")).lower() for b in briefings)
    checks = {
        "contract": overview.get("scope") == "OWNER_LOCAL_EQUITY_HOLDINGS" and overview.get("research_only") is True,
        "health_known": automation.get("health") in HEALTH,
        "preferences_present": all(isinstance(prefs.get(k), bool) for k in
                                  ("immediate_enabled", "daily_briefing_enabled", "weekly_summary_enabled")),
        "event_states_valid": all(e.get("state") in STATES and e.get("severity") in SEVERITIES for e in events),
        "no_duplicate_events": len(keys) == len(set(keys)),
        "no_trade_instructions": not any(w in text for w in ORDER_WORDS),
        "outcomes_honest": outcomes.get("promotion") == "NONE_AUTOMATIC" and bool(outcomes.get("limitation"))
                           and (outcomes.get("matured_outcomes", 0) >= outcomes.get("minimum_sample", 30)
                                or outcomes.get("verdict") == "INSUFFICIENT_SAMPLE"),
    }
    return {"runtime": "PASS" if all(checks.values()) else "BLOCKED", "checks": checks,
            "automation_health": automation.get("health"),
            "consecutive_failures": automation.get("consecutive_failures"),
            "events_by_state": dict(Counter(e.get("state") for e in events)),
            "events_by_severity": dict(Counter(e.get("severity") for e in events)),
            "briefings": len(briefings), "matured_outcomes": outcomes.get("matured_outcomes"),
            "outcome_verdict": outcomes.get("verdict")}
