"""Source-linked issuer financial observations from authorized NSE archive links.

The exchange website index contract is not live verified. Accept a local public
link manifest or separately authorized candidate index discovery; no manual financial values,
guessed links, private data, or standalone/consolidated substitutions.
"""
from calendar import monthrange
from contextlib import closing
from datetime import date,datetime,timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import json
import os
import re
import stat
import httpx
from .nse_pledge_filings import ARCHIVE_HOSTS, Tables, fetch, complementary_available, filing_failure, record_filing_attempt
from . import audited_capital
from .replay_evidence import exact_isin
from .automatic_company_evidence import identify_priority, identify_sample
from .company_venues import collect

IST=ZoneInfo("Asia/Kolkata")
PATH=Path("/app/filing-reports/financial-links.json")
INDEX="https://www.nseindia.in/api/integrated-filing-results"
INDEX_METHOD="NSE-INTEGRATED-FINANCIAL-INDEX-1"
ANNUAL_INDEX_METHOD = "NSE-ANNUAL-INDEX-1"
ANNUAL_ARCHIVE_METHOD = "NSE-ANNUAL-ARCHIVE-MANIFEST-1"
ANNUAL_LEAD_METHOD = "NSE-ANNUAL-INDEX-LEAD-1"
INTERVAL=900
INDEX_PAGE_SIZE=40
INDEX_MAX_PAGES=4
MAX_BYTES=5_000_000
PARSER_REVISION=3
HISTORICAL_QUARTER_OFFSETS=(-12,-9,-6,-3,-15)
DECLARATION="Declaration of unmodified opinion or statement on impact of audit qualification"
PERIOD_START="Date of start of reporting period"
PERIOD_END="Date of end of reporting period"
SCOPE="Nature of report standalone or consolidated"
AUDITED="Whether results are audited or unaudited"
NOTICE=("Issuer-reported consolidated Ind-AS results from the supplied official exchange archive link. "
        "Quarter and financial-year-to-date figures are separate. Audit declaration is issuer-reported, not an independent "
        "reading of the signed audit report. Missing or newer filings are not excluded by this sample. "
        "Cross-source revenue is a comparison prompt; provider revenue definition and rounding may differ. No valuation or clearance.")

from .entitlement_registry import within_source_grant


def permitted():
    return within_source_grant("NSE_FINANCIAL_FILINGS") and os.getenv("ATLAS_NSE_FINANCIAL_FILINGS_ENABLED","false").lower()=="true" and os.getenv("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","false").lower()=="true"

def index_permitted():
    return permitted() and within_source_grant("NSE_FINANCIAL_INDEX") and os.getenv("ATLAS_NSE_FINANCIAL_INDEX_ENABLED","false").lower()=="true"

def valid_url(url):
    if not isinstance(url,str) or len(url)>300:return False
    p=urlsplit(url)
    return p.scheme=="https" and p.netloc in ARCHIVE_HOSTS and not p.query and not p.fragment and bool(
        re.fullmatch(r"/corporate/ixbrl/INTEGRATED_FILING_INDAS_[0-9]+_[0-9]{14}_iXBRL_WEB\.html",p.path))

def fresh_period(day,today):
    return day.month in (3,6,9,12) and day.day==monthrange(day.year,day.month)[1] and 0<=(today-day).days<=150

def manifest(payload,today,*,annual=False):
    if len(payload)>500000:raise ValueError("FINANCIAL_MANIFEST_SIZE")
    obj=json.loads(payload)
    if not isinstance(obj,list) or len(obj)>2000:raise ValueError("FINANCIAL_MANIFEST_SCHEMA")
    accepted_period = annual_period if annual else fresh_period
    result={}
    for r in obj:
        if not isinstance(r,dict) or set(r)!={"isin","period","url"} or not exact_isin(r["isin"]) or not valid_url(r["url"]):
            raise ValueError("FINANCIAL_MANIFEST_IDENTITY")
        day=date.fromisoformat(r["period"])
        if not accepted_period(day,today):raise ValueError("FINANCIAL_MANIFEST_PERIOD")
        if r["isin"] in result:raise ValueError("FINANCIAL_MANIFEST_DUPLICATE")
        result[r["isin"]]=(day,r["url"])
    return result

def read_manifest(today,path=PATH,*,annual=False):
    try:fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError:return {}
    with os.fdopen(fd,"rb") as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size>500000:raise ValueError("FINANCIAL_MANIFEST_FILE")
        raw=stream.read(500001)
        after=os.fstat(stream.fileno())
        if before.st_mtime_ns!=after.st_mtime_ns or before.st_size!=after.st_size or len(raw)!=after.st_size:
            raise ValueError("FINANCIAL_MANIFEST_CHANGED")
    return manifest(raw,today,annual=annual)

def number(raw):
    # Indian/western thousands separators and parenthesized negatives, no
    # currencies, blanks, dashes, scientific notation or inferred zero.
    if not isinstance(raw,str) or not re.fullmatch(r"(?:-?[0-9][0-9,]*(?:\.[0-9]{1,8})?|\([0-9][0-9,]*(?:\.[0-9]{1,8})?\))",raw):raise ValueError("FINANCIAL_NUMBER")
    negative=raw.startswith("(")
    text=raw.strip("()")
    integer=text.split(".")[0].lstrip("-")
    if "," in integer and not (re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+",integer) or re.fullmatch(r"[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}",integer)):
        raise ValueError("FINANCIAL_GROUPING")
    v=Decimal(text.replace(",",""))
    if abs(v)>Decimal("1e15"):raise ValueError("FINANCIAL_RANGE")
    return -v if negative else v

def day(raw):
    return datetime.strptime(raw,"%d-%m-%Y").date()

def pairs(table):
    return [(r[0],r[1]) for r in table if len(r)==2]

def field(table,label,width,*,allow_blank_heading=False):
    # Rendered exchange tables can include an explicit blank/ordinal cell.
    found=[]
    for r in table:
        if len(r)==width+1 and r[0]==label:found.append(r[1:])
        elif len(r)==width+2 and r[1]==label and re.fullmatch(r"[A-Za-z0-9(). ]{0,12}",r[0]):found.append(r[2:])
    if allow_blank_heading and len(found)==2 and found[0]==[""] and found[1]!=[""]:
        # The publisher renders the FX section heading and explicit fact
        # under the same label. Duplicate reported values stay ambiguous.
        return found[1]
    if len(found)!=1:raise ValueError("FINANCIAL_FIELD_AMBIGUOUS")
    return found[0]

METRICS={"revenue":"Revenue from operations","other_income":"Other income","total_income":"Total income",
         "expenses":"Total expenses","profit_before_tax":"Total profit before tax","total_tax":"Total tax expenses",
         "continuing_profit":"Net Profit Loss for the period from continuing operations","net_profit":"Total profit (loss) for period",
         "owners_profit":"Profit or loss, attributable to owners of parent"}

# Exact reported cash-flow leaves, not inferred aggregate investing flows.
# Keep the filing's signs: issuers use different outflow sign conventions.
CASH_COMPONENT_LABELS={
    "ppe_purchases_cr":"Purchase of property, plant and equipment",
    "investment_property_purchases_cr":"Purchase of investment property",
    "intangible_purchases_cr":"Purchase of intangible assets",
    "intangible_development_purchases_cr":"Purchase of intangible assets under development",
    "goodwill_purchases_cr":"Purchase of goodwill",
    "biological_asset_purchases_cr":"Purchase of biological assets other than bearer plants",
    "other_long_term_asset_purchases_cr":"Purchase of other long-term assets",
    "ppe_sale_proceeds_cr":"Proceeds from sales of property, plant and equipment",
    "debt_security_proceeds_cr":"Proceeds from issuing debentures notes bonds etc",
    "borrowing_proceeds_cr":"Proceeds from borrowings",
    "borrowing_repayments_cr":"Repayments of borrowings",
    "lease_payments_cr":"Payments of lease liabilities",
    # Never use aggregate dividends paid (which may include minority interests).
    "parent_dividends_paid_cr":"Dividends paid to owners of parent",
    "depreciation_amortisation_cr":"Adjustments for depreciation and amortisation expense",
    "investing_cash_cr":"Net cash flows from (used in) investing activities",
    "financing_cash_cr":"Net cash flows from (used in) financing activities",
    "fx_cash_effect_cr":"Effect of exchange rate changes on cash and cash equivalents",
    "cash_open_cr":"Cash and cash equivalents cash flow statement at beginning of period",
    "cash_close_cr":"Cash and cash equivalents cash flow statement at end of period",
    "cash_movement_cr":"Net increase (decrease) in cash and cash equivalents",
}

WORKING_CAPITAL_TOTALS = frozenset({"adjustments for changes in working capital",
    "total adjustments for changes in working capital", "total changes in working capital",
    "total working capital changes"})


def reported_working_capital_cash(table):
    """Read explicitly reported signed totals, not arbitrary component sums."""
    totals = {}
    for row in table:
        if len(row) == 2:
            label, value = row
        elif len(row) == 3 and re.fullmatch(r"[A-Za-z0-9(). ]{0,12}", row[0]):
            _, label, value = row
        else:
            continue
        label = " ".join(label.strip().rstrip(":").split()).casefold()
        if label not in WORKING_CAPITAL_TOTALS or value == "":
            continue
        if label in totals:
            return None
        try:
            totals[label] = number(value)
        except ValueError:
            return None
    distinct = set(totals.values())
    return float(distinct.pop()/100) if len(distinct) == 1 else None


def cash_components(table):
    values={}
    for key,label in CASH_COMPONENT_LABELS.items():
        try:values[key]=float(number(field(table,label,1,allow_blank_heading=key=="fx_cash_effect_cr")[0])/100)
        except ValueError:continue
    working_capital = reported_working_capital_cash(table)
    if working_capital is not None:
        values["working_capital_cash_adjustment_cr"] = working_capital
    return values


def reported_operating_candidates(income_table,data,cash):
    """Exact disclosed finance/WC leaves; arithmetic candidates require review.

    Income and cash tables have already passed identical consolidated fiscal
    period, units and audit checks in parse(). These fields never clear FCFF.
    """
    out={"status":"REPORTED_OPERATING_INPUT_CANDIDATES","qualified":False}
    try:
        current,year_to_date=[number(v) for v in field(income_table,"Finance costs",2)]
        if min(current,year_to_date)>=0 and year_to_date<=data["expenses"][1]+Decimal(2):
            out["finance_cost_cr"]=float(year_to_date/100)
            if abs(data["total_income"][1]-data["expenses"][1]-data["profit_before_tax"][1])<=2:
                out["operating_ebit_arithmetic_candidate_cr"]=float(
                    (data["profit_before_tax"][1]+year_to_date-data["other_income"][1])/100)
    except (ValueError,TypeError,KeyError):pass
    component=(cash or {}).get("reported_components_cr",{}).get("working_capital_cash_adjustment_cr")
    if type(component) in (int,float) and abs(component)<=1e12:
        out["working_capital_cash_adjustment_cr"]=component
        out["working_capital_increase_arithmetic_candidate_cr"]=-component
    return out if len(out)>2 else None


def reported_balance_sheet(tables,start,end,audit_status):
    """Reconcile the reported closing balance without changing its audit basis."""
    candidates=[t for t in tables if any("Total assets" in r for r in t)]
    if len(candidates)!=1:return None
    table=candidates[0]
    try:
        if (field(table,PERIOD_START,1)!=[start.strftime("%d-%m-%Y")]
                or field(table,PERIOD_END,1)!=[end.strftime("%d-%m-%Y")]
                or field(table,SCOPE,1)!=["Consolidated"] or field(table,AUDITED,1)!=[audit_status]):return None
        def value(rows,label):return number(field(rows,label,1)[0])
        assets=value(table,"Total assets")
        liabilities=value(table,"Total liabilities")
        equity=value(table,"Total equity")
        total_labels=[label for label in ("Total equity and liabilites","Total equity and liabilities")
                      if any(label in row for row in table)]
        if len(total_labels)!=1 or assets<=0 or liabilities<0 or abs(assets-liabilities-equity)>2 or abs(value(table,total_labels[0])-assets)>2:return None
        amounts={"cash_equivalents_cr":value(table,"Cash and cash equivalents")}
        liability_total=Decimal(0)
        for period in ("non-current","current"):
            begin=field(table,period.capitalize()+" liabilities",1)
            if begin!=[""]:return None
            first=next(i for i,row in enumerate(table) if period.capitalize()+" liabilities" in row)
            stop=next(i for i,row in enumerate(table) if "Total "+period+" liabilities" in row)
            section=table[first+1:stop]
            borrowings=value(section,"Borrowings, "+period)
            leases=value(section,"Lease Liabilities")
            subtotal=value(table,"Total "+period+" liabilities")
            if subtotal<0 or borrowings+leases>subtotal+2:return None
            liability_total+=subtotal
            amounts[period.replace("-","")+"_borrowings_cr"]=borrowings
            amounts[period.replace("-","")+"_leases_cr"]=leases
        debt=sum(v for k,v in amounts.items() if k!="cash_equivalents_cr")
        if abs(liability_total-liabilities)>2 or min(amounts.values())<0 or debt>liabilities+2 or amounts["cash_equivalents_cr"]>assets+2:return None
        return {"period":end.isoformat(),"basis":"REPORTED_BORROWINGS_PLUS_LEASES","units":"INR_CRORE",
                **{k:float(v/100) for k,v in amounts.items()},"borrowings_plus_leases_cr":float(debt/100),
                "total_assets_cr":float(assets/100),"total_liabilities_cr":float(liabilities/100),"total_equity_cr":float(equity/100)}
    except (ValueError,StopIteration):return None


def reported_parent_equity(tables,start,end,audit_status):
    """Parent equity is not consolidated total equity or automatically common equity.

    Optional extraction also works without industrial borrowing classifications.
    """
    candidates=[t for t in tables if any("Total assets" in r for r in t)]
    if len(candidates)!=1:return None
    table=candidates[0]
    try:
        if (field(table,PERIOD_START,1)!=[start.strftime("%d-%m-%Y")]
                or field(table,PERIOD_END,1)!=[end.strftime("%d-%m-%Y")]
                or field(table,SCOPE,1)!=["Consolidated"] or field(table,AUDITED,1)!=[audit_status]):return None
        def value(label):return number(field(table,label,1)[0])
        def exact_alias(labels):
            present=[label for label in labels if any(label in row for row in table)]
            if len(present)!=1:raise ValueError("EQUITY_LABEL_AMBIGUOUS")
            return value(present[0])
        assets=value("Total assets");liabilities=value("Total liabilities");equity=value("Total equity")
        parent=exact_alias(("Equity attributable to owners of parent","Equity attributable to owners of the parent"))
        minority=exact_alias(("Non-controlling interests","Non controlling interest","Non-controlling interest"))
        combined=exact_alias(("Total equity and liabilites","Total equity and liabilities"))
        if (assets<=0 or liabilities<0 or parent<=0 or abs(assets-liabilities-equity)>2
                or abs(combined-assets)>2 or abs(parent+minority-equity)>2):return None
        return {"period":end.isoformat(),"units":"INR_CRORE","audit_status":audit_status,
                "basis":"REPORTED_PARENT_EQUITY_NOT_COMMON_EQUITY",
                "parent_equity_cr":float(parent/100),"noncontrolling_equity_cr":float(minority/100),
                "total_equity_cr":float(equity/100),"qualified":False}
    except (ValueError,TypeError,ArithmeticError):return None


def annual_balance_sheet(tables,start,end):
    return reported_balance_sheet(tables,start,end,"Audited")


def reported_share_inputs(table):
    # Capital is rounded in lakhs, while face value and EPS are INR/share.
    # Do not invert rounded EPS or capital into a diluted share denominator.
    labels={"paid_up_equity_capital_cr":"Paid-up equity share capital",
            "face_value_inr":"Face value of equity share capital",
            "basic_eps_continuing_inr":"Basic earnings (loss) per share from continuing operations",
            "diluted_eps_continuing_inr":"Diluted earnings (loss) per share from continuing operations"}
    out={}
    for key,label in labels.items():
        try:
            vals=[number(v) for v in field(table,label,2)]
            if key in ("paid_up_equity_capital_cr","face_value_inr") and (min(vals)<=0 or vals[0]!=vals[1]):continue
            out[key]={"quarter":float(vals[0]/100 if key=="paid_up_equity_capital_cr" else vals[0]),
                      "year_to_date":float(vals[1]/100 if key=="paid_up_equity_capital_cr" else vals[1])}
        except ValueError:continue
    return out


def annual_period(day,today):
    # The latest completed March fiscal year only. Do not substitute an
    # older year for a missing or not-yet-published annual statement.
    return day==date(today.year if today.month>3 else today.year-1,3,31) and 0<=(today-day).days<=366


def historical_period(day,today):
    return (day.month in (3,6,9,12) and day.day==monthrange(day.year,day.month)[1]
            and 0<(today-day).days<=650)


def parse(payload,isin,expected,today,*,annual=False,historical=False):
    if annual and historical:raise ValueError("FINANCIAL_IDENTITY")
    valid_period=annual_period(expected,today) if annual else historical_period(expected,today) if historical else fresh_period(expected,today)
    if not exact_isin(isin) or not valid_period or not 0<len(payload)<=MAX_BYTES:raise ValueError("FINANCIAL_IDENTITY")
    parser=Tables();parser.feed(payload.decode("utf-8-sig"));parser.close()
    if parser.stack:raise ValueError("FINANCIAL_UNCLOSED_TABLE")
    meta_tables=[t for t in parser.tables if ("ISIN",isin) in pairs(t)]
    if len(meta_tables)!=1:raise ValueError("FINANCIAL_METADATA")
    meta=meta_tables[0]
    def m(key):return field(meta,key,1)[0]
    if (m("ISIN")!=isin or m("Class of security")!="Equity" or m("Type of company")!="Main Board"
        or m("Description of presentation currency")!="INR" or m("Level of rounding used in financial results")!="Lakhs"
        or m("Reporting Type")!="Quarterly" or m(SCOPE)!="Consolidated"):raise ValueError("FINANCIAL_SCOPE")
    fy=date(expected.year if expected.month>=4 else expected.year-1,4,1)
    end_fy=date(fy.year+1,3,31)
    qstart=date(expected.year,expected.month-2,1)
    board=day(m("Date of board meeting when results were approved"))
    qname={6:"First quarter",9:"Second quarter",12:"Third quarter",3:"Fourth quarter"}[expected.month]
    if day(m("Date of start of financial year"))!=fy or day(m("Date of end of financial year"))!=end_fy or m("Reporting Quarter")!=qname or not expected<=board<=today:
        raise ValueError("FINANCIAL_METADATA_PERIOD")
    # Match one statement containing the complete numeric leaf names, not
    # segment/OCI tables with similar period headers.
    statements=[t for t in parser.tables if any(METRICS["net_profit"] in r for r in t) and any(METRICS["revenue"] in r for r in t)]
    if len(statements)!=1:raise ValueError("FINANCIAL_STATEMENT_AMBIGUOUS")
    table=statements[0]
    if field(table,PERIOD_START,2)!=[qstart.strftime("%d-%m-%Y"),fy.strftime("%d-%m-%Y")] or field(table,PERIOD_END,2)!=[expected.strftime("%d-%m-%Y")]*2 or field(table,SCOPE,2)!=["Consolidated"]*2:
        raise ValueError("FINANCIAL_PERIOD_MISMATCH")
    audit=field(table,AUDITED,2)
    if any(v not in ("Audited","Unaudited") for v in audit) or audit!=[m("Whether results are audited or unaudited for the quarter ended"),m("Whether results are audited or unaudited for the Year to date for current period ended/year ended")]:
        raise ValueError("FINANCIAL_AUDIT_SCOPE")
    # The consolidated total is required. Some issuers leave both parent
    # attribution cells blank even when they report a reconciled total.
    data={k:[None if k=="owners_profit" and v=="" else number(v)
             for v in field(table,label,2)] for k,label in METRICS.items()}
    # Up to 2 lakhs per identity permits displayed rounding; never silently
    # fix a conflicting filing. Retain reported total and parent profit separately.
    for i in (0,1):
        if data["revenue"][i]<0 or abs(data["revenue"][i]+data["other_income"][i]-data["total_income"][i])>2 or abs(data["profit_before_tax"][i]-data["total_tax"][i]-data["continuing_profit"][i])>2:
            raise ValueError("FINANCIAL_RECONCILIATION")
    declaration=m(DECLARATION)
    if declaration not in ("Declaration of unmodified opinion","Statement on impact of audit qualification","") and not (
            declaration=="Not applicable" and audit==["Unaudited"]*2):raise ValueError("FINANCIAL_AUDIT_DECLARATION")
    detail=[t for t in parser.tables if any(r and r[0]=="Auditor's opinion" for r in t)]
    opinion="NOT_ESTABLISHED"
    if declaration=="Statement on impact of audit qualification":
        opinion="ISSUER_REPORTED_AUDIT_QUALIFICATION"
        if len(detail)==1:
            stated=field(detail[0],"Auditor's opinion",1)[0]
            if stated in ("Qualified opinion","Adverse opinion","Disclaimer of opinion"):opinion=stated.upper().replace(" ","_")
    elif declaration=="Declaration of unmodified opinion":
        opinion="ISSUER_DECLARED_UNMODIFIED_NOT_SIGNED_REPORT_VERIFIED" if audit==["Audited"]*2 else "DECLARATION_PRESENT_UNAUDITED_PERIOD"
    if len(detail)>1:raise ValueError("FINANCIAL_AUDIT_DETAIL_AMBIGUOUS")
    def amounts(i):return {k:float(v[i]/100) if v[i] is not None else None for k,v in data.items()}
    # Cash-flow table is optional; only exact financial YTD window and basis.
    cash=None
    cfo_label="Net cash flows from (used in) operating activities"
    cash_tables=[t for t in parser.tables if any(cfo_label in r for r in t)]
    if len(cash_tables)==1:
        ct=cash_tables[0]
        try:
            if field(ct,PERIOD_START,1)==[fy.strftime("%d-%m-%Y")] and field(ct,PERIOD_END,1)==[expected.strftime("%d-%m-%Y")] and field(ct,SCOPE,1)==["Consolidated"] and field(ct,AUDITED,1)==[audit[1]]:
                cfo=number(field(ct,cfo_label,1)[0])/100
                profit=data["net_profit"][1]/100
                cash={"operating_cash_flow_cr":float(cfo),"net_profit_cr":float(profit),
                    "cash_to_profit_ratio":float(round(cfo/profit,4)) if profit>0 and abs(cfo/profit)<=10000 else None,
                    "reported_components_cr":cash_components(ct),
                    "component_sign_basis":"AS_REPORTED",
                    "period_basis":"FULL_FISCAL_YEAR" if expected==end_fy else "PARTIAL_FISCAL_YEAR"}
        except ValueError:pass
    return {"isin":isin,"period":expected.isoformat(),"board_approval_date":board.isoformat(),"scope":"CONSOLIDATED","units":"INR_CRORE",
        "parser_revision":PARSER_REVISION,
        "quarter_start":qstart.isoformat(),"year_to_date_start":fy.isoformat(),"quarter_audit_status":audit[0],"year_to_date_audit_status":audit[1],
        "quarter":amounts(0),"year_to_date":amounts(1),"audit_opinion":opinion,"cash_flow_ytd":cash,
        "reported_share_inputs":reported_share_inputs(table),
        "reported_parent_equity":reported_parent_equity(parser.tables,fy,expected,audit[1]),
        "reported_operating_candidates":reported_operating_candidates(table,data,cash) if annual else None,
        **({"annual_balance_sheet":annual_balance_sheet(parser.tables,fy,expected)} if annual else
           {"interim_balance_sheet":reported_balance_sheet(parser.tables,fy,expected,audit[1])})}

def load(isin,period,url,today,*,annual=False,historical=False):
    if not valid_url(url):raise ValueError("FINANCIAL_URL")
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:raw=fetch(client,url)
    return {**parse(raw,isin,period,today,annual=annual,historical=historical),"source_url":url,"source_sha256":sha256(raw).hexdigest()}

def select_index(obj,symbol,today,*,annual=False):
    """Bounded complete response only; no inferred revision precedence."""
    if not isinstance(obj,dict) or type(obj.get("totalCount")) is not int or obj.get("page") not in (0,1):
        raise ValueError("INDEX_SCHEMA")
    rows=obj.get("data")
    if not isinstance(rows,list) or not 1<=len(rows)<=INDEX_PAGE_SIZE*INDEX_MAX_PAGES or len(rows)!=obj["totalCount"]:raise ValueError("INDEX_INCOMPLETE")
    periods=[]
    for row in rows:
        if not isinstance(row,dict) or row.get("symbol")!=symbol or row.get("consolidated") not in ("Consolidated","Standalone"):
            raise ValueError("INDEX_IDENTITY_OR_SCOPE")
        day=datetime.strptime(row["qe_Date"],"%d-%b-%Y").date()
        if day>today or day.month not in (3,6,9,12) or day.day!=monthrange(day.year,day.month)[1]:raise ValueError("INDEX_PERIOD")
        periods.append((day,row))
    latest=date(today.year if today.month>3 else today.year-1,3,31) if annual else max(d for d,_ in periods)
    if not (annual_period(latest,today) if annual else fresh_period(latest,today)):raise ValueError("INDEX_STALE")
    consolidated=[r for d,r in periods if d==latest and r["consolidated"]=="Consolidated"]
    if not consolidated or any(not valid_url(r.get("ixbrl")) for r in consolidated):raise ValueError("INDEX_ARCHIVE")
    urls={r["ixbrl"] for r in consolidated}
    if len(urls)!=1:raise ValueError("INDEX_AMBIGUOUS_REVISION")
    return latest,next(iter(urls))

def complete_index(client,symbol):
    """Collect a bounded complete publisher index; never select a partial page.

    The ordinary single-page response retains its original content hash.
    Additional pages must affirm the same total and consecutive page number,
    with full intermediate pages and no duplicated records across pages.
    A changing response is withheld, not retried outside the source cadence.
    """
    params={"index":"equities","symbol":symbol,"period_ended":"all",
            "type":"Integrated Filing- Financials","page":1,"size":INDEX_PAGE_SIZE}
    raw=fetch(client,INDEX,params);root=json.loads(raw)
    if not isinstance(root,dict) or type(root.get("totalCount")) is not int or type(root.get("page")) is not int or root["page"] not in (0,1):
        raise ValueError("INDEX_SCHEMA")
    total=root["totalCount"];rows=root.get("data")
    if not isinstance(rows,list) or not 1<=total<=INDEX_PAGE_SIZE*INDEX_MAX_PAGES:
        raise ValueError("INDEX_INCOMPLETE")
    if len(rows)==total and total<=INDEX_PAGE_SIZE:return root,sha256(raw).hexdigest()
    if len(rows)!=INDEX_PAGE_SIZE or total<=INDEX_PAGE_SIZE:
        raise ValueError("INDEX_INCOMPLETE")
    collected=list(rows);seen={json.dumps(r,sort_keys=True,separators=(",",":"),allow_nan=False) for r in rows}
    if len(seen)!=len(rows):raise ValueError("INDEX_INCOMPLETE")
    digests=[sha256(raw).hexdigest()]
    first_page=root["page"]
    for offset in range(1,(total+INDEX_PAGE_SIZE-1)//INDEX_PAGE_SIZE):
        raw=fetch(client,INDEX,{**params,"page":1+offset})
        page=json.loads(raw)
        if (not isinstance(page,dict) or type(page.get("page")) is not int
                or page["page"]!=first_page+offset or page.get("totalCount")!=total
                or type(page.get("totalCount")) is not int or not isinstance(page.get("data"),list)
                or len(page["data"])!=min(INDEX_PAGE_SIZE,total-len(collected))):
            raise ValueError("INDEX_INCOMPLETE")
        current={json.dumps(r,sort_keys=True,separators=(",",":"),allow_nan=False) for r in page["data"]}
        if len(current)!=len(page["data"]) or current & seen:raise ValueError("INDEX_INCOMPLETE")
        seen.update(current);collected.extend(page["data"]);digests.append(sha256(raw).hexdigest())
    if len(collected)!=total:raise ValueError("INDEX_INCOMPLETE")
    return {**root,"data":collected},sha256(json.dumps(digests,separators=(",",":")).encode()).hexdigest()


def historical_index_leads(index,symbol,today,latest):
    """Only complete exact-issuer index rows for trailing and seasonal quarters."""
    from .quarterly_financials import shift
    if select_index(index,symbol,today)[0]!=latest:return {}
    periods={shift(latest,n) for n in HISTORICAL_QUARTER_OFFSETS}
    leads={}
    for period in sorted(periods):
        if not historical_period(period,today):continue
        matching=[r for r in index["data"] if r["consolidated"]=="Consolidated"
                  and datetime.strptime(r["qe_Date"],"%d-%b-%Y").date()==period]
        if not matching or any(not valid_url(r.get("ixbrl")) for r in matching):continue
        urls={r["ixbrl"] for r in matching}
        if len(urls)==1:leads[period.isoformat()]=next(iter(urls))
    return leads


class AnnualIndexLeadOnly(ValueError):
    """A complete index yielded an annual link while quarterly evidence failed."""

    def __init__(self, failure, lead):
        super().__init__(str(failure))
        self.failure = failure
        self.lead = lead


def discover(symbol,isin,today,document_loader=load):
    if not index_permitted() or not re.fullmatch(r"[A-Z0-9._&-]{1,40}",symbol) or not exact_isin(isin):raise ValueError("INDEX_PERMISSION")
    # Candidate website contract reported by public clients, not a licensed
    # verified API. Never emulate a browser or circumvent a denied request.
    with httpx.Client(timeout=20,follow_redirects=False,trust_env=False) as client:
        index,index_digest=complete_index(client,symbol)
    lead = {}
    try:
        annual_day, annual_url = select_index(index, symbol, today, annual=True)
        lead = {"annual_document_lead": {"period": annual_day.isoformat(), "source_url": annual_url}}
    except (ValueError, TypeError, KeyError):
        pass
    try:
        period, url = select_index(index, symbol, today)
        statement = document_loader(isin, period, url, today)
        if statement.get("isin") != isin or statement.get("period") != period.isoformat() or statement.get("source_url") != url:
            raise ValueError("INDEX_DOCUMENT_IDENTITY")
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, httpx.HTTPError, OSError) as error:
        if not lead:
            raise
        raise AnnualIndexLeadOnly(error, {**lead, "isin": isin, "acquisition_method": ANNUAL_LEAD_METHOD,
                                         "index_source": INDEX, "index_sha256": index_digest}) from None
    historical_leads=historical_index_leads(index,symbol,today,period)
    return {**statement, **lead, "historical_document_leads":historical_leads,
            "acquisition_method": INDEX_METHOD, "index_source": INDEX, "index_sha256": index_digest}


def _table(db):
    audited_capital.table(db)
    db.execute("""CREATE TABLE IF NOT EXISTS nse_financial_filings(
      isin TEXT PRIMARY KEY,period TEXT NOT NULL,source_url TEXT NOT NULL,attempted_at TEXT NOT NULL,next_due TEXT NOT NULL,status TEXT NOT NULL,payload TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_financial_filing_rotation(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_annual_financial_filing_rotation(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),priority_streak INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_financial_filing_cooldown(
      singleton INTEGER PRIMARY KEY CHECK(singleton=1),blocked_until TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS nse_annual_financial_filings(
      isin TEXT PRIMARY KEY,period TEXT NOT NULL,source_url TEXT NOT NULL,
      attempted_at TEXT NOT NULL,next_due TEXT NOT NULL,status TEXT NOT NULL,payload TEXT)""")


def annual_lead(row,today,instant):
    try:
        accepted_methods = {"AVAILABLE": INDEX_METHOD, "UNAVAILABLE": ANNUAL_LEAD_METHOD}
        method = accepted_methods.get(row["status"])
        if not method:
            return None
        stamp=datetime.fromisoformat(row["attempted_at"])
        if stamp.tzinfo is None or not timedelta(0)<=instant-stamp<=timedelta(days=30):return None
        e=json.loads(row["payload"]);lead=e["annual_document_lead"]
        day=date.fromisoformat(lead["period"]);url=lead["source_url"]
        if e["isin"]!=row["isin"] or e.get("acquisition_method")!=method or e.get("index_source")!=INDEX or not re.fullmatch(r"[a-f0-9]{64}",e.get("index_sha256","")) or not annual_period(day,today) or not valid_url(url):return None
        return day,url,e["index_sha256"]
    except (ValueError,TypeError,KeyError,AttributeError):return None


def annual_manifest(today, quarter_path=PATH):
    try:
        return read_manifest(today, Path(quarter_path).with_name("annual-financial-links.json"), annual=True)
    except (OSError, ValueError, TypeError, KeyError):
        return None


def annual_source(isin, manifest_links, quarter, today, instant, allow_index):
    if isin in manifest_links:
        period, url = manifest_links[isin]
        return period, url, None
    if allow_index and quarter is not None:
        return annual_lead(quarter, today, instant)
    return None


def annual_provenance_matches(evidence, index_hash):
    if index_hash is None:
        return evidence.get("acquisition_method") == ANNUAL_ARCHIVE_METHOD
    return (evidence.get("acquisition_method") == ANNUAL_INDEX_METHOD
            and evidence.get("index_source") == INDEX and evidence.get("index_sha256") == index_hash)


def annual_income_valid(e,isin,period,url,today):
    """Strict annual income-only receipt, not a cash-flow valuation input."""
    try:
        if (not exact_isin(isin) or e["isin"]!=isin or e["period"]!=period.isoformat()
                or not annual_period(period,today) or e["source_url"]!=url or not valid_url(url)
                or not re.fullmatch(r"[a-f0-9]{64}",e["source_sha256"])
                or e["parser_revision"]!=PARSER_REVISION or e["scope"]!="CONSOLIDATED"
                or e["units"]!="INR_CRORE" or e["year_to_date_audit_status"]!="Audited"
                or e["year_to_date_start"]!=date(period.year-1,4,1).isoformat()
                or not period<=date.fromisoformat(e["board_approval_date"])<=today):
            return False
        from math import isfinite
        values=e["year_to_date"]
        required=("revenue","other_income","total_income","expenses","profit_before_tax","total_tax","continuing_profit","net_profit")
        if not all(type(values.get(k)) in (int,float) and isfinite(values[k]) and abs(values[k])<=1e13 for k in required):
            return False
        return (values["revenue"]>=0
                and abs(values["revenue"]+values["other_income"]-values["total_income"])<=.020001
                and abs(values["profit_before_tax"]-values["total_tax"]-values["continuing_profit"])<=.020001)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False


def annual_document_valid(e,isin,period,url,today):
    try:
        cash=e["cash_flow_ytd"]
        return (e["isin"]==isin and e["period"]==period.isoformat() and annual_period(period,today)
            and e["source_url"]==url and valid_url(url) and re.fullmatch(r"[a-f0-9]{64}",e["source_sha256"]) is not None
            and e["scope"]=="CONSOLIDATED" and e["units"]=="INR_CRORE"
            and e["year_to_date_start"]==date(period.year-1,4,1).isoformat() and e["year_to_date_audit_status"]=="Audited"
            and cash["period_basis"]=="FULL_FISCAL_YEAR" and cash["component_sign_basis"]=="AS_REPORTED"
            and type(cash["operating_cash_flow_cr"]) in (int,float) and abs(cash["operating_cash_flow_cr"])<=1e13)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return False


def _targets(snapshot,instant,links):
    """Public exact-ISIN acquisition; broad sample is not a recommendation."""
    observations=collect(snapshot,instant)
    targets={};priority=set()
    def symbol_for(isin,as_of):
        rows=[r for r in observations.get(isin,[]) if r.get("exchange")=="NSE"]
        if len(rows)!=1:return None
        row=rows[0];symbol=row.get("symbol")
        if row.get("as_of")!=as_of or not isinstance(symbol,str) or not re.fullmatch(r"[A-Z0-9._&-]{1,40}",symbol):return None
        return symbol
    automatic=index_permitted() and snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY"
    for item,isin in identify_priority(snapshot,instant):
        observed=observations.get(isin,[])
        if not any(r.get("as_of")==item.get("as_of") and r.get("id")==item.get("id") and r["exchange"]==item["exchange"] for r in observed):continue
        if isin in links:targets[isin]=None
        elif automatic:
            symbol=symbol_for(isin,item.get("as_of"))
            if symbol:targets[isin]=symbol
        if isin in targets:priority.add(isin)
    if automatic:
        sample={isin for venue,isin in identify_sample(snapshot,instant) if venue=="NSE"}
        for isin in sorted(sample):
            if isin in targets:continue
            rows=[r for r in observations.get(isin,[]) if r.get("exchange")=="NSE"]
            if len(rows)!=1 or rows[0].get("as_of") is None:continue
            symbol=symbol_for(isin,rows[0]["as_of"])
            if symbol:targets[isin]=None if isin in links else symbol
    return targets,priority


def held_symbols(snapshot):
    """Exact registry listings supplied by the private, authenticated backend feed."""
    listings={}
    for row in snapshot.get("held_listings",[]):
        if not isinstance(row,dict) or row.get("exchange")!="NSE":continue
        isin,symbol,listing=row.get("isin"),row.get("symbol"),row.get("id")
        if exact_isin(isin) and isinstance(symbol,str) and re.fullmatch(r"[A-Z0-9._&-]{1,40}",symbol) and type(listing) is int and listing>0:
            listings.setdefault(isin,set()).add((listing,symbol))
    return {i:next(iter(matches))[1] for i,matches in listings.items() if len(matches)==1}


def _held_targets(snapshot, links):
    automatic=index_permitted()
    return {i:None if i in links else symbol for i,symbol in held_symbols(snapshot).items() if i in links or automatic}


def refresh(snapshot,connect,instant,loader=load,path=PATH,index_loader=discover,*,annual_loader=None,reserve_held=None):
    if not snapshot.get("enabled") or not permitted():return False
    today=instant.astimezone(IST).date()
    links=read_manifest(today,path)
    annual_manifest_links = annual_manifest(today, path)
    annual_links = annual_manifest_links or {}
    public = snapshot.get("scope") == "PUBLIC_MARKET_RESEARCH_ONLY"
    held = snapshot.get("scope")=="HELD_STOCK_RESEARCH_ONLY"
    if held:
        if not callable(reserve_held):return False
        targets=_held_targets(snapshot,links);priority=set(targets)
    else:
        targets,priority=_targets(snapshot,instant,links)
    if public:
        from . import official_earnings_validation
        # Only prioritize already authorized exact public acquisition targets.
        # Never broaden the publisher scope to arbitrary historical identities.
        priority.update(set(official_earnings_validation.due_identities(connect,instant)) & targets.keys())
    annual_candidates = targets
    if (public or held) and annual_links:
        extra_targets,annual_priority=(_held_targets(snapshot,annual_links),set()) if held else _targets(snapshot,instant,annual_links)
        annual_candidates = targets | extra_targets
        priority = priority | annual_priority
    stamp=instant.isoformat()
    def needs_parser_refresh(row,report):
        # Upgrade already-acquired reports within the ordinary source queue.
        # A rolling deploy preserves reported facts during the first source slot.
        return (row["status"]=="AVAILABLE" and row["attempted_at"]<=(instant-timedelta(hours=6)).isoformat()
                and report.get("parser_revision")!=PARSER_REVISION)
    with closing(connect()) as db,db:
        _table(db);db.execute("BEGIN IMMEDIATE")
        old={r["isin"]:r for r in db.execute("SELECT * FROM nse_financial_filings")}
        blocked=db.execute("SELECT blocked_until FROM nse_financial_filing_cooldown WHERE singleton=1").fetchone()
        if blocked and blocked[0]>stamp:return False
        annual_old={r["isin"]:r for r in db.execute("SELECT * FROM nse_annual_financial_filings")}
        if any(r["attempted_at"]>(instant-timedelta(seconds=INTERVAL)).isoformat() or
               r["status"]=="RUNNING" and r["attempted_at"]>(instant-timedelta(hours=1)).isoformat() for r in [*old.values(),*annual_old.values()]):return False
        if db.execute("""SELECT 1 FROM nse_audited_capital WHERE attempted_at>?
            OR (status='RUNNING' AND next_due>?) LIMIT 1""",
            ((instant-timedelta(seconds=INTERVAL)).isoformat(),stamp)).fetchone():return False
        def changed(i):
            if i not in old:return True
            row=old[i]
            try:
                cached=json.loads(row["payload"] or "{}")
                if needs_parser_refresh(row,cached):return True
                if i in links:return (row["period"],row["source_url"])!=(links[i][0].isoformat(),links[i][1])
                # Switch from a manual link to automatic discovery when enabled.
                return cached.get("acquisition_method")!=INDEX_METHOD and row["status"]=="AVAILABLE"
            except (ValueError,TypeError,AttributeError):return True
        due=sorted((i for i in targets if i not in old or old[i]["next_due"]<=stamp or changed(i)),
                   key=lambda i:(old[i]["attempted_at"] if i in old else "",i))
        # Share the publisher cooldown and alternate due annual and quarterly requests.
        annual_targets = {}
        current_annual = False
        allow_index = (public or held) and index_permitted()
        # An official annual link may outlive the rotating public watch sample.
        # Finish the already discovered document under its original grant and
        # timestamp. Publication still requires a current matching issuer.
        if allow_index and public:
            annual_candidates = set(annual_candidates) | {isin for isin,row in old.items()
                if isin not in links and row["payload"] and annual_lead(row,today,instant)}
        if (public or held) and (allow_index or annual_manifest_links is not None):
            for isin in annual_candidates:
                lead = annual_source(isin, annual_links, None if isin in links else old.get(isin),
                                     today, instant, allow_index)
                if lead is None:
                    continue
                previous = annual_old.get(isin)
                if (previous is None or previous["next_due"] <= stamp
                        or (previous["period"], previous["source_url"]) != (lead[0].isoformat(), lead[1])):
                    annual_targets[isin] = lead
                elif previous["status"] == "AVAILABLE":
                    try:
                        cached = json.loads(previous["payload"])
                        if (needs_parser_refresh(previous,cached)
                                or not (instant-timedelta(days=30)).isoformat() <= previous["attempted_at"] <= stamp
                                or not annual_provenance_matches(cached, lead[2])
                                or not annual_document_valid(cached, isin, lead[0], lead[1], today)):
                            annual_targets[isin] = lead
                        else:
                            current_annual = True
                    except (ValueError, TypeError, AttributeError):
                        annual_targets[isin] = lead
        last_quarter=max((r["attempted_at"] for r in old.values()),default="")
        last_annual=max((r["attempted_at"] for r in annual_old.values()),default="")
        annual=bool(annual_targets) and (not due or last_annual<last_quarter)
        if not due and not annual:
            # A target list alone is not evidence of a successful acquisition.
            return current_annual or any(i in old and old[i]["status"]=="AVAILABLE"
                and old[i]["attempted_at"]>=(instant-timedelta(hours=24)).isoformat()
                and not changed(i) for i in targets)
        if held and not reserve_held():return False
        rotation=db.execute("SELECT priority_streak FROM nse_financial_filing_rotation WHERE singleton=1").fetchone()
        streak=rotation[0] if rotation else 0
        preferred=[i for i in due if i in priority]
        broad=[i for i in due if i not in priority]
        pool=preferred if preferred and (not broad or streak<2) else broad
        shares=complementary_available(db,"nse_pledge_filings",instant,timedelta(days=7))
        if annual:
            # Annual and quarterly claims retain independent fairness counters.
            # A constantly refreshed watchlist cannot starve an older index lead.
            rotation=db.execute("SELECT priority_streak FROM nse_annual_financial_filing_rotation WHERE singleton=1").fetchone()
            streak=rotation[0] if rotation else 0
            watch=[i for i in annual_targets if i in priority]
            background=[i for i in annual_targets if i not in priority]
            annual_pool=watch if watch and (not background or streak<2) else background
            isin=min(annual_pool,key=lambda i:(annual_old[i]["attempted_at"] if i in annual_old else "",i not in shares,i))
            db.execute("INSERT OR REPLACE INTO nse_annual_financial_filing_rotation VALUES(1,?)",
                (min(2,streak+1) if isin in priority else 0,))
            period,url,index_hash=annual_targets[isin];manual=False
            table="nse_annual_financial_filings"
        else:
            isin=min(pool,key=lambda i:(old[i]["attempted_at"] if i in old else "",i not in shares,i));manual=isin in links
            db.execute("INSERT OR REPLACE INTO nse_financial_filing_rotation VALUES(1,?)",
                (min(2,streak+1) if isin in priority else 0,))
            period,url=links[isin] if manual else (None,INDEX)
            table="nse_financial_filings"
        # Seed a previously acquired native receipt before its destructive
        # refresh claim. Preserve its original acquisition time, not today.
        if public or held and not annual:
            previous=(annual_old if annual else old).get(isin)
            if previous and previous["status"]=="AVAILABLE":
                try:
                    prior=json.loads(previous["payload"])
                    prior_time=datetime.fromisoformat(previous["attempted_at"])
                    allowed=(annual_provenance_matches(prior,index_hash) if annual else
                        (manual or (allow_index and prior.get("acquisition_method")==INDEX_METHOD)))
                    if allowed and prior.get("isin")==isin and prior_time.tzinfo is not None and prior_time<instant:
                        from . import issuer_filing_lifecycle
                        issuer_filing_lifecycle.retain(db,prior,"ANNUAL" if annual else "QUARTER",prior_time)
                except (ValueError,TypeError,KeyError,AttributeError):pass
        # Table name is chosen exclusively from the two fixed internal names.
        db.execute(f"""INSERT INTO {table} VALUES(?,?,?,?,?,'RUNNING',NULL)
          ON CONFLICT(isin) DO UPDATE SET period=excluded.period,source_url=excluded.source_url,attempted_at=excluded.attempted_at,next_due=excluded.next_due,status='RUNNING',payload=NULL""",
          (isin,period.isoformat() if period else "",url,stamp,(instant+timedelta(hours=1)).isoformat()))
    result=None;publisher_block=None;reason=None; lead_only=None;partial_annual=None
    try:
        if annual:
            result=(annual_loader or (lambda i,p,u,t:load(i,p,u,t,annual=True)))(isin,period,url,today)
            provenance = {"acquisition_method": ANNUAL_ARCHIVE_METHOD} if index_hash is None else {
                "acquisition_method": ANNUAL_INDEX_METHOD, "index_source": INDEX, "index_sha256": index_hash}
            if not annual_document_valid(result,isin,period,url,today):
                if annual_income_valid(result,isin,period,url,today):
                    partial_annual={**result,**provenance,"status":"REPORTED_AUDITED_INCOME_ONLY",
                                    "qualified":False,"cash_flow_valuation_eligible":False}
                raise ValueError("ANNUAL_DOCUMENT_INCOMPLETE")
            result = {**result, **provenance}
        else:
            result=loader(isin,period,url,today) if manual else index_loader(targets[isin],isin,today)
        if not isinstance(result,dict) or result.get("isin")!=isin:raise ValueError("RESULT_IDENTITY")
        if annual:pass
        elif manual:
            if result.get("period")!=period.isoformat() or result.get("source_url")!=url:raise ValueError("RESULT_LINK")
        else:
            p=date.fromisoformat(result["period"]);link=result["source_url"]
            if not fresh_period(p,today) or not valid_url(link) or result.get("scope")!="CONSOLIDATED" or not re.fullmatch(r"[a-f0-9]{64}",result.get("source_sha256","")) or result.get("acquisition_method")!=INDEX_METHOD or result.get("index_source")!=INDEX or not re.fullmatch(r"[a-f0-9]{64}",result.get("index_sha256","")):
                raise ValueError("RESULT_INDEX")
            period,url=p,link
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,httpx.HTTPError,OSError) as error:
        result=None
        if isinstance(error, AnnualIndexLeadOnly) and not manual and not annual:
            lead_only = error.lead
            error = error.failure
        reason=filing_failure(error)
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            deadline=instant+timedelta(hours=6)
            hint=error.response.headers.get("Retry-After","")
            try:
                requested=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if requested.tzinfo is not None:deadline=max(deadline,requested)
            except (ValueError,TypeError,OverflowError):pass
            publisher_block=deadline.isoformat()
    with closing(connect()) as db,db:
        _table(db)
        updated=db.execute(f"UPDATE {table} SET status=?,payload=?,next_due=?,period=?,source_url=? WHERE isin=? AND attempted_at=? AND status='RUNNING'",
           ("AVAILABLE" if result else "UNAVAILABLE",json.dumps(result or partial_annual or lead_only,allow_nan=False) if result or partial_annual or lead_only else None,
            (instant+timedelta(days=7 if annual else 1) if result else instant+timedelta(hours=6)).isoformat(),period.isoformat() if period else "",url,isin,stamp)).rowcount
        if updated:
            record_filing_attempt(db,table,isin,stamp,reason)
            if result and (public or held and not annual):
                from . import issuer_filing_lifecycle
                issuer_filing_lifecycle.retain(db,result,"ANNUAL" if annual else "QUARTER",instant)
        if publisher_block:
            db.execute("""INSERT INTO nse_financial_filing_cooldown VALUES(1,?)
                ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(publisher_block,))
    return result is not None

MAX_UNAVAILABLE_WAIT=timedelta(days=14)


def unavailable_wait(prior_seconds,publisher_refusal):
    """A document that stays unavailable is retried less often (1, 2, 4, 8, 14 days) so it neither hammers the publisher nor
    occupies the shared slot forever. A publisher refusal says nothing about the document and keeps the one day wait."""
    if publisher_refusal or prior_seconds<=0:return timedelta(days=1)
    return min(MAX_UNAVAILABLE_WAIT,max(timedelta(days=1),timedelta(seconds=prior_seconds)*2))


def refresh_historical(snapshot,connect,instant,*,path=PATH,loader=None,reserve_held=None):
    """Recover historical seasonal inputs from an already validated current index.

    One older document per hour at most; all native issuer workers still share
    the same publisher lease/cooldown. No guessed URLs, provider fallback,
    retrospective forecast publication or changes to current receipt freshness.
    """
    held=snapshot.get("scope")=="HELD_STOCK_RESEARCH_ONLY"
    if (not snapshot.get("enabled") or not index_permitted() or
            (not callable(reserve_held) if held else snapshot.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY")):
        return False,False
    from . import issuer_filing_lifecycle as life
    from .quarterly_financials import shift
    today=instant.astimezone(IST).date();stamp=instant.isoformat()
    links=read_manifest(today,path)
    priority=set(held_symbols(snapshot)) if held else _targets(snapshot,instant,links)[1]
    if not priority:return False,False
    with closing(connect()) as db,db:
        _table(db);life.table(db)
        db.execute("""CREATE TABLE IF NOT EXISTS nse_historical_quarter_attempts(
            isin TEXT NOT NULL,period TEXT NOT NULL,url TEXT NOT NULL,attempted_at TEXT NOT NULL,
            next_due TEXT NOT NULL,status TEXT NOT NULL,PRIMARY KEY(isin,period))""")
        db.execute("BEGIN IMMEDIATE")
        block=db.execute("SELECT blocked_until FROM nse_financial_filing_cooldown WHERE singleton=1").fetchone()
        if block and block[0]>stamp:return False,False
        for lane in ("nse_financial_filings","nse_annual_financial_filings","nse_audited_capital"):
            if db.execute(f"SELECT 1 FROM {lane} WHERE attempted_at>? OR (status='RUNNING' AND next_due>?) LIMIT 1",
                          ((instant-timedelta(seconds=INTERVAL)).isoformat(),stamp)).fetchone():return False,False
        if db.execute("""SELECT 1 FROM nse_historical_quarter_attempts WHERE attempted_at>?
            OR (status='RUNNING' AND next_due>?) LIMIT 1""",((instant-timedelta(hours=1)).isoformat(),stamp)).fetchone():
            return False,False
        due=[]
        for row in db.execute("SELECT * FROM nse_financial_filings WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
                              ((instant-timedelta(days=7)).isoformat(),stamp)):
            isin=row["isin"]
            if isin not in priority or isin in links:continue
            e=current_quarter(row,links,instant,today,True)
            if not e:continue
            latest=date.fromisoformat(e["period"])
            leads=e.get("historical_document_leads")
            if not isinstance(leads,dict) or len(leads)>len(HISTORICAL_QUARTER_OFFSETS):continue
            # Held coaching needs same-quarter last year first. Public model
            # experiments retain their separate seasonally matched schedule.
            for offset in ((-12,-3,-15) if held else HISTORICAL_QUARTER_OFFSETS):
                period=shift(latest,offset);key=period.isoformat();url=leads.get(key)
                if not historical_period(period,today) or not valid_url(url):continue
                old=db.execute("""SELECT payload FROM issuer_filing_versions WHERE isin=? AND lane='QUARTER'
                    AND period=? ORDER BY observed_at DESC LIMIT 1""",(isin,key)).fetchone()
                if old:
                    prior=json.loads(old[0])
                    if (prior.get("source_url")==url and prior.get("parser_revision")==PARSER_REVISION
                            and prior.get("facts",{}).get("revenue") is not None
                            and prior.get("facts",{}).get("net_profit") is not None):continue
                attempt=db.execute("SELECT * FROM nse_historical_quarter_attempts WHERE isin=? AND period=?",(isin,key)).fetchone()
                if attempt and attempt["url"]==url and attempt["next_due"]>stamp:continue
                prior=0.0   # seconds of the last wait for this same unavailable document; it doubles up to MAX_UNAVAILABLE_WAIT
                if attempt and attempt["url"]==url and attempt["status"]=="UNAVAILABLE":
                    try:prior=(datetime.fromisoformat(attempt["next_due"])-datetime.fromisoformat(attempt["attempted_at"])).total_seconds()
                    except ValueError:prior=0.0
                due.append((0 if offset==-12 or not held and offset==-9 else 1,attempt["attempted_at"] if attempt else "",
                            isin,period,url,e["index_sha256"],row["attempted_at"],e,prior))
        if not due:return False,False
        if held and not reserve_held():return False,False
        _,_,isin,period,url,index_hash,observed_at,current,prior=min(due)
        if held:
            # Legacy held caches kept only the current receipt. Preserve its
            # actual observation when joining it to a newly acquired anchor.
            life.retain(db,current,"QUARTER",datetime.fromisoformat(observed_at))
        db.execute("""INSERT INTO nse_historical_quarter_attempts VALUES(?,?,?,?,?,'RUNNING')
            ON CONFLICT(isin,period) DO UPDATE SET url=excluded.url,attempted_at=excluded.attempted_at,
            next_due=excluded.next_due,status='RUNNING'""",
            (isin,period.isoformat(),url,stamp,(instant+timedelta(hours=1)).isoformat()))
        db.execute("INSERT OR REPLACE INTO nse_financial_filing_cooldown VALUES(1,?)",
                   ((instant+timedelta(seconds=INTERVAL)).isoformat(),))
    result=None;publisher_block=None
    try:
        candidate=(loader or (lambda i,p,u,t:load(i,p,u,t,historical=True)))(isin,period,url,today)
        if (candidate.get("isin")==isin and candidate.get("period")==period.isoformat()
                and candidate.get("source_url")==url and candidate.get("parser_revision")==PARSER_REVISION
                and life.observation(candidate,"QUARTER",instant,historical=True) is not None):result=candidate
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,httpx.HTTPError,OSError) as error:
        if isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403,429,503):
            from email.utils import parsedate_to_datetime
            deadline=instant+timedelta(hours=6)
            hint=error.response.headers.get("Retry-After","")
            try:
                requested=instant+timedelta(seconds=int(hint)) if re.fullmatch(r"[0-9]{1,12}",hint) else parsedate_to_datetime(hint)
                if requested.tzinfo is not None:deadline=max(deadline,requested)
            except (ValueError,TypeError,OverflowError):pass
            publisher_block=deadline.isoformat()
    with closing(connect()) as db,db:
        db.execute("BEGIN IMMEDIATE")
        claim=db.execute("""SELECT 1 FROM nse_historical_quarter_attempts
            WHERE isin=? AND period=? AND attempted_at=? AND status='RUNNING'""",(isin,period.isoformat(),stamp)).fetchone()
        available=bool(claim and result and life.retain_historical(db,result,instant,index_hash))
        if claim:
            db.execute("""UPDATE nse_historical_quarter_attempts SET status=?,next_due=?
                WHERE isin=? AND period=? AND attempted_at=? AND status='RUNNING'""",
                ("AVAILABLE" if available else "UNAVAILABLE",
                 (instant+(timedelta(days=7) if available else unavailable_wait(prior,publisher_block is not None))).isoformat(),
                 isin,period.isoformat(),stamp))
        if publisher_block:
            db.execute("""INSERT INTO nse_financial_filing_cooldown VALUES(1,?)
                ON CONFLICT(singleton) DO UPDATE SET blocked_until=max(blocked_until,excluded.blocked_until)""",(publisher_block,))
    return True,available


def compare(report,company):
    comparison={"status":"NOT_COMPARABLE","notice":"Same-period consolidated revenue and available profit comparisons. Arithmetic proximity does not verify identical definitions or source truth."}
    if not company or report["isin"]!=company.get("isin"):return comparison
    q=company.get("quarterly_financials") or {}
    if q.get("latest_period")!=report["period"]:return comparison
    rows=[r for r in q.get("items",[]) if r.get("metric")=="revenue"]
    if len(rows)!=1:return comparison
    v=rows[0].get("latest_value")
    from math import isfinite
    if type(v) not in (float,int) or not isfinite(v) or v<0:return comparison
    observed=report["quarter"]["revenue"]
    difference=round(v-observed,6)
    tolerance=max(0.1,abs(observed)*.01)
    result={**comparison,"status":"WITHIN_ILLUSTRATIVE_TOLERANCE" if abs(difference)<=tolerance else "REVENUE_DIFFERENCE_REVIEW",
            "provider_revenue_cr":v,"issuer_operating_revenue_cr":observed,"difference_cr":difference,"tolerance_cr":tolerance}
    # Provider net profit may refer to total consolidated profit or profit
    # attributable to owners. Compare both and disclose the ambiguity.
    # A match is arithmetic corroboration, not identical accounting scope.
    profit=[r for r in q.get("items",[]) if r.get("metric")=="net_profit"]
    result["profit_comparison"]={"status":"NOT_COMPARABLE"}
    if len(profit)!=1:return result
    actual=profit[0].get("latest_value")
    if type(actual) not in (float,int) or not isfinite(actual):return result
    refs=[]
    for field in ("net_profit","owners_profit"):
        reported=report.get("quarter",{}).get(field)
        if type(reported) not in (int,float) or not isfinite(reported):continue
        delta=round(actual-reported,6);limit=max(.1,abs(reported)*.01)
        refs.append({"basis":field.upper(),"issuer_profit_cr":reported,"difference_cr":delta,
            "tolerance_cr":limit,"within_tolerance":abs(delta)<=limit})
    if len(refs)!=2:return result
    matched=[r["basis"] for r in refs if r["within_tolerance"]]
    result["profit_comparison"]={"status":"PROFIT_DIFFERENCE_REVIEW" if not matched else
        "BOTH_BASES_WITHIN_TOLERANCE" if len(matched)==2 else "ONE_REPORTED_BASIS_WITHIN_TOLERANCE",
        "provider_profit_cr":actual,"references":refs,"matching_bases":matched,
        "notice":"Total consolidated and owners' profit are different reported concepts. Arithmetic proximity does not independently establish identical definitions."}
    return result

def current_quarter(row,links,instant,today,allow_index):
    """Same provenance gate for the filing display and its strategy consumer."""
    try:
        e=json.loads(row["payload"])
        isin=row["isin"]
        if isin in links:
            period,url=links[isin]
        elif allow_index:
            period=date.fromisoformat(row["period"]);url=row["source_url"]
            stamp=datetime.fromisoformat(row["attempted_at"])
            if not (timedelta(0)<=instant-stamp<=timedelta(hours=24) and e.get("acquisition_method")==INDEX_METHOD
                    and e.get("index_source")==INDEX and re.fullmatch(r"[a-f0-9]{64}",e.get("index_sha256",""))):return None
        else:return None
        if not (e["isin"]==isin and e["period"]==period.isoformat() and e["source_url"]==url
                and fresh_period(period,today) and valid_url(url) and e["scope"]=="CONSOLIDATED"
                and e["units"]=="INR_CRORE" and re.fullmatch(r"[a-f0-9]{64}",e.get("source_sha256",""))):return None
        return e
    except (ValueError,TypeError,KeyError,AttributeError):return None


def cached_current_quarters(connect,instant,identities,path=PATH):
    if not identities or not permitted():return {}
    today=instant.astimezone(IST).date()
    links=read_manifest(today,path)
    allow_index=index_permitted()
    with closing(connect()) as db:
        _table(db)
        rows=db.execute("SELECT * FROM nse_financial_filings WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
                        ((instant-timedelta(days=7)).isoformat(),instant.isoformat()))
        return {r["isin"]:{**e,"retrieved_at":r["attempted_at"]} for r in rows
                if r["isin"] in identities and (e:=current_quarter(r,links,instant,today,allow_index)) is not None}


def current_annual(row,lead,today):
    if lead is None:return None
    period,url,index_hash=lead
    try:
        evidence=json.loads(row["payload"])
        if (annual_provenance_matches(evidence,index_hash)
                and annual_document_valid(evidence,row["isin"],period,url,today)):
            return {**evidence,"retrieved_at":row["attempted_at"],"status":"REPORTED_ANNUAL_FILING","qualified":False}
    except (ValueError,TypeError,KeyError,AttributeError):pass
    return None


def approved_annual_rows(db,instant,today,links,annual_manifest_links,allow_index,*,identities=None):
    """Revalidate annual documents against the independent 30-day index lead.

    Quarterly decision freshness and annual index provenance are different
    windows. A valid annual document must not disappear just because a
    successful quarterly row is older than the seven-day display query.
    A changed/revoked explicit grant or newer index lead still invalidates it.
    """
    if not allow_index and annual_manifest_links is None:return {}
    annual_links=annual_manifest_links or {}
    params=((instant-timedelta(days=30)).isoformat(),instant.isoformat())
    leads={}
    if allow_index:
        leads={r["isin"]:r for r in db.execute("""SELECT * FROM nse_financial_filings
            WHERE status IN ('AVAILABLE','UNAVAILABLE') AND payload IS NOT NULL
            AND attempted_at BETWEEN ? AND ?""",params)}
    approved={}
    for row in db.execute("""SELECT * FROM nse_annual_financial_filings
            WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?""",params):
        isin=row["isin"]
        if identities is not None and isin not in identities:continue
        lead=annual_source(isin,annual_links,None if isin in links else leads.get(isin),today,instant,allow_index)
        evidence=current_annual(row,lead,today)
        if evidence is not None:approved[isin]=evidence
    return approved


def partial_annual_rows(db,instant,today,links,annual_manifest_links,allow_index,*,identities):
    """Recover only currently authorized, exact, audited income-only facts."""
    if not identities or not allow_index and annual_manifest_links is None:return {}
    params=((instant-timedelta(days=7)).isoformat(),instant.isoformat())
    leads={}
    if allow_index:
        leads={r["isin"]:r for r in db.execute("""SELECT * FROM nse_financial_filings
            WHERE status IN ('AVAILABLE','UNAVAILABLE') AND payload IS NOT NULL
            AND attempted_at BETWEEN ? AND ?""",((instant-timedelta(days=30)).isoformat(),instant.isoformat()))}
    found={}
    for row in db.execute("""SELECT * FROM nse_annual_financial_filings
            WHERE status='UNAVAILABLE' AND payload IS NOT NULL AND attempted_at BETWEEN ? AND ?""",params):
        isin=row["isin"]
        if isin not in identities:continue
        lead=annual_source(isin,annual_manifest_links or {},None if isin in links else leads.get(isin),today,instant,allow_index)
        if not lead:continue
        period,url,index_hash=lead
        try:
            value=json.loads(row["payload"])
            if (value.get("status")=="REPORTED_AUDITED_INCOME_ONLY" and value.get("qualified") is False
                    and value.get("cash_flow_valuation_eligible") is False
                    and annual_provenance_matches(value,index_hash)
                    and annual_income_valid(value,isin,period,url,today)
                    and not annual_document_valid(value,isin,period,url,today)):
                # No partial cash leaves or share counts can be consumed as a
                # completed annual filing via this distinct display contract.
                found[isin]={k:value[k] for k in ("isin","period","board_approval_date","scope","units",
                    "year_to_date","year_to_date_start","year_to_date_audit_status","audit_opinion","source_url","source_sha256","parser_revision","acquisition_method",
                    "status","qualified","cash_flow_valuation_eligible")}
                found[isin]["retrieved_at"]=row["attempted_at"]
                found[isin]["missing_evidence"]=["COMPLETE_AUDITED_CASH_FLOW_REQUIRED"]
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return found


def cached_current_annuals(connect,instant,identities,path=PATH):
    """Read exact currently authorized annual receipts independently of ranking."""
    if not identities or not permitted():return {}
    today=instant.astimezone(IST).date()
    links=read_manifest(today,path)
    annual_links=annual_manifest(today,path)
    with closing(connect()) as db:
        _table(db)
        return approved_annual_rows(db,instant,today,links,annual_links,index_permitted(),identities=identities)


def cached_statement_research(connect, instant, path=PATH):
    """Read current native statements without depending on any price shortlist."""
    if not permitted():
        return {}, {}
    today = instant.astimezone(IST).date()
    links = read_manifest(today, path)
    annual_links = annual_manifest(today, path)
    allow_index = index_permitted()
    with closing(connect()) as db:
        _table(db)
        annuals = approved_annual_rows(db, instant, today, links, annual_links, allow_index)
        quarters = {}
        for row in db.execute("""SELECT * FROM nse_financial_filings WHERE status='AVAILABLE'
            AND attempted_at BETWEEN ? AND ? ORDER BY attempted_at DESC,isin""",
            ((instant-timedelta(days=7)).isoformat(), instant.isoformat())):
            evidence = current_quarter(row, links, instant, today, allow_index)
            if evidence is not None:
                quarters[row["isin"]] = {**evidence, "retrieved_at": row["attempted_at"],
                    "status": "REPORTED_CONSOLIDATED_FILING", "qualified": False}
    return annuals, quarters


def attach(snapshot,connect,instant,path=PATH):
    summary={"status":"DISABLED_OR_NOT_AUTHORIZED","matched_companies":0,"notice":NOTICE}
    snapshot["independent_financial_filings"]=summary
    if not snapshot.get("enabled") or not permitted():return snapshot
    today=instant.astimezone(IST).date()
    links=read_manifest(today,path)
    annual_manifest_links = annual_manifest(today, path)
    annual_links = annual_manifest_links or {}
    allow_index = index_permitted()
    with closing(connect()) as db:
        _table(db)
        saved={r["isin"]:r for r in db.execute("SELECT * FROM nse_financial_filings WHERE status='AVAILABLE' AND attempted_at BETWEEN ? AND ?",
            ((instant-timedelta(days=7)).isoformat(),instant.isoformat()))}
        approved_annual=approved_annual_rows(db,instant,today,links,annual_manifest_links,allow_index)
        audited=audited_capital.cached(db,instant,include_conflicts=True) if allow_index and snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" else {}
    if snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY":
        from . import independent_valuation,valuation_scenarios
        if independent_valuation.permitted():
            summary["reported_cash_flow_research"]=valuation_scenarios.reported_coverage(approved_annual.values(),instant)
    matched=set();annual_matched=set();audited_matched=set();audited_conflicts=set()
    priority_items=list(identify_priority(snapshot))
    recovered={};recovery_conflicts=set();recovered_matches=set();partial={}
    with closing(connect()) as db:
        partial=partial_annual_rows(db,instant,today,links,annual_manifest_links,allow_index,identities={i for _,i in priority_items})
    if snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY":
        from . import filing_recovery
        recovered,recovery_conflicts=filing_recovery.current_statements(connect,{i for _,i in priority_items},instant)
    for item,isin in priority_items:
        item.pop("issuer_filing_events",None)
        item.pop("partial_annual_income_evidence",None)
        if isin in partial and isin not in approved_annual:
            item["partial_annual_income_evidence"]=dict(partial[isin])
        item.pop("recovered_annual_financial_evidence",None)
        item.pop("recovered_quarterly_financial_evidence",None)
        item.pop("recovered_filing_conflict",None)
        for annual,key in ((True,"recovered_annual_financial_evidence"),(False,"recovered_quarterly_financial_evidence")):
            lane=(isin,annual)
            if lane in recovery_conflicts:
                item["recovered_filing_conflict"]=True
                continue
            value=recovered.get(lane)
            if not value:continue
            native=approved_annual.get(isin) if annual else (
                current_quarter(saved[isin],links,instant,today,allow_index) if isin in saved else None)
            if native:
                if native["period"]==value["period"] and native["source_sha256"]!=value["source_sha256"]:
                    item["recovered_filing_conflict"]=True
                continue
            # Explicit operator-selected evidence must not be silently replaced.
            if isin in (annual_links if annual else links):continue
            item[key]=dict(value)
            recovered_matches.add(lane)
        item.pop("independent_financial_evidence",None)
        item.pop("independent_annual_financial_evidence",None)
        if isin in approved_annual:
            annual_e=approved_annual[isin]
            item["independent_annual_financial_evidence"]=dict(annual_e)
            annual_matched.add(isin)
            try:
                row=audited.get(isin)
                period=date.fromisoformat(annual_e["period"])
                if row and row["annual_hash"]==annual_e["source_sha256"]:
                    note=json.loads(row["payload"])
                    if (note["annual_source_sha256"]==row["annual_hash"]
                            and audited_capital.archive_url(note["source_url"],note["nse_symbol"],period)
                            and all(re.fullmatch(r"[a-f0-9]{64}",note[k]) for k in ("source_sha256","index_sha256"))):
                        comparison=audited_capital.filing_comparison(note,annual_e)
                        note={**note,"retrieved_at":row["attempted_at"]}
                        if row["status"]=="AVAILABLE" and comparison=="MATCHED":
                            item["independent_annual_financial_evidence"]["audited_share_observation"]=note
                            audited_matched.add(isin)
                        elif row["status"]=="CONFLICT_REVIEW_REQUIRED" and comparison==audited_capital.OWNER_PROFIT_CONFLICT:
                            item["independent_annual_financial_evidence"]["audited_share_research"]=note
                            audited_conflicts.add(isin)
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        if isin not in saved:continue
        row=saved[isin];e=current_quarter(row,links,instant,today,allow_index)
        if e is None:continue
        # Recompute from the normalized provider statement, not an arbitrary
        # cached summary; its original section timestamp must still be current.
        company=item.get("company_evidence") or {}
        current_company={}
        try:
            from . import quarterly_financials
            block=company["sections"]["quarterly_income"];stamp=datetime.fromisoformat(block["source"]["retrieved_at"])
            if company.get("isin")==isin and stamp.tzinfo is not None and instant-timedelta(hours=24)<=stamp<=instant:
                current_company={"isin":isin,"quarterly_financials":quarterly_financials.summarize(company,today)}
        except (ValueError,TypeError,KeyError,AttributeError):pass
        item["independent_financial_evidence"]={**e,"retrieved_at":row["attempted_at"],"status":"REPORTED_CONSOLIDATED_FILING",
            "comparison":compare(e,current_company),"notice":NOTICE}
        matched.add(isin)
    from . import issuer_filing_lifecycle
    issuer_filing_lifecycle.attach(snapshot,connect,instant,priority_items)
    summary.update(status="REPORTED_FILINGS_AVAILABLE" if matched or annual_matched else
                   "AWAITING_EVIDENCE" if links or annual_links or allow_index else "AWAITING_OFFICIAL_LINKS",
                   matched_companies=len(matched), annual_matched_companies=len(annual_matched),
                   audited_income_only_companies=len(partial),
                   audited_share_matched_companies=len(audited_matched),
                   audited_share_conflict_companies=len(audited_conflicts),
                   recovered_research_annual_companies=sum(annual for _,annual in recovered_matches),
                   recovered_research_quarterly_companies=sum(not annual for _,annual in recovered_matches),
                   supplied_links=len(links), supplied_annual_links=len(annual_links),
                   annual_manifest_status="INVALID" if annual_manifest_links is None else
                   "CONFIGURED" if annual_links else "NO_LINKS")
    return snapshot
