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

def cached_reports(connect,identities,instant):
    from . import automatic_company_evidence as cache
    from .qsa_functional import provider_report
    from datetime import timedelta
    if not identities or not cache.permitted():return {}
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='automatic_company_evidence'").fetchone():return {}
        # At most 100 requested exact public issuers. Query only these identities.
        ids=sorted(identities)[:100]
        marks=",".join("?" for _ in ids)
        result={}
        for r in db.execute("SELECT isin,payload FROM automatic_company_evidence WHERE status IN ('AVAILABLE','PARTIAL') AND isin IN ("+marks+") AND attempted_at BETWEEN ? AND ?",(*ids,(instant-timedelta(hours=24)).isoformat(),instant.isoformat())):
            try:
                v=provider_report(json.loads(r["payload"]),r["isin"],instant)
                if v.get("sections"):result[r["isin"]]=v
            except (ValueError,TypeError,KeyError,AttributeError):continue
        return result

def sensitivity(annual,report,isin,instant):
    from . import integrated_valuation as iv, qsa_financial_reconciliation as recon, publisher_integration as pub, nse_financial_filings as filings
    from .qsa_functional import fresh,provider_report
    from .valuation_scenarios import pv
    today=instant.astimezone(ZoneInfo("Asia/Kolkata")).date()
    try:
        if (not recon.valid_annual(annual,isin,today) or annual.get("audit_opinion") in recon.BAD_AUDIT_OPINIONS
            or not fresh(annual.get("retrieved_at"),instant,30*24)):return None
        alternate=annual.get("acquisition_method")==pub.VERSION
        if not alternate and not filings.permitted():return None
        report=provider_report(report,isin,instant)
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
                "normalized_section_sha256":digest,"reported_cash_adjustment_cr":v["change in wc"],"unit":"INR_CRORE"},
            "models":{"FCFF":{"cash_base_cr":round(base,4),"scenarios":scenarios,"notice":NOTICE}},"notice":NOTICE}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,OSError):return None
