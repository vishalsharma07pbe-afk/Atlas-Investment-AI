"""Issue a short-lived public eligibility list after final research and protection checks."""
from collections import Counter
from datetime import timedelta
import re
from zoneinfo import ZoneInfo

from . import decision_quality, performance_protection

VERSION = "CAPITAL-ELIGIBILITY-1"
CATEGORIES = {"LARGE_CAP", "MID_CAP", "SMALL_CAP"}
STATES = {"PRIORITY_RESEARCH", "EVIDENCE_INCOMPLETE", "REVIEW_REQUIRED"}


def _complete(row, required):
    quality = row.get("decision_quality")
    if not isinstance(quality, dict):
        return False
    supported = quality.get("supported_checks")
    return (quality.get("methodology") == decision_quality.VERSION
            and quality.get("qualified") is False and quality.get("state") == "PRIORITY_RESEARCH"
            and isinstance(supported, list) and all(isinstance(c, str) and c for c in supported)
            and len(set(supported)) == len(supported) == quality.get("evidence_checks_total") == quality.get("evidence_checks_met")
            and set(supported) >= required
            and quality.get("missing_checks") == [] and quality.get("adverse_findings") == []
            and row.get("qualified") is False and not row.get("allocation_evidence_hold"))


def evaluate(report, instant):
    local = instant.astimezone(ZoneInfo("Asia/Kolkata"))
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    result = {"methodology": VERSION, "status": "WITHHELD", "issued_at": instant.isoformat(),
              "expires_at": min(instant + timedelta(minutes=10), midnight).isoformat(), "eligible": []}
    policy = report.get("decision_quality")
    protection = report.get("performance_protection")
    if (report.get("methodology") != "INVESTMENT-ANALYST-1" or report.get("status") != "RESEARCH_AVAILABLE"
            or report.get("research_date") != local.date().isoformat() or not isinstance(policy, dict)
            or policy.get("methodology") != decision_quality.VERSION or policy.get("qualified") is not False
            or policy.get("status") is not None or policy.get("forecast_allocation_hold")
            or not isinstance(protection, dict) or protection.get("methodology") != performance_protection.VERSION
            or protection.get("qualified") is not False):
        return result
    held = protection.get("held_scopes")
    categories = policy.get("fund_allocation_holds", [])
    counts = policy.get("counts")
    if (not isinstance(held, list) or any(s not in performance_protection.SCOPES for s in held)
            or protection.get("status") != ("ACTIVE_HOLDS" if held else "NO_OBSERVED_HOLD") or "EARNINGS" in held
            or not isinstance(categories, list) or any(not isinstance(s, str) or s not in CATEGORIES for s in categories)
            or not isinstance(counts, dict) or set(counts) != STATES
            or any(type(v) is not int or v < 0 for v in counts.values())
            or not isinstance(report.get("stocks"), list) or not isinstance(report.get("funds"), list)):
        return result
    observed = Counter()
    candidates = []
    identities = Counter()
    groups = [("STOCK", report["stocks"])]
    for group in report["funds"]:
        if not isinstance(group, dict) or not isinstance(group.get("category"), str) or not isinstance(group.get("items"), list):
            return result
        groups.append((group["category"], group["items"]))
    for scope, rows in groups:
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("decision_quality"), dict):
                return result
            state = row["decision_quality"].get("state")
            if not isinstance(state, str) or state not in STATES:
                return result
            observed[state] += 1
            stock = scope == "STOCK"
            identity = row.get("isin" if stock else "identifier")
            if not isinstance(identity, str) or not re.fullmatch(r"INE[A-Z0-9]{9}" if stock else r"[1-9][0-9]{5,8}", identity):
                continue
            key = ("S:" if stock else "F:") + identity
            identities[key] += 1
            if scope in held or scope in categories:
                continue
            if stock:
                if policy.get("stock_allocation_hold") or row.get("action") != "RESEARCH_FOR_ENTRY" or row.get("tier") != "ADJUSTED_JOINT":
                    continue
                required = {"CURRENT_COMPLETED_SESSION", "ADJUSTED_JOINT_SCREEN", "SOURCE_BOUND_VALUE_SCENARIO",
                            "REPORTED_EARNINGS_AND_EPS_GROWTH", "REPORTED_RELATIVE_VALUATION",
                            "OBSERVED_LIQUIDITY", "VALID_PRICE_RISK_SCENARIO", "CURRENT_QUARTER_SCENARIO"}
            else:
                if scope not in CATEGORIES or row.get("action") != "COMPARE_FOR_SIP" or row.get("tier") != "DRIVER_SUPPORTED":
                    continue
                fund_evidence = row.get("fund_evidence")
                benchmark = fund_evidence.get("benchmark_context") if isinstance(fund_evidence, dict) else None
                if (not isinstance(benchmark, dict) or benchmark.get("basis") != "MATCHED_MANDATE_TRI"
                        or benchmark.get("benchmark_scope") != "MANDATE_EFFECTIVE_HISTORY"
                        or not isinstance(benchmark.get("mandate_series_id"), str)
                        or not re.fullmatch("[a-f0-9]{64}", benchmark["mandate_series_id"])):
                    continue
                required = {"CURRENT_NAV", "MATCHED_PEER_HISTORY", "OBSERVED_DOWNSIDE_AND_VOLATILITY",
                            "SUPPORTED_UNDERLYING_DRIVERS", "CURRENT_UNDERLYING_SCENARIO", "MATCHED_DATED_TER", "MATCHED_TRI_HISTORY"}
            if _complete(row, required):
                candidates.append(key)
    if any(observed[s] != counts[s] for s in STATES):
        return result
    result.update(status="EVALUATED", eligible=[key for key in candidates if identities[key] == 1])
    return result
