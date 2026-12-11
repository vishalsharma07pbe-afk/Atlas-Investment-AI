"""Aggregate-only checks of the authenticated held-stock decision contract."""
from collections import Counter
from decimal import Decimal
from math import isfinite

SCOPE="OWNER_LOCAL_HELD_EQUITY_RESEARCH"
ROUTE="/api/v1/portfolio/held-stock-decisions"
ACTIONS={"HOLD_MONITOR","WAIT_BETTER_ENTRY","CONDITIONAL_ACCUMULATION","AVERAGE_GRADUALLY",
         "PAUSE_ADDITIONAL_INVESTMENT","PARTIAL_PROFIT_BOOKING","REDUCE_EXPOSURE","EXIT_REVIEW","INSUFFICIENT_EVIDENCE"}
ADDITIONS={"CONDITIONAL_ACCUMULATION","AVERAGE_GRADUALLY"}


def amount(mapping,key):
    value=mapping.get(key)
    return Decimal(str(value)) if type(value) in (int,float) and isfinite(value) else None


def close(left,right):
    if left is None or right is None:
        return left is None and right is None
    return abs(left-right)<=Decimal("0.0001")


def inspect_position(row,position,equity):
    action=row.get("primary_action")
    candidates=row.get("candidates",[])
    preferred=[c for c in candidates if c.get("preferred") is True]
    consistent=(len(candidates)==len(ACTIONS) and {c.get("action") for c in candidates}==ACTIONS and
                len(preferred)==1 and preferred[0].get("action")==action and
                preferred[0].get("status")=="SUPPORTED_CONDITIONAL_REVIEW")
    confidence=row.get("confidence",{})
    refs={r.get("id") for r in row.get("evidence_references",[])}
    causes=row.get("root_causes",[])
    checkpoint=row.get("checkpoint",{})
    evidence=(confidence.keys()=={"business_quality","evidence_reliability","valuation","entry_timing","action"}
              and all(isinstance(v,str) and v for v in confidence.values())
              and 1<=len(causes)<=3 and all(set(c.get("evidence",[]))<=refs for c in causes)
              and checkpoint.get("date_basis")=="EVENT_TRIGGERED" and bool(checkpoint.get("recovery_criteria")))
    info=row.get("position",{})
    quantity=amount(position,"quantity")
    average=amount(position,"average_cost")
    recorded=quantity*average if quantity is not None and average is not None and average>0 else None
    arithmetic=close(amount(info,"quantity"),quantity) and close(amount(info,"recorded_cost_inr"),recorded)
    price=row.get("price_plan",{})
    entry=price.get("entry") or {}
    levels=price.get("technical_observations") or {}
    coaching=row.get("coaching",{})
    observations=coaching.get("observations",[])
    events=checkpoint.get("dated_company_events",[])
    evidence &= (price.get("stop_loss_recommendation") is None and
                 (not levels or levels.get("kind")=="MONITORING_ONLY") and
                 bool(coaching.get("what_would_change_our_view")) and bool(coaching.get("do_nothing")) and
                 events==coaching.get("dated_company_events") and
                 all(f.get("period") and f.get("evidence") in refs for f in observations) and
                 all(f.get("event_date") and f.get("source") and len(f.get("source_sha256",""))==64 for f in events))
    prognoses=row.get("outlook",{})
    cases=prognoses.get("cases",[])
    calculation=row.get("averaging",{})
    baseline=calculation.get("no_addition_baseline",{})
    stages=calculation.get("stages_cumulative",[])
    allocation=amount(row,"capital_allocation_inr")
    risk=amount(row,"modeled_incremental_downside_inr")
    budget=allocation is not None and allocation>=0 and risk is not None and risk>=0
    mark=amount(info,"verified_mark_inr")
    if baseline:
        arithmetic &= amount(baseline,"whole_shares_added")==0 and close(amount(baseline,"gross_recorded_cost_inr"),recorded)
        arithmetic &= close(amount(baseline,"exposure_valuation_mark_inr"),mark)
        if quantity is not None and mark is not None:
            value=quantity*mark
            arithmetic &= (close(amount(baseline,"projected_holding_value_inr"),value) and
                           close(amount(baseline,"projected_equity_value_inr"),equity) and
                           close(amount(baseline,"projected_holding_weight_pct"),100*value/equity if equity else None))
    if stages:
        last=stages[-1]
        budget &= action in ADDITIONS and close(allocation,amount(last,"cash_required_inr")) and close(
            risk,amount(last,"incremental_downside_with_cost_buffer_inr"))
        evidence &= bool(entry) and prognoses.get("status")=="REVIEWED_CONDITIONAL_SCENARIOS"
        adverse=amount(calculation,"adverse_price_inr")
        upper=amount(entry,"upper_inr")
        for stage in stages:
            n=amount(stage,"whole_shares_added")
            added=amount(stage,"added_notional_inr")
            buffer=amount(stage,"stress_cost_buffer_inr")
            if None in (n,added,buffer,quantity,recorded,upper,adverse,equity,mark) or n<=0 or n!=n.to_integral_value():
                arithmetic=False
                continue
            gross=recorded+added
            shares=quantity+n
            exposure_mark=max(mark,upper)
            value=shares*exposure_mark
            total=equity-quantity*mark+value
            arithmetic &= (close(added,n*upper) and close(buffer,added*Decimal("0.01"))
                and close(amount(stage,"new_average_before_cost_inr"),gross/shares)
                and close(amount(stage,"break_even_with_cost_buffer_inr"),(gross+buffer)/shares)
                and close(amount(stage,"gross_pl_at_adverse_price_inr"),shares*adverse-gross)
                and close(amount(stage,"pl_at_adverse_after_cost_buffer_inr"),shares*adverse-gross-buffer)
                and close(amount(stage,"exposure_valuation_mark_inr"),exposure_mark)
                and close(amount(stage,"projected_holding_value_inr"),value)
                and close(amount(stage,"projected_equity_value_inr"),total)
                and close(amount(stage,"projected_holding_weight_pct"),100*value/total if total else None)
                and close(amount(stage,"incremental_downside_with_cost_buffer_inr"),n*max(upper-adverse,0)+buffer))
    else:
        budget &= allocation==0 and risk==0 and action not in ADDITIONS
    if cases:
        evidence &= [case.get("case") for case in cases]==["BEAR","BASE","BULL"]
        for case in cases:
            future=amount(case,"value_per_share_inr")
            if future is None or quantity is None:
                arithmetic=False
                continue
            arithmetic &= close(amount(case,"gross_position_pl_inr"),None if recorded is None else future*quantity-recorded)
            if mark:
                arithmetic &= close(amount(case,"return_from_current_mark_pct"),100*(future-mark)/mark)
    components={"decision_plans":1,"supported_thesis":row.get("thesis",{}).get("state") in
                {"IMPROVING","STABLE","WEAKENING","INVALIDATED"},
                "supported_cause":any(c.get("support") in {"SUPPORTED_EXPLANATION","CONFIRMED_EVIDENCE"} for c in causes),
                "entry_ranges":bool(entry),"target_ranges":bool(price.get("target")),
                "observed_pivot_checkpoints":bool(price.get("reversal_watch")),
                "matched_market_comparisons":"market_comparison" in refs,"matched_sector_comparisons":"sector_comparison" in refs,
                "price_risk_levels":price.get("risk_review_inr") is not None,"reviewed_scenarios":bool(cases),
                "staged_additions":bool(stages),"monitoring_checkpoints":bool(checkpoint),
                "financial_observations":bool(observations),"dated_company_event_checkpoints":bool(events),
                "technical_support_observations":levels.get("support_inr") is not None,
                "technical_resistance_observations":levels.get("resistance_inr") is not None,
                "stop_loss_recommendations":price.get("stop_loss_recommendation") is not None,
                "local_ai_challenges":row.get("local_independent_challenge",{}).get("status")=="LOCAL_EVIDENCE_CHALLENGE_AVAILABLE"}
    return consistent,arithmetic,budget,evidence,allocation or 0,risk or 0,components


def accept(request):
    source=request("/api/v1/portfolio/holdings")
    expected={r["id"]:r for r in source if r["asset_type"]=="EQUITY" and r["quantity"]>0}
    report=request(ROUTE)
    rows=report.get("holdings",[])
    prior=report.get("previous_revisions",[])
    portfolio=report.get("portfolio",{})
    current=report.get("status")=="CURRENT"
    checks={"contract":report.get("scope")==SCOPE and report.get("methodology")=="HELD-STOCK-DECISION-2" and report.get("research_only") is True,
            "current_revision":current,"all_held_equities":len(rows)==len(expected) and {row.get("holding_id") for row in rows}==expected.keys(),
            "action_consistency":True,"arithmetic":True,"shared_capital_and_risk":True,
            "evidence_and_checkpoints":True,"historical_owner_scope":True}
    components=Counter()
    actions=Counter()
    spent=modeled_risk=Decimal(0)
    for row in rows:
        position=expected.get(row.get("holding_id"))
        if row.get("primary_action") in ACTIONS:
            actions[row["primary_action"]]+=1
        if not current or not position:
            continue
        equity=amount(portfolio,"equity_value_inr") if portfolio.get("complete_mark_coverage") else None
        consistent,arithmetic,budget,evidence,allocation,risk,item=inspect_position(row,position,equity)
        checks["action_consistency"] &= consistent
        checks["arithmetic"] &= arithmetic
        checks["shared_capital_and_risk"] &= budget
        checks["evidence_and_checkpoints"] &= evidence
        spent+=allocation
        modeled_risk+=risk
        components.update(item)
    for total,key,budget in ((spent,"allocated_cash_inr","spendable_cash_inr"),
                            (modeled_risk,"allocated_risk_inr","modeled_incremental_risk_budget_inr")):
        reported=amount(portfolio,key)
        capacity=amount(portfolio,budget)
        checks["shared_capital_and_risk"] &= (total==0 and reported in (None,0)) if capacity is None else (
            close(reported,total) and total<=capacity and capacity>=0)
    if prior and type(prior[0].get("revision")) is int:
        previous=request(ROUTE+"/"+str(prior[0]["revision"]))
        checks["historical_owner_scope"] &= previous.get("scope")==SCOPE and previous.get("status")=="HISTORICAL_RESEARCH_ONLY"
    return {"runtime":"PASS" if expected and all(checks.values()) else "BLOCKED","checks":checks,"equity_positions":len(expected),
            "action_counts":actions,"supported_component_counts":components,"prior_revisions_visible":len(prior)}
