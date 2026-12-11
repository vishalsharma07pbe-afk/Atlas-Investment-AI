"""Exact public issuer fiscal statement observations, separate from valuation approval.

Current supported layout: Reliance consolidated annual statement pages.
No invented zero, no inferred gross capex from net investing flows, no
automatic publication/permissions, no promotion to signed valuation inputs.
"""
from datetime import date,datetime,timedelta
from decimal import Decimal
import re
from .nse_financial_filings import number,annual_period
from .valuation_scenarios import pv

VERSION="ISSUER-FISCAL-PDF-1"
STATUS="ISSUER_PDF_FISCAL_CASH_RESEARCH_ONLY"
ISIN="INE002A01018"
# Exact verified official source candidate; receipt still requires existing grant.
URL="https://www.ril.com/ar2025-26/pdf/07_RIL_IAR_2025-26_Consolidated_22-05-26.pdf"
NOTICE=("Historical operating EBIT arithmetic before associate profit, historical effective tax, "
        "reported gross capital purchases and reconciled working-capital cash adjustments. "
        "Illustrative cash streams, not enterprise/equity value, WACC, per-share price or recommendation.")
def flat(text):return " ".join(text.split()).casefold()

def pair_rows(text,label,*,note=False):
    """Two explicit comparative columns; optional note reference is not a fact."""
    matches=[]
    for line in text.splitlines():
        line=" ".join(line.split())
        if not line.casefold().startswith(label.casefold()+" "):continue
        rest=line[len(label):].strip().split()
        if note:
            if len(rest)!=3 or not re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,2})?",rest[0]):raise ValueError("FISCAL_NOTE_COLUMN")
            rest=rest[1:]
        if len(rest)!=2:raise ValueError("FISCAL_COLUMN_WIDTH")
        matches.append(tuple(number(v) for v in rest))
    if len(matches)!=1:raise ValueError("FISCAL_ROW")
    return matches[0]

def fiscal_reliance(audit,income,cash,today):
    """Parse both year columns and reconcile both; page selection is fixed to the reviewed layout."""
    if any(not isinstance(x,str) or not 0<len(x)<=200000 for x in (audit,income,cash)):raise ValueError("FISCAL_TEXT")
    a,i,k=map(flat,(audit,income,cash))
    if not all(x in a for x in ("independent auditor","reliance industries limited","we have audited","consolidated","true and fair view")) or any(x in a for x in ("qualified opinion","adverse opinion","disclaimer of opinion")):raise ValueError("FISCAL_AUDIT")
    years=re.findall(r"for the year ended 31(?:st)?\s+march,?\s*(20\d{2})",i)
    if len(set(years))!=1:raise ValueError("FISCAL_YEAR")
    year=int(years[0]);period=date(year,3,31)
    header=f"{year-1}-{str(year)[2:]} {year-2}-{str(year-1)[2:]}"
    if (not annual_period(period,today) or header not in i or header not in k
            or f"31st march, {year}" not in k and f"31 march, {year}" not in k
            or not all("reliance industries limited" in t and "consolidated statement of" in t and "in crore" in t for t in (i,k))
            or "consolidated statement of profit and loss" not in i or "consolidated statement of cash flows" not in k
            or f"31st march, {year}" not in a and f"31 march, {year}" not in a):raise ValueError("FISCAL_SCOPE")
    values={}
    for key,label,n in (
      ("revenue","Revenue from Operations",True),("other_income","Other Income",True),("total_income","Total Income",False),
      ("expenses","Total Expenses",False),("finance_cost","Finance Costs",True),("depreciation","Depreciation / Amortisation and Depletion Expense",True),
      ("pretax","Profit Before Share of Profit / (Loss) of Associates / Joint Ventures and Tax",False),
      ("current_tax","Current Tax",True),("deferred_tax","Deferred Tax",True),("profit_after_tax","Profit After Tax",False),
      ("associate_profit","Share of Profit / (Loss) of Associate and Joint Ventures",False),("net_profit","Profit for the year",False)):
        values[key]=pair_rows(income,label,note=n)
    for key,label in (
      ("cash_depreciation","Depreciation / Amortisation and Depletion Expense"),("cash_finance","Finance Costs"),
      ("before_wc","Operating Profit before Working Capital Changes"),("receivables","Trade and Other Receivables"),
      ("inventory","Inventories"),("payables","Trade and Other Payables"),("cash_generated","Cash Generated from Operations"),
      ("tax_paid","Taxes Paid (Net)"),("operating_cash","Net Cash Flow from Operating Activities *"),
      ("gross_capex","Expenditure for Property, Plant and Equipment, Spectrum and Other Intangible Assets")):
        values[key]=pair_rows(cash,label)
    # Explicit second subtotal must be within the WC section, not the preceding noncash adjustments.
    parts=re.split(r"(?im)^\s*Operating Profit before Working Capital Changes\s+[^\n]+$",cash)
    if len(parts)!=2:raise ValueError("FISCAL_WC_SECTION")
    section=re.split(r"(?im)^\s*Cash Generated from Operations\s+[^\n]+$",parts[1])
    if len(section)!=2:raise ValueError("FISCAL_WC_SECTION")
    values["wc_total"]=pair_rows(section[0],"Sub-Total")
    # Each labelled component must occur inside the exact subtotal block.
    for label,key in (("Trade and Other Receivables","receivables"),("Inventories","inventory"),("Trade and Other Payables","payables")):
        if pair_rows(section[0],label)!=values[key]:raise ValueError("FISCAL_WC_SCOPE")
    # Exact two-column identities prevent using a prior-year value or silently mixing scopes.
    out=[]
    for n in (0,1):
        v={key:amounts[n] for key,amounts in values.items()}
        if (v["revenue"]<=0 or v["pretax"]<=0 or v["finance_cost"]<0 or v["depreciation"]<0 or v["gross_capex"]>=0 or v["tax_paid"]>0
                or v["revenue"]+v["other_income"]!=v["total_income"]
                or v["total_income"]-v["expenses"]!=v["pretax"]
                or v["pretax"]-v["current_tax"]-v["deferred_tax"]!=v["profit_after_tax"]
                or v["profit_after_tax"]+v["associate_profit"]!=v["net_profit"]
                or v["cash_depreciation"]!=v["depreciation"] or v["cash_finance"]!=v["finance_cost"]
                or v["receivables"]+v["inventory"]+v["payables"]!=v["wc_total"]
                or v["before_wc"]+v["wc_total"]!=v["cash_generated"]
                or v["cash_generated"]+v["tax_paid"]!=v["operating_cash"]):raise ValueError("FISCAL_RECONCILIATION")
        tax=v["current_tax"]+v["deferred_tax"]
        if not 0<=tax<=v["pretax"]:raise ValueError("FISCAL_TAX")
        ebit=v["pretax"]+v["finance_cost"]-v["other_income"]
        candidate=ebit*(1-tax/v["pretax"])+v["depreciation"]+v["gross_capex"]+v["wc_total"]
        out.append({**{key:float(x) for key,x in v.items()},"historical_tax_rate":float(tax/v["pretax"]),
                   "operating_ebit_arithmetic_cr":float(ebit),"fcff_arithmetic_cr":float(candidate)})
    return {"methodology":VERSION,"status":STATUS,"isin":ISIN,"period":period.isoformat(),"scope":"CONSOLIDATED",
            "units":"INR_CRORE","audit_opinion":"ISSUER_PUBLISHED_AUDITOR_REPORT_UNMODIFIED_RESEARCH_ONLY",
            "facts":out[0],"prior_year_facts":out[1],"qualified":False}

def sensitivity(receipt,today,annuals=()):
    """Read only from fresh scope-checked publisher receipts supplied by select()."""
    try:
        v=receipt["observation"];facts=v["facts"];period=date.fromisoformat(v["period"])
        if (receipt["publisher"]!="RELIANCE" or receipt["identity"]!=ISIN or receipt["objective"]!="ANNUAL_AUDITED"
                or receipt["status"]!=STATUS or receipt.get("qualified") is not False or receipt["url"]!=URL
                or v["methodology"]!=VERSION or v["status"]!=STATUS or v["isin"]!=ISIN or v["qualified"] is not False
                or v["scope"]!="CONSOLIDATED" or v["units"]!="INR_CRORE" or not annual_period(period,today)
                or not re.fullmatch(r"[a-f0-9]{64}",receipt["sha256"])):return None
        from . import quant_stock_review as q, qsa_financial_reconciliation as recon
        for annual in annuals:
            if annual.get("period","")>v["period"]:return None
            if annual.get("period")!=v["period"]:continue
            if annual.get("audit_opinion") in recon.BAD_AUDIT_OPINIONS:return None
            native=recon.facts(annual)
            for k,field in (("REVENUE","revenue"),("NET_PROFIT","net_profit"),("OPERATING_CASH_FLOW","operating_cash")):
                if k in native and abs(native[k]-facts[field])>1:return None
            leaves=q.obj(q.obj(annual.get("cash_flow_ytd")).get("reported_components_cr"))
            for k,field in (("working_capital_cash_adjustment_cr","wc_total"),("depreciation_amortisation_cr","depreciation")):
                if q.num(leaves.get(k)) and abs(leaves[k]-facts[field])>1:return None
        keys=("pretax","finance_cost","other_income","current_tax","deferred_tax","depreciation","gross_capex","wc_total","fcff_arithmetic_cr")
        if not all(q.num(facts.get(k)) for k in keys) or facts["pretax"]<=0 or facts["gross_capex"]>=0 or facts["depreciation"]<0 or facts["finance_cost"]<0:return None
        tax=(facts["current_tax"]+facts["deferred_tax"])/facts["pretax"]
        if not 0<=tax<=1:return None
        base=(facts["pretax"]+facts["finance_cost"]-facts["other_income"])*(1-tax)+facts["depreciation"]+facts["gross_capex"]+facts["wc_total"]
        if base<=0 or not q.num(base) or abs(base-facts["fcff_arithmetic_cr"])>.00001:return None
        cases=[]
        for name,g,d,t in (("LOW",-5,16,2),("MIDDLE",0,13,3),("HIGH",5,10,4)):
            result=pv(base,g/100,d/100,t/100)
            cases.append({"case":name,"growth_percent":g,"discount_percent":d,"terminal_growth_percent":t,
                          "discounted_cash_stream_cr":result["hypothetical_cash_stream_pv_cr"]})
        return {"methodology":VERSION,"status":"HISTORICAL_CASH_INPUT_SENSITIVITY","fiscal_period":v["period"],
                "source_sha256":receipt["sha256"],"source_url":receipt["url"],"qualified":False,"independently_reviewed":False,
                "models":{"FCFF":{"cash_base_cr":round(base,4),"scenarios":cases,"notice":NOTICE}},"notice":NOTICE}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError):return None
