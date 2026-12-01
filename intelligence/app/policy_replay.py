"""Shared-capital replay of the immutable public decision trace.

Inputs are an entitled, operator-attested execution corpus and local as-issued
decisions. The comparison is descriptive. It cannot promote action policies.
"""
from contextlib import closing
from bisect import bisect_right
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_DOWN
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import mean
from zoneinfo import ZoneInfo

from . import action_effectiveness as audit, capital_eligibility, decision_quality, long_history_validation as history
from .independent_valuation import bounded_read

VERSION = "AS-ISSUED-SHARED-CAPITAL-1"
CALCULATION_VERSION = 4
PATH = history.PATH.with_name("policy-replay-execution.json")
IST = ZoneInfo("Asia/Kolkata")
MAX_SESSIONS = 3000
D = Decimal
BPS = D(10000)
STOCK = re.compile(r"S:INE[A-Z0-9]{9}")
FUND = re.compile(r"F:[1-9][0-9]{5,8}")
NOTICE = ("Frozen public ranking within each scope under an illustrative fixed mandate. Next-session stock open or fund NAV, "
          "shared settled cash, recorded liquidity, supplied cost/tax scenarios and a gross authorized TRI. "
          "Documented splits and bonuses preserve cost basis. Stock dividends accrue on the ex-date and settle on the supplied session. "
          "Source-dated sale proceeds become available at session close. Dated public-scenario cash flows are booked at session close. "
          "Returns exclude external flows. Other discontinuities require separate reconciliation. Descriptive research only.")


def _decimal(value, minimum=0, maximum=10**12):
    if not history.num(value, minimum, maximum):
        raise ValueError("EXECUTION_NUMBER")
    return D(str(value))


def _integer(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("EXECUTION_INTEGER")
    return value


@dataclass(frozen=True)
class Dividend:
    settlement_day: date
    gross_per_share: Decimal
    tax_rate: Decimal


@dataclass(frozen=True)
class Mark:
    venue: str | None
    opening: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    prior_turnover: Decimal
    settlement: int
    buy_bps: int
    sell_bps: int
    exit_load_bps: int
    exit_load_days: int
    short_tax_bps: int
    long_tax_bps: int
    short_tax_days: int
    share_ratio: tuple[int, int]
    dividend: Dividend | None
    sale_cash_date: date | None


def _mark(key, row, day):
    stock = STOCK.fullmatch(key)
    if not stock and not FUND.fullmatch(key):
        raise ValueError("EXECUTION_IDENTITY")
    if row["basis"] != ("UNADJUSTED_OHLC" if stock else "OFFICIAL_NAV"):
        raise ValueError("UNSUPPORTED_EXECUTION_BASIS_OR_ACTION")
    action = row.get("share_action")
    ratio = (1, 1)
    if action is not None:
        if (not stock or row["discontinuity"] is not True or action["kind"] not in ("SPLIT", "BONUS")
                or action["effective_on"] != day.isoformat() or date.fromisoformat(action["known_on"]) >= day
                or not re.fullmatch(r"[a-f0-9]{64}", action["source_sha256"])):
            raise ValueError("UNRECONCILED_SHARE_ACTION")
        after = _integer(action["post_shares"], 1, 10000)
        before = _integer(action["pre_shares"], 1, 10000)
        if after == before or action["kind"] == "BONUS" and after < before:
            raise ValueError("SHARE_ACTION_RATIO")
        ratio = (after, before)
    elif row["discontinuity"] is not False:
        raise ValueError("UNSUPPORTED_EXECUTION_BASIS_OR_ACTION")
    distribution = row.get("cash_distribution")
    dividend = None
    if distribution is not None:
        if (not stock or action is not None or distribution["kind"] != "STOCK_CASH_DIVIDEND"
                or distribution["ex_date"] != day.isoformat() or date.fromisoformat(distribution["known_on"]) >= day
                or not re.fullmatch(r"[a-f0-9]{64}", distribution["source_sha256"])):
            raise ValueError("UNRECONCILED_CASH_DISTRIBUTION")
        settlement = date.fromisoformat(distribution["cash_available_on"])
        if not 0 < (settlement-day).days <= 365:
            raise ValueError("DISTRIBUTION_SETTLEMENT_DATE")
        dividend = Dividend(settlement, _decimal(distribution["gross_per_share"], .000001, 1e7),
                            D(_integer(distribution["tax_scenario_bps"], 0, 10000)) / BPS)
    sale_cash_date = None
    sale_cash = row.get("sale_cash_settlement")
    if sale_cash is not None:
        sale_cash_date = date.fromisoformat(sale_cash["available_on"])
        if (sale_cash["scope"]!="PUBLIC_RESEARCH_SCENARIO" or not 0<(sale_cash_date-day).days<=30
                or date.fromisoformat(sale_cash["known_on"])>day
                or not re.fullmatch(r"[a-f0-9]{64}",sale_cash["source_sha256"])):
            raise ValueError("SALE_SETTLEMENT_PROVENANCE")
    prior = date.fromisoformat(row["prior_turnover_on"])
    if not day - timedelta(days=7) <= prior < day:
        raise ValueError("TURNOVER_NOT_POINT_IN_TIME")
    close = _decimal(row["close"], .000001)
    opening, high, low = (_decimal(row[k], .000001) for k in ("open", "high", "low")) if stock else (close, close, close)
    if not low <= min(opening, close) <= max(opening, close) <= high:
        raise ValueError("EXECUTION_OHLC")
    rates = [_integer(row[k], 0, 5000) for k in ("buy_bps", "sell_bps", "exit_load_bps")]
    if stock and rates[-1]:
        raise ValueError("STOCK_EXIT_LOAD")
    if stock and row["venue"] not in ("NSE", "BSE"):
        raise ValueError("EXECUTION_VENUE")
    return Mark(row["venue"] if stock else None, opening, high, low, close, _decimal(row["prior_turnover"]),
                _integer(row["settlement_sessions"], 1, 7), *rates,
                _integer(row["exit_load_days"], 0, 3650),
                _integer(row["short_tax_bps"], 0, 5000), _integer(row["long_tax_bps"], 0, 5000),
                _integer(row["short_tax_days"], 0, 3650), ratio, dividend, sale_cash_date)


def _parse(corpus, today):
    attestations = ("authorization_attested", "point_in_time_execution_attested", "cost_assumptions_attested",
                    "no_unreconciled_security_discontinuities_attested")
    if corpus.get("methodology") != VERSION or not all(corpus.get(k) is True for k in attestations):
        raise ValueError("EXECUTION_ATTESTATION")
    benchmark = corpus["benchmark"]
    if (not re.fullmatch(r"[A-Z0-9 &-]{3,60} TRI", benchmark["name"])
            or not re.fullmatch(r"[a-f0-9]{64}", benchmark["source_sha256"])):
        raise ValueError("EXECUTION_BENCHMARK")
    initial = _decimal(corpus["initial_cash"], 100, 100_000_000)
    if not 4 <= len(corpus["sessions"]) <= MAX_SESSIONS:
        raise ValueError("EXECUTION_SESSION_COUNT")
    dates, marks, tri, flows = [], [], [], []
    for session in corpus["sessions"]:
        day = date.fromisoformat(session["date"])
        if day >= today or dates and not 0 < (day - dates[-1]).days <= 7:
            raise ValueError("EXECUTION_CALENDAR")
        if len(session["marks"]) > 250:
            raise ValueError("EXECUTION_UNIVERSE_SIZE")
        dates.append(day)
        marks.append({key: _mark(key, row, day) for key, row in session["marks"].items()})
        tri.append(_decimal(session["benchmark_tri"], .000001))
        flow = session.get("closing_cash_flow")
        if flow is not None:
            if (flow["scope"] != "PUBLIC_RESEARCH_SCENARIO" or date.fromisoformat(flow["known_on"]) > day
                    or not re.fullmatch(r"[a-f0-9]{64}", flow["source_sha256"])):
                raise ValueError("CASH_FLOW_PROVENANCE")
            flows.append(_decimal(flow["amount"], -100_000_000, 100_000_000))
        else:
            flows.append(D(0))
    split = date.fromisoformat(corpus["evaluation_start"])
    if split not in dates[2:-1]:
        raise ValueError("EVALUATION_START")
    sessions = set(dates)
    if any(mark.dividend and mark.dividend.settlement_day <= dates[-1] and mark.dividend.settlement_day not in sessions
           for day_marks in marks for mark in day_marks.values()):
        raise ValueError("DISTRIBUTION_SETTLEMENT_SESSION_REQUIRED")
    if any(mark.sale_cash_date and mark.sale_cash_date<=dates[-1] and mark.sale_cash_date not in sessions
           for day_marks in marks for mark in day_marks.values()):
        raise ValueError("SALE_SETTLEMENT_SESSION_REQUIRED")
    return initial, dates, marks, tri, dates.index(split), flows, benchmark["name"]


def _signals(row):
    """Return the original ordered eligible identities or a missing observation."""
    observed = date.fromisoformat(row["observed_day"])
    captured = datetime.fromisoformat(row["captured_at"])
    if captured.tzinfo is None or captured.astimezone(IST).date() != observed:
        raise ValueError("TRACE_TIMESTAMP")
    evidence = json.loads(row["evidence"])
    trace = evidence.get("decision_trace", {})
    if (trace.get("version") != audit.TRACE_VERSION or trace.get("complete") is not True
            or trace.get("decision_policy") != decision_quality.VERSION
            or evidence.get("trace_sha256") != audit._trace_digest(trace)
            or set(trace["scan_status"]) != {"stocks", "core_funds"}
            or any(v not in audit.READY_SCAN_STATES for v in trace["scan_status"].values())):
        return None
    gate = trace["capital_gate"]
    if (gate.get("methodology") != capital_eligibility.VERSION
            or gate.get("status") not in ("EVALUATED","WITHHELD")
            or gate.get("status")=="WITHHELD" and gate.get("eligible")!=[]):
        return None
    issued = datetime.fromisoformat(gate["issued_at"])
    expires = datetime.fromisoformat(gate["expires_at"])
    if not issued <= captured < expires or expires - issued > timedelta(minutes=10):
        raise ValueError("TRACE_GATE_WINDOW")
    eligible = set(gate["eligible"])
    seen, selections = set(), []
    groups = trace["ordered_rows"]
    if set(groups) != set(audit.SCOPES) or len(eligible) != len(gate["eligible"]):
        raise ValueError("TRACE_SCOPE")
    for scope in audit.SCOPES:
        stock = scope == "STOCK"
        for rank, candidate in enumerate(groups[scope], 1):
            key = ("S:" if stock else "F:") + candidate["identity"]
            pattern = STOCK if stock else FUND
            if (not pattern.fullmatch(key) or key in seen or candidate["rank"] != rank
                    or date.fromisoformat(candidate["observed_on"]) > observed
                    or candidate["capital_eligible"] is not (key in eligible)):
                raise ValueError("TRACE_RANK_OR_IDENTITY")
            seen.add(key)
            if key not in eligible:
                continue
            context = candidate["replay_context"]
            if candidate["disposition"] != "CONDITIONAL_RESEARCH":
                raise ValueError("TRACE_ELIGIBLE_BUT_WITHHELD")
            reference_day = date.fromisoformat(candidate["observed_on"])
            if stock:
                ref, stop, target = (_decimal(context[k], .000001) for k in ("reference", "stop_scenario", "target_scenario"))
                if not stop < ref < target or candidate["venue"] not in ("NSE", "BSE"):
                    raise ValueError("TRACE_STOCK_RISK")
            else:
                ref = stop = target = None
                if not re.fullmatch(r"[a-f0-9]{64}", context["mandate_series_id"]):
                    raise ValueError("TRACE_FUND_MANDATE")
            selections.append((key, candidate["venue"] if stock else None, reference_day, ref, stop, target))
    if not eligible <= seen:
        raise ValueError("TRACE_OMITTED_ELIGIBILITY")
    return selections


@dataclass(frozen=True)
class Position:
    units: Decimal
    cost: Decimal
    day: date
    venue: str | None
    stop: Decimal | None
    target: Decimal | None


def _exit(position, mark, day):
    if day - position.day >= timedelta(days=60):
        return mark.opening
    if position.stop is not None:
        if mark.opening <= position.stop or mark.opening >= position.target:
            return mark.opening
        # Daily bars cannot identify which barrier came first.
        if mark.low <= position.stop:
            return position.stop
        if mark.high >= position.target:
            return position.target
    return None


def _comparison(parsed, signals, stress):
    initial, dates, marks, tri, split, flows, _ = parsed
    marks_by_day = dict(zip(dates, marks))
    remaining_signals = iter(sorted(signals))
    next_signal = next(remaining_signals, None)
    cash, pending, dated_sales, receivables, held = initial, {}, {}, {}, {}
    path, exposures = [], []
    turnover = fees = taxes = D(0)
    fund_units, unit_value = initial, D(1)
    cash_control, tri_units = initial, initial / tri[0]
    action_count = 0
    gross_dividends = dividend_tax = D(0)
    dated_settlement_sales = 0
    buys = sales = capacity_skips = overlapping = absent_marks = 0
    for index, (day, prices) in enumerate(zip(dates, marks)):
        cash += pending.pop(index, D(0)) + receivables.pop(day, D(0))
        # A calendar-day gap is not extended into a fresh instruction. Use
        # the previous session or an observation between the two sessions.
        previous = dates[index-1] if index else None
        latest = None
        while next_signal is not None and next_signal < day:
            latest = next_signal
            next_signal = next(remaining_signals, None)
        selections = signals.get(latest) or []
        # Shared opening capital excludes unsettled sale proceeds. Positions
        # still held at the open need a mark to bound exposure and size.
        if any(key not in prices or prices[key].venue != p.venue for key,p in held.items()):
            raise ValueError("MISSING_POSITION_MARK")
        prior_marks = marks_by_day.get(previous, {})
        equity = cash + sum(pending.values()) + sum(dated_sales.values()) + sum(receivables.values()) + sum(p.units * prior_marks[k].close for k,p in held.items())
        for key, position in held.items():
            mark = prices[key]
            dividend = mark.dividend
            if dividend:
                gross = position.units * dividend.gross_per_share
                tax = gross * dividend.tax_rate
                due = dividend.settlement_day
                receivables[due] = receivables.get(due, D(0)) + gross-tax
                gross_dividends += gross
                dividend_tax += tax
            after, before = mark.share_ratio
            if after != before:
                units, fractional = divmod(position.units * after, before)
                if fractional:
                    raise ValueError("FRACTIONAL_ENTITLEMENT_REQUIRES_SETTLEMENT")
                held[key] = replace(position, units=units, stop=position.stop*before/after,
                                    target=position.target*before/after)
                action_count += 1
        held_at_open = set(held)
        for key, venue, observed, reference, stop, target in selections:
            if key in held_at_open:
                overlapping += 1
                continue
            mark = prices.get(key)
            if mark is None:
                absent_marks += 1
                continue
            stock = stop is not None
            if stock:
                origin = marks_by_day.get(observed, {}).get(key)
                if (origin is None or origin.venue != venue or mark.venue != venue
                        or abs(origin.close - reference) > D(".01")):
                    absent_marks += 1
                    continue
                # An intervening action invalidates the original per-share entry levels.
                if any(key not in row or row[key].share_ratio != (1, 1)
                       for row in marks[bisect_right(dates, observed):index+1]):
                    capacity_skips += 1
                    continue
            price = mark.opening
            if stock and not stop < price < target:
                capacity_skips += 1
                continue
            friction = D(mark.buy_bps + stress) / BPS
            reserve = equity * D(".20")
            liquidity = mark.prior_turnover * D(".01")
            size = min(max(D(0), cash-reserve)/(1+friction), liquidity, equity * (D(".10") if stock else D(".20")))
            units = (size / price).quantize(D("1") if stock else D(".000001"), rounding=ROUND_DOWN)
            if units <= 0 or len(held) >= 5:
                capacity_skips += 1
                continue
            principal = units * price
            cost = principal * (1+friction)
            cash -= cost
            fees += cost-principal
            turnover += principal
            held[key] = Position(units, cost, day, venue, stop, target)
            buys += 1
        for key, position in list(held.items()):
            mark = prices[key]
            price = _exit(position, mark, day)
            if price is None:
                continue
            gross = position.units * price
            # Delayed exit is observable. Do not imply an executable fill
            # when the previously known liquidity cap cannot absorb it.
            if gross > mark.prior_turnover * D(".01"):
                capacity_skips += 1
                continue
            age = (day - position.day).days
            load = mark.exit_load_bps if age < mark.exit_load_days else 0
            charge = gross * D(mark.sell_bps + stress + load) / BPS
            rate = mark.short_tax_bps if age < mark.short_tax_days else mark.long_tax_bps
            tax = max(D(0), gross-charge-position.cost) * D(rate) / BPS
            net = gross-charge-tax
            if mark.sale_cash_date:
                due = mark.sale_cash_date
                dated_sales[due] = dated_sales.get(due,D(0)) + net
                dated_settlement_sales += 1
            else:
                due_index = index + mark.settlement
                pending[due_index] = pending.get(due_index,D(0)) + net
            fees += charge
            taxes += tax
            turnover += gross
            del held[key]
            sales += 1
        cash += dated_sales.pop(day,D(0))
        invested = sum(p.units * prices[k].close for k,p in held.items())
        wealth = cash + sum(pending.values()) + sum(dated_sales.values()) + sum(receivables.values()) + invested
        unit_value = wealth / fund_units
        flow = flows[index]
        cash += flow
        cash_control += flow
        tri_units += flow / tri[index]
        if cash < 0 or cash_control <= 0 or tri_units <= 0 or wealth+flow <= 0:
            raise ValueError("CASH_FLOW_REQUIRES_UNAVAILABLE_CAPITAL")
        fund_units += flow/unit_value
        path.append(float(initial * unit_value))
        exposures.append(float(invested/(wealth+flow)))
    cash_benchmark = [float(initial)] * len(dates)
    tri_benchmark = [float(initial * value / tri[0]) for value in tri]
    def stats(start, stop):
        return {name:history.metrics(values[start:stop],dates[start:stop])
                for name,values in (("replay",path),("hold_cash",cash_benchmark),("gross_tri",tri_benchmark))}
    return {"extra_cost_bps_per_side":stress,"full":stats(0,len(dates)),
            "reconciled_position_actions":action_count,"net_external_flow":float(sum(flows)),
            "ending_wealth":round(float(wealth+flows[-1]),2),"ending_cash_control":round(float(cash_control),2),
            "ending_tri_control":round(float(tri_units*tri[-1]),2),
            "chronological_reference":stats(0,split),"held_out":stats(split-1,len(dates)),
            "buys":buys,"sales":sales,"open_positions":len(held),"cash_unsettled":round(float(sum(pending.values())+sum(dated_sales.values())),2),
            "dated_settlement_sales":dated_settlement_sales,
            "turnover":round(float(turnover),2),"charges":round(float(fees),2),"scenario_tax":round(float(taxes),2),
            "gross_dividends":round(float(gross_dividends),2),"scenario_dividend_tax":round(float(dividend_tax),2),
            "dividend_receivable":round(float(sum(receivables.values())),2),
            "mean_exposure_percent":round(mean(exposures)*100,4),"capacity_skips_or_delays":capacity_skips,
            "overlapping_signals_skipped":overlapping,"missing_entry_marks":absent_marks}


def _observations(db, dates):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='final_action_day'").fetchone():
        return {}
    rows = db.execute("""SELECT observed_day,captured_at,evidence FROM final_action_day
        WHERE policy IN (?,?) AND observed_day BETWEEN ? AND ?
        ORDER BY observed_day,CASE WHEN policy=? THEN 1 ELSE 0 END""",
        (audit.VERSION,audit.COMPLETE_TRACE_POLICY,dates[0].isoformat(),dates[-1].isoformat(),audit.COMPLETE_TRACE_POLICY))
    return {date.fromisoformat(row["observed_day"]):_signals(row) for row in rows}


def replay(corpus, connect, today):
    parsed = _parse(corpus, today)
    dates = parsed[1]
    with closing(connect()) as db:
        observations = _observations(db, dates)
    usable = [values for values in observations.values() if values is not None]
    result = {"methodology":VERSION,"qualified":False,"notice":NOTICE,
              "eligible_trace_days":len(usable),"explicit_no_signal_days":sum(not x for x in usable),
              "missing_session_trace_days":sum(observations.get(day) is None for day in dates),
              "sessions":len(dates),"benchmark":parsed[-1],"evaluation_start":dates[parsed[4]].isoformat()}
    # Preserve no-action and missingness denominators. A simulation without
    # an observed eligible decision cannot establish a trade comparison.
    if not any(usable):
        return {**result,"status":"AWAITING_ELIGIBLE_AS_ISSUED_DECISIONS"}
    return {**result,"status":"DESCRIPTIVE_AS_ISSUED_REPLAY",
            "cost_sensitivity":[_comparison(parsed,observations,cost) for cost in (0,15,30)]}


def read(connect, path=PATH):
    result = {"methodology":VERSION,"qualified":False,"notice":NOTICE}
    if not history.permitted():
        return {**result,"status":"DISABLED_OR_NOT_AUTHORIZED"}
    try:
        key = history._file_key(path)
        with closing(connect()) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='policy_replay_result'").fetchone():
                row = db.execute("SELECT payload FROM policy_replay_result WHERE id=1 AND file_key=?",(key,)).fetchone()
                if row:
                    value = json.loads(row[0])
                    if (value.get("methodology")==VERSION and value.get("qualified") is False
                            and value.get("calculation_version")==CALCULATION_VERSION):
                        return value
    except FileNotFoundError:
        return {**result,"status":"AWAITING_AUTHORIZED_EXECUTION_CORPUS"}
    except (OSError,ValueError,TypeError,AttributeError):
        return {**result,"status":"EXECUTION_CORPUS_UNAVAILABLE"}
    return {**result,"status":"AWAITING_REPLAY"}


def refresh(connect, instant, path=PATH):
    if not history.permitted():
        return False
    try:
        key = history._file_key(path)
        today = instant.astimezone(IST).date()
        cached = read(connect,path)
        if cached.get("evaluated_on")==today.isoformat():
            return cached.get("status")=="DESCRIPTIVE_AS_ISSUED_REPLAY"
        raw = bounded_read(path,history.MAX_BYTES)
        if history._file_key(path) != key:
            return False
    except (OSError,ValueError):
        return False
    try:
        result = replay(json.loads(raw,object_pairs_hook=_unique),connect,today)
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):
        result = {"methodology":VERSION,"qualified":False,"notice":NOTICE,"status":"INVALID_OR_INCOMPLETE_REPLAY_EVIDENCE"}
    result["corpus_sha256"] = sha256(raw).hexdigest()
    result["calculation_version"] = CALCULATION_VERSION
    result["evaluated_on"] = today.isoformat()
    with closing(connect()) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS policy_replay_result(id INTEGER PRIMARY KEY CHECK(id=1),file_key TEXT,payload TEXT)")
        db.execute("INSERT OR REPLACE INTO policy_replay_result VALUES(1,?,?)",(key,json.dumps(result,allow_nan=False)))
    return result["status"]=="DESCRIPTIVE_AS_ISSUED_REPLAY"


def _unique(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError("DUPLICATE_EXECUTION_FIELD")
        result[key] = value
    return result
