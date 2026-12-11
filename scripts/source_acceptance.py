"""Aggregate-only audit of the independent acquisition lanes.

No external traffic, no raw records, source URLs, credentials or owner data.
A source observation is not adjusted history, coverage or a qualified decision.
"""
from datetime import datetime,timezone
from pathlib import Path
import sys
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from intelligence.app.capability_evidence import summarize as capability_summary

OBJECTIVES=("ANNUAL_AUDITED","QUARTERLY_FILING","VALUATION_CAPITAL","SHARE_CAPITAL",
            "CORPORATE_ACTION","SCHEME_TER","SCHEME_HOLDINGS","SCHEME_MANDATE","BENCHMARK_TRI",
            "MARKET_CONTEXT","MACRO_NUMERIC","COMPANY_ANNOUNCEMENT","GOVERNANCE_FILING","INSIDER_DISCLOSURE","BULK_DEALS","BLOCK_DEALS","EXPIRY_CONTEXT")
CORE=("LARGE_CAP","MID_CAP","SMALL_CAP")
MANIFEST_STATES={"DISABLED_OR_RIGHTS_NOT_CONFIRMED","ACTIVE_DECLARATIONS","DECLARATIONS_EXPIRED",
                 "NO_DECLARATIONS","MANIFEST_MISSING","MANIFEST_INVALID","PUBLISHED_TERMS_SOURCES"}
def obj(v):return v if isinstance(v,dict) else {}
def rows(v):return [r for r in v if isinstance(r,dict)] if isinstance(v,list) else []
def count(v):return int(v) if type(v) is int and 0<=v<=10**12 else 0
def project3_diagnostics(overview,readiness):
    """Redacted scan funnel; current data depth is not adjusted-history acceptance."""
    venues={}
    continuity={row.get("section"):row for row in rows(overview.get("stock_session_research"))
                if row.get("section") in ("NSE","BSE") and row.get("qualified") is False}
    for venue in ("NSE","BSE"):
        sections=[r for r in rows(overview.get("sections")) if r.get("section")==venue]
        section=sections[0] if len(sections)==1 else {}
        result=obj(section.get("result"));coverage=obj(result.get("discovery_coverage"))
        status=next((v for v in ("READY","STALE","FAILED","PENDING","DISABLED") if section.get("status")==v),"UNAVAILABLE")
        skipped=obj(result.get("skipped"))
        # No identities, provider payloads, dates, errors or arbitrary keys.
        universe=rows(result.get("company_research_universe")) if status=="READY" else []
        hints=rows(result.get("replay_research_universe")) if status=="READY" else []
        features=[obj(r.get("multi_strategy_price")) for r in universe]
        venues[venue]={"section_status":status,
            "action_rescan_required":section.get("error_code")=="NEW_REPORTED_ACTION_RESCAN_REQUIRED",
            "matching_sessions":count(coverage.get("expected_session_count")),
            "verified_regular_calendar_tail_sessions":count(coverage.get("verified_regular_calendar_tail_sessions")),
            "annual_depth":count(result.get("annual_depth_count")),
            "current_company_candidates":len(universe),
            "current_replay_history_hints":len(hints),
            "adjusted_price_feature_samples":sum(f.get("adjustment_status")=="ADJUSTED" for f in features),
            "strict_calendar_matched_adjusted_features":sum(f.get("adjustment_status")=="ADJUSTED" and f.get("calendar_matched") is True for f in features),
            "action_exclusions":{k:count(skipped.get(k)) for k in
                ("RAW_CORPORATE_ACTION","ADJUSTED_ACTION_RECONCILIATION","POST_MARK_CORPORATE_ACTION")}}
        session = continuity.get(venue, {})
        coverage_states = ("AWAITING_CURRENT_SWEEP", "AWAITING_SESSION_HISTORY",
                           "PARTIAL_SESSION_COVERAGE", "SAMPLED_SESSION_COVERAGE_OBSERVED")
        state = next((label for label in coverage_states if session.get("state") == label), "UNAVAILABLE")
        venues[venue]["session_coverage"] = {"state": state, "matched": count(session.get("matched")),
            "locally_recent_sample": count(session.get("sampled")), "eligible": count(session.get("eligible")),
            "previous_session_retained": obj(session.get("previous")).get("qualification_eligible") is False}
    job_rows=rows(obj(readiness.get("research_jobs")).get("jobs"))
    jobs={}
    for key in ("SECTION:NSE","SECTION:BSE","STRATEGY_REPLAY","NSE_PLEDGE_FILINGS","NSE_FINANCIAL_FILINGS"):
        match=[x for x in job_rows if x.get("job")==key]
        row=match[0] if len(match)==1 else {}
        jobs[key]={"state":next((v for v in ("PENDING","RUNNING","PASS_COMPLETED","WAITING_EVIDENCE","DISABLED_OR_NOT_AUTHORIZED","FAILED","INTERRUPTED") if row.get("status")==v),"UNAVAILABLE"),
                   "interrupted_attempts":count(row.get("interrupted_attempts")),
                   "overdue_seconds":count(row.get("overdue_seconds"))}
    replay=obj(overview.get("strategy_validation"));model=obj(replay.get("price_model_diagnostics"))
    # One bounded redacted funnel for all remaining QSA dependencies. Never
    # emit arbitrary source reason strings, ISINs, raw values or review files.
    from collections import Counter
    # Stable public diagnostic vocabulary; no runtime-only HTTP dependency.
    FILING_FAILURES=("ACCESS_DENIED","RATE_LIMITED","PUBLISHER_UNAVAILABLE","HTTP_REJECTED","TRANSPORT_TIMEOUT","TRANSPORT_UNAVAILABLE","INDEX_INVALID_OR_INCOMPLETE","DOCUMENT_SCOPE_OR_RECONCILIATION_INVALID","FILING_REQUIRED_FIELDS_MASKED")
    from source_review_packet import QSA_REVIEW_CRITERIA,GAP_CODES
    native=obj(obj(obj(readiness.get("research_jobs")).get("official_company_acquisition")).get("lanes"))
    filings={}
    for lane in ("shareholding","annual","quarterly"):
        x=obj(native.get(lane));failures=obj(x.get("failure_counts"));attempts=obj(x.get("attempt_counts"))
        filings[lane]={"enabled":x.get("enabled") is True,"fresh_receipts":count(x.get("fresh_receipts")),
            "attempt_counts":{k:count(attempts.get(k)) for k in ("AVAILABLE","UNAVAILABLE","RUNNING")},
            "failure_counts":{k:count(failures.get(k)) for k in FILING_FAILURES if count(failures.get(k))}}
    domains=Counter();criteria=Counter();scores=0
    for r in list(obj(obj(overview.get("company_reports")).get("items")).values())[:500]:
        for s in rows(obj(obj(r).get("quantitative_factor_review")).get("listing_scores")):
            if s.get("qualified") is not False:continue
            scores+=1
            for d in rows(s.get("domains")):
                if d.get("domain") in ("SOLVENCY","BUSINESS_QUALITY","VALUATION","TECHNICAL","OWNERSHIP") and d.get("points") is None:domains[d["domain"]]+=1
                for x in rows(d.get("criteria")):
                    if x.get("status")=="MISSING" and isinstance(x.get("criterion"),str) and x["criterion"] in QSA_REVIEW_CRITERIA:criteria[x["criterion"]]+=1
    allowed=GAP_CODES|{"ANNUAL_FILING_REQUIRED","REVIEWED_SOURCE_BASIS_REQUIRED","SHARE_ACTION_RECONCILIATION_REQUIRED",
        "CONFLICTING_DILUTED_SHARE_EVIDENCE","CASH_DEBT_RECONCILIATION_REQUIRED","REVIEWED_ASSUMPTIONS_REQUIRED",
        "SCENARIO_INPUTS_INCOMPLETE","CONFLICTING_EXACT_ISSUER_EVIDENCE","CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE",
        "CONFLICTING_REPORTED_CAPITAL_ACTIONS","PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED","DOCUMENT_BOUND_PRICE_DATE_RECONCILIATION_REQUIRED"}
    valuation=Counter();reviews=Counter();packets=0
    for r in rows(obj(overview.get("investment_analyst")).get("stocks"))[:100]:
        v=obj(r.get("automated_valuation"));g=v.get("missing_dependencies",[])
        g=g if isinstance(g,list) else []
        valuation.update({x for x in [*g,v.get("reason")] if isinstance(x,str) and x in allowed})
        p=obj(v.get("source_bound_input_packet"))
        if p.get("status")=="OFFICIAL_ISSUER_INPUT_PACKET" and p.get("qualified") is False:
            packets+=1
            gaps=[x for k in ("missing_reviews","financial_sector_missing_reviews") for x in (p.get(k,[]) if isinstance(p.get(k),list) else [])]
            reviews.update({x for x in gaps if isinstance(x,str) and x in GAP_CODES})
    daily=obj(replay.get("daily_adjusted_history"))
    by_venue=obj(daily.get("venues")) if daily.get("methodology")=="QSA-DAILY-ADJUSTED-OBSERVATIONS-1" and daily.get("qualified") is False else {}
    for v in venues:
        venues[v]["full_daily_adjusted_replay_samples"]={k:count(obj(by_venue.get(v)).get(k)) for k in ("regular","official_special")}
    return {"venues":venues,"jobs":jobs,"filing_acquisition":filings,
            "factor_dependencies":{"listing_scores_evaluated":scores,"missing_domains":dict(domains),"missing_criteria":dict(criteria)},
            "valuation_dependencies":{"source_bound_input_packets":packets,"missing_dependencies":dict(valuation),"missing_reviews":dict(reviews)},
            "replay_sample_count":count(replay.get("sample_count")),
            "replay_new_action_withheld":count(replay.get("new_action_withheld_count")),
            "price_model_holdout_listings":count(model.get("observed_listings")),
            "qualified":False}


def project3_functional(overview,valid):
    # Distinct from strict evidence acceptance; only bounded aggregate output.
    f=obj(obj(overview.get("investment_analyst")).get("qsa_functional"))
    current=valid and f.get("methodology")=="ATLAS-QSA-FUNCTIONAL-1" and f.get("qualified") is False
    items=[r for r in rows(f.get("items"))[:500] if r.get("qualified") is False and r.get("exchange") in ("NSE","BSE")] if current else []
    positive=lambda r,k: type(r.get(k)) in (float,int) and 0<r[k]<=100
    counts={"current_listing_research":len(items),
        "partial_factor_outputs":sum(positive(r,"observed_weight") for r in items),
        "same_basis_ranked_listings":sum(type(r.get("comparison_rank")) is int and r["comparison_rank"]>0 for r in items),
        "reported_annual_metrics":sum(bool(rows(r.get("annual_metrics"))) for r in items),
        "reported_quarterly_metrics":sum(obj(r.get("quarterly")).get("status")=="REPORTED_QUARTERLY_COMPARISONS" for r in items),
        "reported_ownership":sum(obj(r.get("ownership")).get("status") in ("COMPARABLE_QUARTERS","LATEST_QUARTER_ONLY") for r in items),
        "reported_adjusted_technical":sum(any(d.get("domain")=="TECHNICAL" and positive(d,"observed_weight") for d in rows(r.get("domains"))) for r in items),
        "fiscal_cash_sensitivity":sum(obj(r.get("cash_sensitivity")).get("status")=="HISTORICAL_CASH_INPUT_SENSITIVITY" for r in items)}
    daily=[r for r in rows(f.get("daily_adjusted_samples"))[:100] if r.get("qualified") is False and r.get("exchange") in ("NSE","BSE") and r.get("observations")==253] if current else []
    counts.update({"nse_matched_daily_research":sum(r["exchange"]=="NSE" for r in daily),"bse_matched_daily_research":sum(r["exchange"]=="BSE" for r in daily)})
    statements = [r for r in rows(f.get("issuer_statements"))[:100] if r.get("qualified") is False] if current else []
    independent = {"audited_annual": sum(bool(obj(r.get("annual")).get("facts_cr")) for r in statements),
        "quarterly": sum(bool(obj(r.get("quarter")).get("facts_cr")) for r in statements),
        "fiscal_cash_sensitivity": sum(any(obj(r.get(k)).get("status") == "HISTORICAL_CASH_INPUT_SENSITIVITY" for k in ("cash_sensitivity","publisher_fiscal_fcff","provider_fiscal_fcff")) for r in statements),
        "fiscal_fcff":sum(any(obj(r.get(k)).get("status")=="HISTORICAL_CASH_INPUT_SENSITIVITY" and obj(obj(obj(r.get(k)).get("models")).get("FCFF")).get("scenarios") for k in ("cash_sensitivity","publisher_fiscal_fcff","provider_fiscal_fcff")) for r in statements),
        "fiscal_fcfe":sum(obj(r.get("cash_sensitivity")).get("status")=="HISTORICAL_CASH_INPUT_SENSITIVITY" and bool(obj(obj(obj(r.get("cash_sensitivity")).get("models")).get("FCFE")).get("scenarios")) for r in statements)}
    return {"methodology":"ATLAS-QSA-FUNCTIONAL-ACCEPTANCE-1","runtime":"PASS" if current else "BLOCKED",
            "observations":counts,"pending_samples":[k for k,v in counts.items() if not v],"qualified":False,
            "issuer_statement_observations":independent,"independent_certification":"NOT_CERTIFIED"}


def project3_acceptance(capabilities,valid):
    """Stock-only sample acceptance; unrelated fund and owner gaps never gate QSA.

    This is a local observation, not engineering certification or investment
    qualification. Only fixed capability names and bounded aggregate counts.
    """
    current=valid and capabilities.get("methodology")=="CAPABILITY-EVIDENCE-1" and capabilities.get("status")=="CURRENT_SAMPLE_AUDIT"
    stocks=obj(capabilities.get("stocks"))
    venues=obj(stocks.get("adjusted_technical_by_venue"))
    inputs={"NSE_ADJUSTED_HISTORY":obj(venues.get("NSE")),"BSE_ADJUSTED_HISTORY":obj(venues.get("BSE")),
            "AUDITED_FINANCIALS":obj(stocks.get("annual_financials")),
            "QUARTERLY_FINANCIALS":obj(stocks.get("quarterly_financials")),
            "ISSUER_OWNERSHIP":obj(stocks.get("ownership")),
            "FACTOR_SCORE":obj(stocks.get("conditional_factor_score")),
            "FCFF_FCFE":obj(stocks.get("conditional_valuation")),
            "PREDICTIVE_HOLDOUTS":obj(stocks.get("predictive_holdouts"))}
    checks={}
    for key,row in inputs.items():
        n=count(row.get("observations")) if current else 0
        conflicts=count(row.get("conflicts")) if current else 0
        state=("RUNTIME_REQUIRED" if not current else
               "CONFLICT_REVIEW_REQUIRED" if conflicts else
               "RESEARCH_SAMPLE_OBSERVED" if n and row.get("state")=="RESEARCH_SAMPLE_OBSERVED" and row.get("qualified") is False
               else "EVIDENCE_REQUIRED")
        checks[key]={"state":state,"observations":n,"conflicts":conflicts}
    pending=[key for key,value in checks.items() if value["state"]!="RESEARCH_SAMPLE_OBSERVED"]
    return {"methodology":"ATLAS-PROJECT-3-ACCEPTANCE-1",
            "runtime":"PASS" if current else "BLOCKED",
            "evidence_status":"SAMPLES_OBSERVED" if not pending else "BLOCKED",
            "checks":checks,"pending_evidence":pending,
            "independent_calibration":"NOT_CERTIFIED","investment_qualification":"NOT_CERTIFIED",
            "qualified":False}

def assess_sources(readiness,overview,archive):
    analyst=obj(overview.get("investment_analyst"))
    publisher=obj(analyst.get("trusted_publisher_recovery"))
    actions=obj(analyst.get("official_corporate_action_recovery"))
    macro=obj(obj(analyst.get("market_context")).get("indian_macro"))
    valid=(overview.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" and overview.get("enabled") is True
           and readiness.get("actionable_recommendations_enabled") is False
           and archive.get("scope")=="RAW_DAILY_RESEARCH_ONLY" and archive.get("live_market_data_connected") is False
           and isinstance(publisher.get("status"),str) and isinstance(actions.get("status"),str))
    lanes={}
    for venue in ("NSE","BSE"):
        matches=[r for r in rows(archive.get("exchanges")) if r.get("exchange")==venue]
        r=matches[0] if len(matches)==1 else {}
        totals={"successful_sessions":0,"matched_rows":0,"written_rows":0,"failed_sessions":0}
        for item in rows(r.get("sessions")):
            if item.get("status")=="SUCCESS":
                totals["successful_sessions"]+=count(item.get("sessions"))
                totals["matched_rows"]+=count(item.get("matched"))
                totals["written_rows"]+=count(item.get("written"))
            elif item.get("status")=="FAILED":totals["failed_sessions"]+=count(item.get("sessions"))
        totals["raw_overlap_conflict_sessions"]=sum(count(item.get("sessions")) for item in rows(r.get("failures")) if item.get("error_code")=="ARCHIVE_RAW_OVERLAP_CONFLICT")
        totals["artifact_revision_conflict_sessions"]=sum(count(item.get("sessions")) for item in rows(r.get("failures")) if item.get("error_code")=="ARCHIVE_ARTIFACT_REVISION_CONFLICT")
        totals["pending_registry_replay"]=count(r.get("pending_registry_replay"))
        state=("DIAGNOSTIC_UNAVAILABLE" if not r else "AUTHORIZATION_OR_CONFIGURATION_REQUIRED" if r.get("configured") is not True
               else "RAW_PRICE_RECONCILIATION_REQUIRED" if totals["raw_overlap_conflict_sessions"]
               else "ARCHIVE_REVISION_REVIEW_REQUIRED" if totals["artifact_revision_conflict_sessions"]
               else "REGISTRY_REPLAY_PENDING" if totals["pending_registry_replay"]
               else "ACCESS_OR_TRANSPORT_FAILURE" if r.get("blocked") is True
               else "RAW_SESSION_SAMPLE_OBSERVED" if totals["successful_sessions"] and totals["matched_rows"]
               else "ACQUISITION_FAILURE" if totals["failed_sessions"] else "AWAITING_ACQUISITION")
        lanes[venue+"_RAW_DAILY"]={"state":state,**totals}
    coverage=obj(publisher.get("objective_coverage"))
    # Emit the literal enum, never the response string, even if it matches.
    manifest=next((state for state in MANIFEST_STATES if publisher.get("manifest_status")==state),"UNKNOWN")
    for objective in OBJECTIVES:
        r=obj(coverage.get(objective))
        metrics={k:count(r.get(k)) for k in ("configured_roots","fresh_typed","partial_typed","receipt_only","failed","pending","stale")}
        state=("AUTHORIZATION_OR_CONFIGURATION_REQUIRED" if not metrics["configured_roots"]
               else "TYPED_SAMPLE_OBSERVED" if metrics["fresh_typed"]
               else "PARTIAL_EVIDENCE_REVIEW_REQUIRED" if metrics["partial_typed"]
               else "DOCUMENT_FORMAT_OR_IDENTITY_REVIEW" if metrics["receipt_only"]
               else "ACQUISITION_FAILURE" if metrics["failed"]
               else "STALE_EVIDENCE" if metrics["stale"] else "AWAITING_ACQUISITION")
        if publisher.get("status")=="UNAVAILABLE":state="DIAGNOSTIC_UNAVAILABLE"
        lanes[objective]={"state":state,**metrics}
    # Revoked or disabled sources cannot contribute stale observations.
    positive=sum(count(r.get("observations")) for r in rows(actions.get("windows")) if r.get("status")=="AVAILABLE") if actions.get("status")=="OBSERVATIONS_AVAILABLE" else 0
    lanes["NSE_CORPORATE_ACTIONS"]={"state":"POSITIVE_SAMPLE_OBSERVED" if positive else
        "AUTHORIZATION_OR_CONFIGURATION_REQUIRED" if actions.get("status")=="DISABLED_OR_NOT_AUTHORIZED" else
        "ACQUISITION_FAILURE" if any(r.get("status") in ("FAILED","UNAVAILABLE") for r in rows(actions.get("windows"))) else "AWAITING_POSITIVE_EVIDENCE",
        "positive_observations":positive}
    # Native acquisition is independent of the alternate-publisher manifest.
    # Report actual native receipt counts separately; neither a receipt nor a
    # provider snapshot certifies reconciled financial facts or fee identity.
    jobs=obj(readiness.get("research_jobs"))
    # Fixed worker states only: no URLs, errors or credential strings.
    worker_states={}
    for name in ("TRUSTED_PUBLISHER_RECOVERY","WATCH_OUTCOMES","COMPANY_EVIDENCE","SECTION:LARGE_CAP","SECTION:MID_CAP","SECTION:SMALL_CAP"):
        matches=[r for r in rows(jobs.get("jobs")) if r.get("job")==name]
        state=matches[0].get("status") if len(matches)==1 else None
        worker_states[name]=next((v for v in ("PENDING","RUNNING","PASS_COMPLETED","WAITING_EVIDENCE","DISABLED_OR_NOT_AUTHORIZED","FAILED","INTERRUPTED") if v==state),"UNAVAILABLE")
    native_company=obj(obj(jobs.get("official_company_acquisition")).get("lanes"))
    native_fund=obj(jobs.get("official_fund_acquisition"))
    local_tri=obj(native_fund.get("local_tri"))
    local_status=next((s for s in ("DISABLED_OR_NOT_AUTHORIZED","AWAITING_LOCAL_CSV","LOCAL_CSV_AVAILABLE") if local_tri.get("status")==s),"UNKNOWN")
    native={"local_tri":{"status":local_status,"valid_index_count":count(local_tri.get("valid_index_count")),
                         "invalid_count":count(local_tri.get("invalid_count")),
                         "core_categories":{k:{"observations":count(obj(obj(local_tri.get("core_categories")).get(k)).get("observations")),
                                                "validated":obj(obj(local_tri.get("core_categories")).get(k)).get("validated") is True}
                                            for k in CORE},"qualified":False},
            "filings":{k:{"enabled":obj(native_company.get(k)).get("enabled") is True,
                          "fresh_receipts":count(obj(native_company.get(k)).get("fresh_receipts"))}
                       for k in ("annual","quarterly","shareholding")},
            "mapped_ter_schemes":count(obj(native_fund.get("ter")).get("mapped_scheme_count")),
            "current_ter_schemes":count(obj(native_fund.get("ter")).get("current_scheme_count")),
            "tri_available_chunks":count(obj(native_fund.get("tri")).get("available_chunk_count")),
            "tri_expected_chunks":count(obj(native_fund.get("tri")).get("expected_chunk_count"))}
    # Report the actual acquisition funnel for the displayed watch set.
    # Missing diagnostic keys are unknown, not a zero-match result.
    watch=obj(obj(native_fund.get("ter")).get("watch_coverage"))
    keys=("target_count","mapped_count","current_count","unmapped_count","mapped_without_current_count")
    if all(type(watch.get(k)) is int and 0<=watch[k]<=1000 for k in keys):
        if (watch["target_count"]==watch["mapped_count"]+watch["unmapped_count"]
                and watch["mapped_count"]==watch["current_count"]+watch["mapped_without_current_count"]):
            native["ter_watch_coverage"]={k:watch[k] for k in keys}
    if "ter_watch_coverage" not in native:native["ter_watch_coverage"]=None
    macro_count=sum(r.get("status")=="REPORTED_OFFICIAL_OBSERVATION" and r.get("qualified") is False for r in rows(macro.get("items")))
    # Use exact existing analyst evidence gates instead of accepting a receipt.
    from local_research_acceptance import advanced_engine_acceptance
    advanced=advanced_engine_acceptance(overview,{})
    decisions={"macro_observations":macro_count,
               "fcff_fcfe":advanced.get("automated_valuation_acceptance")=="OBSERVED",
               "matched_ter":{k:count(obj(advanced.get("fund_matched_ter_counts")).get(k)) for k in CORE},
               "matched_mandate_tri":{k:count(obj(advanced.get("fund_matched_tri_counts")).get(k)) for k in CORE}}
    # No blanket pass from one lane. Corporate action documents are optional
    # alternatives to the independent positive NSE event lane.
    needed=("NSE_RAW_DAILY","BSE_RAW_DAILY","ANNUAL_AUDITED","QUARTERLY_FILING","SHARE_CAPITAL",
            "SCHEME_TER","SCHEME_HOLDINGS","SCHEME_MANDATE","BENCHMARK_TRI","MACRO_NUMERIC")
    observed={"TYPED_SAMPLE_OBSERVED","RAW_SESSION_SAMPLE_OBSERVED","POSITIVE_SAMPLE_OBSERVED"}
    sample=valid and all(lanes[k]["state"] in observed for k in needed) and positive>0 and macro_count>0
    capabilities=capability_summary(overview,datetime.now(ZoneInfo("Asia/Kolkata")).date())
    from intelligence.app.fund_local_evidence import COVERAGE_KEYS
    fund_tri_funnel={}
    if valid:
        for category in CORE:
            matches=[r for r in rows(overview.get("sections")) if r.get("section")==category and r.get("status")=="READY"]
            v=obj(obj(matches[0].get("result")).get("exact_tri_coverage")) if len(matches)==1 else {}
            if v.get("methodology")=="MF-EXACT-TRI-FUNNEL-1" and v.get("qualified") is False:
                fund_tri_funnel[category]={k:count(obj(v.get("counts")).get(k)) for k in COVERAGE_KEYS}
            else:fund_tri_funnel[category]={"state":"AWAITING_CURRENT_CATEGORY_SCAN"}
    # Count only populated exact-company observations, not an adapter or an empty receipt.
    finsight={k:0 for k in ("governance_issuers","insider_issuers","bulk_deal_issuers","block_deal_issuers","nse_announcement_issuers","nse_attachment_issuers","bse_attachment_issuers","signed_event_assessment_issuers","mature_model_outcomes")}
    if valid:
        import re
        for isin,r in list(obj(obj(overview.get("company_reports")).get("items")).items())[:500]:
            if not isinstance(isin,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",isin) or obj(r).get("isin")!=isin or obj(r).get("qualified") is not False:continue
            v=obj(obj(r).get("finsight_research"));groups=obj(obj(v.get("official_disclosures")).get("groups"))
            for objective,key in (("GOVERNANCE_FILING","governance_issuers"),("INSIDER_DISCLOSURE","insider_issuers"),("BULK_DEALS","bulk_deal_issuers"),("BLOCK_DEALS","block_deal_issuers"),("COMPANY_ANNOUNCEMENT","bse_attachment_issuers"),("COMPANY_ANNOUNCEMENT","nse_attachment_issuers")):
                receipts=rows(obj(groups.get(objective)).get("receipts"))
                matches=[x for x in receipts if x.get("isin")==isin and x.get("qualified") is False and isinstance(x.get("source_sha256"),str) and re.fullmatch(r"[a-f0-9]{64}",x["source_sha256"])]
                if objective in ("INSIDER_DISCLOSURE","BULK_DEALS","BLOCK_DEALS"):matches=[x for x in matches if rows(x.get("rows"))]
                elif objective=="GOVERNANCE_FILING":matches=[x for x in matches if isinstance(x.get("declarations"),dict) and type(x["declarations"].get("compliance_report")) is bool]
                else:matches=[x for x in matches if x.get("publisher")==("BSE" if key=="bse_attachment_issuers" else "NSE") and isinstance(x.get("document_date"),str) and isinstance(x.get("subject"),str) and bool(x["subject"].strip())]
                finsight[key]+=bool(matches)
            finsight["nse_announcement_issuers"]+=bool([x for x in rows(obj(v.get("official_announcement_leads")).get("events")) if x.get("isin")==isin and isinstance(x.get("source_sha256"),str) and re.fullmatch(r"[a-f0-9]{64}",x["source_sha256"])])
            reviewed=obj(obj(v.get("material_review")).get("independent_event_review"))
            finsight["signed_event_assessment_issuers"]+=bool([x for x in rows(reviewed.get("assessments")) if x.get("isin")==isin and x.get("qualified") is False and isinstance(x.get("review_sha256"),str) and re.fullmatch(r"[a-f0-9]{64}",x["review_sha256"])])
        model=obj(overview.get("finsight_prospective"))
        if model.get("methodology")=="FINSIGHT-PROSPECTIVE-1" and model.get("qualified") is False:finsight["mature_model_outcomes"]=count(obj(model.get("counts")).get("OBSERVED"))
    # Native receipts are not equivalent to reconciled facts. A disabled
    # optional lane is not a missing mandatory provider connection.
    for lane in lanes.values():
        lane["role"]="OPTIONAL_ACQUISITION_ROUTE"
    return {"methodology":"SOURCE-ACCEPTANCE-2","runtime":"PASS" if valid else "BLOCKED",
            "status":"CAPABILITY_AUDIT_COMPLETED" if valid else "SOURCE_DIAGNOSTIC_FAILED",
            "independent_source_coverage":"ALL_LANE_SAMPLES_OBSERVED" if sample else "NOT_ALL_LANE_SAMPLES_OBSERVED",
            "capabilities":capabilities,"project3_acceptance":project3_acceptance(capabilities,valid),
            "project3_diagnostics":project3_diagnostics(overview,readiness) if valid else {},
            "project3_functional":project3_functional(overview,valid),
            "finsight_observations":finsight,"fund_tri_funnel":fund_tri_funnel,"worker_states":worker_states,
            "prospective_sampling_diagnostics":{k:count(obj(obj(overview.get("finsight_prospective")).get("sampling_diagnostics")).get(k)) for k in ("IDENTITY_MISMATCH","INSUFFICIENT_HISTORY","ADJUSTED_SINGLE_SOURCE_HISTORY_REQUIRED","SESSION_RECONCILIATION_REQUIRED","ACTION_RECONCILIATION_REQUIRED","INVALID_HISTORY_RESPONSE","BACKEND_UNAVAILABLE","CURRENT_ANCHOR_REQUIRED","MODEL_SAMPLE_REQUIRED","VERIFIED","VERIFIED_WITH_OFFICIAL_SPECIAL")} if valid else {},
            "manifest_status":manifest,"expired_declarations":count(publisher.get("expired_declarations")),
            "lanes":lanes,"native_acquisition_observations":native,"decision_outputs":decisions,
            "adjusted_history_verified":False,"investment_qualification_verified":False,
            "verification_scope":{"adjusted_history":"NOT_CERTIFIED_BY_THIS_AUDIT","investment_qualification":"NOT_CERTIFIED_BY_THIS_AUDIT"},
            "notice":"Aggregate sample observations only. Permissions, complete coverage, adjustment basis, signed reviews and qualification remain separate."}

def collect_sources(request,*,prepare_review=None):
    readiness=request("/intelligence/api/v1/intelligence/data-readiness")
    overview=request("/intelligence/api/v1/intelligence/research/overview")
    archive=request("/api/v1/data-health/exchange-archive")
    report=assess_sources(readiness,overview,archive)
    if prepare_review is not None and report["runtime"]=="PASS":
        report["unsigned_review_preparation"]=prepare_review(overview)
    return report
