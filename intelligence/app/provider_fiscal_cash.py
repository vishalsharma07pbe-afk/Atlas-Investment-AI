"""Cross-source fiscal FCFF arithmetic using authorized, matching annual observations.

Never change an issuer statement, fill a signed valuation packet, or replace
the original reported WC field. Require a complete, explicit provider WC
identity and matching cash and pre-tax figures in a current audited receipt.
"""
from contextlib import closing
from hashlib import sha256
from datetime import date
from zoneinfo import ZoneInfo
import json
from . import financial_strength as strength, quant_stock_review as q

VERSION="PROVIDER-FISCAL-CASH-1"
NOTICE=("Historical FCFF arithmetic sensitivity: issuer reported EBIT, tax, depreciation and gross capex, "
        "plus separately attributed provider WC cash adjustment. Matching fiscal scope and cash/profit totals "
        "are arithmetic corroboration, not independent accounting or capital review. No price target.")

def cash_report(report,isin,instant):
    """Validate the exact fiscal cash section, not unrelated company sections.

    Retained annual evidence is research-only at its original capture time,
    bounded by the existing annual archive policy; never refresh its vintage.
    """
    from . import automatic_company_evidence as cache
    from .qsa_functional import fresh
    if not cache.permitted() or not isinstance(report,dict) or report.get("isin")!=isin:
        return None
    if report.get("historical_cache_only") is True:
        captured=cache.annual_capture(report,isin,instant)
        if not captured or captured["retrieved_at"]!=report.get("retrieved_at"):
            return None
        report=captured
        hours=24*cache.ANNUAL_HISTORY_CACHE_DAYS
    else:
        hours=24
    data,source=strength._block(report,"cash_flow")
    if not data or not fresh(source.get("retrieved_at"),instant,hours):
        return None
    from datetime import datetime
    try:
        stamp=datetime.fromisoformat(source["retrieved_at"])
        latest=datetime.fromisoformat(report.get("last_refresh_at") or report["retrieved_at"])
        if latest.tzinfo is None or not stamp<=latest<=instant:
            return None
    except (TypeError,ValueError,KeyError,OverflowError):
        return None
    return {"isin":isin,"retrieved_at":source["retrieved_at"],
            "sections":{"cash_flow":report["sections"]["cash_flow"]},
            "historical_cache_only":report.get("historical_cache_only") is True}


def cached_reports(connect,identities,instant):
    from . import automatic_company_evidence as cache
    from datetime import datetime,timedelta
    if not identities or not cache.permitted():return {}
    # Preserve caller's output order rather than starving issuers by ISIN.
    ids=list(dict.fromkeys(identities))[:100]
    if not ids:return {}
    marks=",".join("?" for _ in ids)
    result={}
    conflicts=set()
    with closing(connect()) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('automatic_company_evidence','automatic_company_annual_archive')")}
        for table,stamp,hours in (
            ("automatic_company_evidence","attempted_at",24),
            ("automatic_company_annual_archive","retrieved_at",24*cache.ANNUAL_HISTORY_CACHE_DAYS)):
            if table not in tables:continue
            for r in db.execute("SELECT isin,payload FROM "+table+" WHERE isin IN ("+marks+") AND "+stamp+" BETWEEN ? AND ?",(*ids,(instant-timedelta(hours=hours)).isoformat(),instant.isoformat())):
                try:
                    raw=json.loads(r["payload"])
                    if table=="automatic_company_annual_archive" and raw.get("historical_cache_only") is not True:continue
                    v=cash_report(raw,r["isin"],instant)
                    if not v:continue
                    key=r["isin"]
                    previous=result.get(key)
                    observed=datetime.fromisoformat(v["retrieved_at"])
                    prior=datetime.fromisoformat(previous["retrieved_at"]) if previous else None
                    if prior is None or observed>prior:
                        result[key]=v
                        conflicts.discard(key)
                    elif observed==prior and v["sections"]!=previous["sections"]:
                        conflicts.add(key)
                except (ValueError,TypeError,KeyError,AttributeError,OverflowError):continue
    return {k:v for k,v in result.items() if k not in conflicts}


def sensitivity(annual,report,isin,instant):
    from . import integrated_valuation as iv, qsa_financial_reconciliation as recon, publisher_integration as pub, nse_financial_filings as filings
    from .qsa_functional import fresh
    from .valuation_scenarios import pv
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    try:
        if (not recon.valid_annual(annual,isin,today) or annual.get("audit_opinion") in recon.BAD_AUDIT_OPINIONS
            or not fresh(annual.get("retrieved_at"),instant,30*24)):return None
        alternate=annual.get("acquisition_method")==pub.VERSION
        if not alternate and not filings.permitted():return None
        report=cash_report(report,isin,instant)
        if not report:return None
        data,source=strength._block(report,"cash_flow")
        if not data:return None
        period=annual["period"][:7]
        names=("profit before tax","income before wc changes","change in assets","change in liabilities","change in wc","cash flow from operations")
        leaves={name:strength._values(data,"detail_rows",name,today) for name in names}
        if any(not v or max(v)!=period for v in leaves.values()):return None
        v={k:series[period] for k,series in leaves.items()}
        if abs(v["change in assets"]+v["change in liabilities"]-v["change in wc"])>1:return None
        # Source-specific packet: read native reconciled cash and EBIT, but
        # never insert provider WC into the annual record or signed packet.
        packet=iv.source_bound_input_packet(annual,{},None,today,alternate=alternate)
        if not packet:return None
        cash=q.obj(packet.get("reported_annual_cash_inputs"));operating=q.obj(packet.get("reported_operating_candidates"));income=q.obj(packet.get("reported_annual_income"))
        pbt=income.get("profit_before_tax");tax=income.get("total_tax")
        ebit=operating.get("operating_ebit_arithmetic_candidate_cr")
        if (not all(q.num(x) for x in (pbt,tax,ebit,cash.get("operating_cash_cr"),cash.get("depreciation_cr"),cash.get("capex_cr")))
            or pbt<=0 or not 0<=tax<=pbt or cash["depreciation_cr"]<0 or cash["capex_cr"]<0
            or abs(pbt-v["profit before tax"])>1 or abs(cash["operating_cash_cr"]-v["cash flow from operations"])>1):return None
        # Require the provider's detailed and aggregate operating cash to agree.
        summary=strength._values(data,"rows","operating",today)
        if not summary or max(summary)!=period or abs(summary[period]-v["cash flow from operations"])>1:return None
        native_wc=operating.get("working_capital_cash_adjustment_cr")
        if native_wc is not None and (not q.num(native_wc) or abs(native_wc-v["change in wc"])>1):return None
        base=ebit*(1-tax/pbt)+cash["depreciation_cr"]-cash["capex_cr"]+v["change in wc"]
        if not q.num(base) or base<=0:return None
        scenarios=[]
        for case,g,d,t in (("LOW",-5,16,2),("MIDDLE",0,13,3),("HIGH",5,10,4)):
            calculated=pv(base,g/100,d/100,t/100)
            scenarios.append({"case":case,"growth_percent":g,"discount_percent":d,"terminal_growth_percent":t,"discounted_cash_stream_cr":calculated["hypothetical_cash_stream_pv_cr"]})
        digest=sha256(json.dumps({"data":data,"source":source},sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        return {"methodology":VERSION,"status":"HISTORICAL_CASH_INPUT_SENSITIVITY","fiscal_period":annual["period"],
            "source_sha256":annual["source_sha256"],"source_url":annual["source_url"],"qualified":False,"independently_reviewed":False,
            "provider_working_capital":{"provider":"UPSTOX","endpoint":source["endpoint"],"retrieved_at":source["retrieved_at"],
                "historical_cache_only":report["historical_cache_only"],"normalized_section_sha256":digest,"reported_cash_adjustment_cr":v["change in wc"],"unit":"INR_CRORE"},
            "models":{"FCFF":{"cash_base_cr":round(base,4),"scenarios":scenarios,"notice":NOTICE}},"notice":NOTICE}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError):return None
