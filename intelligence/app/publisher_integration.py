"""Typed alternate publisher observations consumed by existing public research.

No change to signed valuation, complete composition or mandate review gates.
"""
from datetime import datetime,timedelta,date
from pathlib import Path
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from math import isfinite
import os,re,sqlite3
from . import trusted_publisher_recovery as p, fund_local_evidence as local

VERSION="PUBLISHER-DECISION-INTEGRATION-1"
FEE_BASIS="TRUSTED_PUBLISHER_DIRECT"

def _connect():
    path=Path(os.getenv("ATLAS_RESEARCH_SNAPSHOT_DB","/app/ingestion-data/research_snapshots.sqlite3"))
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)
    db.row_factory=sqlite3.Row
    return db

def ledger(instant,connect=_connect):
    try:return p.current(connect,instant,limit=None)
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):return {"status":"UNAVAILABLE","receipts":[]}

def obj(v):return v if isinstance(v,dict) else {}
def number(v):return type(v) in (int,float) and isfinite(v) and abs(v)<=1e15
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None

def select(data,identity,objective,instant,*,allow_receipt_only=False):
    grants=p.manifest(instant)
    result=[]
    for r in data.get("receipts",[]):
        try:
            if (r.get("identity")==p.WATCH_SCOPE and r.get("objective")==objective and objective in ("BULK_DEALS","BLOCK_DEALS") and r.get("status")=="OFFICIAL_SHARED_DEAL_FILE" and r.get("qualified") is False
                and p.shared_deal_scope(r["publisher"],objective,p.WATCH_SCOPE,"DOCUMENT",r["url"]) and digest(r["sha256"])
                and p.active({**r,"kind":"DOCUMENT","root_url":r.get("root_url",r["url"])},grants)):
                stamp=datetime.fromisoformat(r["retrieved_at"]);v=obj(obj(r.get("observation")).get("by_isin")).get(identity)
                if stamp.tzinfo is not None and instant-timedelta(hours=24)<=stamp<=instant and isinstance(v,dict) and v.get("isin")==identity and v.get("qualified") is False:
                    result.append({**r,"identity":identity,"status":"OFFICIAL_DEAL_SIDES_EXACT_ISIN","observation":v})
                continue
            if (r["identity"]!=identity or r["objective"]!=objective or r["qualified"] is not False
                or not digest(r["sha256"]) or not p.valid_url(r["url"],r["publisher"])
                or not p.active({**r,"kind":"DOCUMENT","root_url":r.get("root_url",r["url"])},grants)
                or (not isinstance(r.get("observation"),dict) and not (
                    allow_receipt_only and r.get("status")=="DOCUMENT_RECEIPT_ONLY"))):continue
            stamp=datetime.fromisoformat(r["retrieved_at"])
            if stamp.tzinfo is not None and instant-timedelta(hours=24)<=stamp<=instant:result.append(r)
        except (ValueError,TypeError,KeyError,AttributeError):continue
    return result

def statement(r,today):
    from . import nse_financial_filings as f
    try:
        v=dict(r["observation"]);annual=r["objective"]=="ANNUAL_AUDITED";period=local.day(v["period"])
        if (r["status"]!="TYPED_STATEMENT_RESEARCH_ONLY" or r["objective"] not in ("ANNUAL_AUDITED","QUARTERLY_FILING")
            or v["isin"]!=r["identity"] or v["scope"]!="CONSOLIDATED" or v["units"]!="INR_CRORE"
            or v["parser_revision"]!=f.PARSER_REVISION or not digest(r["sha256"])
            or not p.compatible(r["publisher"],r["objective"],r["identity"]) or not p.valid_url(r["url"],r["publisher"])
            or not (f.annual_period(period,today) if annual else f.fresh_period(period,today))
            or not period<=local.day(v["board_approval_date"])<=today):return None
        return {**v,"source_url":r["url"],"source_sha256":r["sha256"],"publisher":r["publisher"],
                "retrieved_at":r["retrieved_at"],"status":"TRUSTED_PUBLISHER_STATEMENT_RESEARCH_ONLY",
                "acquisition_method":VERSION,"qualified":False}
    except (ValueError,TypeError,KeyError,AttributeError):return None

def valid_annual(v,today):
    from . import nse_financial_filings as f
    try:
        period=local.day(v["period"]);cash=v["cash_flow_ytd"]
        return (v["acquisition_method"]==VERSION and v["status"]=="TRUSTED_PUBLISHER_STATEMENT_RESEARCH_ONLY"
            and v["qualified"] is False and v["parser_revision"]==f.PARSER_REVISION
            and p.compatible(v["publisher"],"ANNUAL_AUDITED",v["isin"])
            and p.valid_url(v["source_url"],v["publisher"]) and digest(v["source_sha256"])
            and f.annual_period(period,today) and v["scope"]=="CONSOLIDATED" and v["units"]=="INR_CRORE"
            and v["year_to_date_start"]==date(period.year-1,4,1).isoformat()
            and v["year_to_date_audit_status"]=="Audited"
            and cash["period_basis"]=="FULL_FISCAL_YEAR" and cash["component_sign_basis"]=="AS_REPORTED"
            and number(cash["operating_cash_flow_cr"]))
    except (ValueError,TypeError,KeyError,AttributeError):return False

def latest_statement(rows,today):
    values=[v for r in rows if (v:=statement(r,today))]
    if not values:return None,False
    period=max(v["period"] for v in values);values=[v for v in values if v["period"]==period]
    def economic(v):return {k:x for k,x in v.items() if k not in ("source_url","source_sha256","retrieved_at","publisher")}
    if any(economic(v)!=economic(values[0]) for v in values[1:]):return None,True
    return max(values,key=lambda v:v["retrieved_at"]),False

def parse_rss(raw,publisher,instant):
    from xml.etree import ElementTree as ET
    if not isinstance(raw,bytes) or not 0<len(raw)<=2_000_000:raise ValueError("RSS_SIZE_OR_DTD")
    text=raw.decode("utf-8-sig")
    if "<!doctype" in text.casefold() or "<!entity" in text.casefold():raise ValueError("RSS_SIZE_OR_DTD")
    try:root=ET.fromstring(text)
    except ET.ParseError:raise ValueError("RSS_XML") from None
    if root.tag!="rss" or len(root.findall("channel"))!=1:raise ValueError("RSS_SCHEMA")
    rows=root.findall("channel/item")
    if not 1<=len(rows)<=500:raise ValueError("RSS_ROWS")
    found={}
    for row in rows:
        try:
            fields={k:row.findall(k) for k in ("title","link","pubDate")}
            if any(len(v)!=1 for v in fields.values()):continue
            title=" ".join((fields["title"][0].text or "").split());link=fields["link"][0].text
            stamp=parsedate_to_datetime(fields["pubDate"][0].text)
            if not 1<=len(title)<=300 or stamp.tzinfo is None or not instant-timedelta(days=30)<=stamp<=instant:continue
            # Query-bearing item links are display-only; never fetched.
            u=urlsplit(link)
            if u.scheme!="https" or u.netloc not in p.HOSTS[publisher] or u.fragment or not u.path or len(link)>1000:continue
            found[link]={"title":title,"url":link,"published_at":stamp.isoformat(),"publisher":publisher,
                         "status":"DATED_OFFICIAL_HEADLINE_ONLY","qualified":False}
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):continue
    return sorted(found.values(),key=lambda r:r["published_at"],reverse=True)[:50]

def combine_tri(loaded,downloaded,operator_csv,instant,*,data=None):
    """Separate publisher transport; never splice or revive a conflict."""
    from . import official_tri
    base=official_tri.combine(loaded,downloaded,operator_csv)
    data=ledger(instant) if data is None else data
    name="BSE 100 TRI";candidates=[];conflicts=set(base.get("tri_conflicts",[]))
    observed=[source["indices"][name] for source in (loaded,downloaded,operator_csv or {})
              if name in source.get("indices",{})]
    today=instant.astimezone(p.IST).date()
    for r in select(data,name,"BENCHMARK_TRI",instant):
        try:
            if r["status"]!="GROSS_TRI_CANDIDATE" or r["observation"]["benchmark"]!=name:continue
            import csv,io
            out=io.StringIO();w=csv.writer(out);w.writerow(["IndexName","Date","Total Returns Index"])
            for v in r["observation"]["points"]:w.writerow([name,v["date"],format(v["tri"],".8f").rstrip("0").rstrip(".")])
            values={local.day(v["date"]):v["tri"] for v in p.parse_tri(out.getvalue().encode(),today)}
            if any(official_tri.conflicting_marks(old,values) for old in observed):
                conflicts.add(name)
            observed.append(values)
            candidates.append((values,{"status":"AUTHORIZED_TRUSTED_PUBLISHER_CSV","source_url":r["url"],
                    "source_sha256":r["sha256"],"retrieved_at":r["retrieved_at"]}))
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):continue
    old=base["indices"].get(name,{})
    usable=[(values,origin) for values,origin in candidates if old.keys()<=values.keys()]
    if usable and name not in conflicts:
        # Deterministic selection of one whole source, independent of receipt
        # order. Never splice disjoint dates or replace a fuller native series.
        series,origin=max(usable,key=lambda item:(len(item[0]),max(item[0]),item[1]["source_sha256"]))
        base["indices"][name]=series;base["downloaded_tri_provenance"][name]=origin
        base["operator_tri_provenance"].pop(name,None)
    for n in conflicts:
        base["indices"].pop(n,None);base["downloaded_tri_provenance"].pop(n,None);base["operator_tri_provenance"].pop(n,None)
    base["tri_conflicts"]=sorted(conflicts)
    return base

def fee(row,receipts,instant,*,native_candidates=()):
    context=row.setdefault("fund_evidence",{});code=row["identifier"];isin=row.get("isin_growth")
    today=instant.astimezone(p.IST).date();candidates=[]
    for r in receipts:
        try:
            v=r["observation"];day=local.day(v["ter_date"])
            if (r["status"]!="TYPED_FUND_DISCLOSURE_CANDIDATE" or str(v["scheme_code"])!=code
                or v["isin_growth"]!=isin or v["plan"]!="DIRECT" or v["option"]!="GROWTH"
                or not 0<=(today-day).days<=7 or not local.num(v["ter_percent"],0,100)):continue
            candidates.append((day,v["ter_percent"],r))
        except (ValueError,KeyError,TypeError):continue
    if not candidates:return False
    if context.get("ter_status")=="CONFLICTING_SAME_DATE_TER":return True
    # Compare against the current native sources, not just a cached shortlist
    # projection. A missing cached fee must not hide a same-day disagreement
    # or let an older publisher receipt outrank a newer native observation.
    for native_date,_,native_value in native_candidates:
        try:
            day=local.day(native_date)
            if 0<=(today-day).days<=90 and local.num(native_value,0,100):
                candidates.append((day,native_value,None))
        except (ValueError,TypeError,KeyError):continue
    if context.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED":
        try:
            if local.num(context["ter_percent"],0,100):candidates.append((local.day(context["ter_date"]),context["ter_percent"],None))
        except (ValueError,TypeError,KeyError):pass
    latest=max(v[0] for v in candidates);same=[v for v in candidates if v[0]==latest]
    if max(v[1] for v in same)-min(v[1] for v in same)>.0002:
        for k in ("ter_percent","ter_basis","ter_date","ter_source_sha256"):context.pop(k,None)
        context.update(ter_status="CONFLICTING_SAME_DATE_TER",ter_conflict_date=latest.isoformat())
        return True
    if any(v[2] is None for v in same):
        # A native fee already projected for this date can remain. Do not
        # promote an unprojected native fee or retain an older cached fee.
        if context.get("ter_date")!=latest.isoformat():
            for k in ("ter_status","ter_percent","ter_basis","ter_date","ter_source_sha256"):context.pop(k,None)
        # An equal same-day publisher receipt may fill a missing projection;
        # a strictly older publisher receipt cannot.
        if context.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED" or not any(v[2] is not None for v in same):return False
    day,value,r=min((v for v in same if v[2] is not None),key=lambda v:v[2]["sha256"])
    context.update(ter_status="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED",ter_percent=value,
                   ter_date=day.isoformat(),ter_basis=FEE_BASIS,ter_source_sha256=r["sha256"])
    return False

def holding_review(row,category,receipts,instant):
    from .fund_holdings_binding import CurrentHoldings
    code=row["identifier"];isin=row.get("isin_growth");today=instant.astimezone(p.IST).date();candidates=[]
    for r in receipts:
        try:
            v=r["observation"];day=local.day(v["portfolio_date"])
            if (str(v["scheme_code"])!=code or v["isin_growth"]!=isin or not 0<=(today-day).days<=60
                or r["status"]!="TYPED_FUND_DISCLOSURE_CANDIDATE"):continue
            weights={h["isin"]:h["weight_percent"] for h in v["holdings"]}
            if len(weights)!=len(v["holdings"]) or not weights or any(not local.num(w,.000001,100) for w in weights.values()) or sum(weights.values())>100.05:continue
            candidates.append((day,r,weights))
        except (ValueError,TypeError,KeyError,AttributeError):continue
    if not candidates:return False
    latest=max(v[0] for v in candidates);chosen=[v for v in candidates if v[0]==latest]
    reference=CurrentHoldings(instant).lookup(category,code,isin);conflict=False;matched=0
    for n,(_,_,a) in enumerate(chosen):
        others=[b for _,_,b in chosen[n+1:]]
        if reference and reference[1]==latest.isoformat():others.append({h["isin"]:h["weight_percent"] for h in reference[2]})
        for b in others:
            shared=a.keys()&b.keys();matched=max(matched,len(shared))
            if any(abs(a[k]-b[k])>.0002 for k in shared):conflict=True
    row.setdefault("fund_evidence",{})["publisher_holdings_review"]={"status":"CONFLICT_REVIEW" if conflict else "REPORTED_HOLDINGS_RESEARCH_ONLY",
        "portfolio_date":latest.isoformat(),"source_hashes":sorted({r["sha256"] for _,r,_ in chosen}),
        "reported_weight_percent":round(sum(chosen[0][2].values()),6),"matched_securities":matched,
        "complete_portfolio_verified":False,"qualified":False}
    if conflict:
        row["growth_outlook"]=None;row["tier"]="DRIVER_REVIEW";row["action"]="REVIEW_BEFORE_NEW_SIP"
    return conflict

def mandates(row,receipts,instant):
    from . import fund_mandates
    context=row.setdefault("fund_evidence",{});code=row["identifier"];isin=row.get("isin_growth")
    if not isinstance(isin,str):return False
    notices=[]
    for r in receipts:
        try:
            v=r["observation"]
            if r["status"]!="MANDATE_CHANGE_CANDIDATE" or v["source_sha256"]!=r["sha256"] or v["source_url"]!=r["url"]:continue
            if not re.fullmatch(re.escape(v["scheme_name"])+r"\s*[-–:]\s*Direct(?: Plan)?\s*[-–:]\s*Growth(?: Option)?",row["name"],re.I):continue
            value={**v,"scheme_code":code,"isin_growth":isin,"status":"PUBLISHER_CHANGE_LINKED_SCHEME_RESEARCH_ONLY","qualified":False}
            if fund_mandates._valid_observation(value,instant.astimezone(p.IST).date()):notices.append(value)
        except (ValueError,TypeError,KeyError,AttributeError):continue
    if not notices:return False
    previous=context.get("reported_mandate_changes",[])
    context["alternate_reported_mandate_changes"]=notices
    context["reported_mandate_changes"]=(previous if isinstance(previous,list) else [])+notices
    context["reported_mandate_timeline"]=fund_mandates.reported_timeline(context["reported_mandate_changes"],instant.astimezone(p.IST).date())
    return bool(fund_mandates.notice_conflicts(obj(context.get("benchmark_context")),notices,code,isin,row["nav_date"]))

def apply(report,snapshot,instant):
    data=snapshot.get("_trusted_publisher_evidence") or {};today=instant.astimezone(p.IST).date()
    if not data.get("receipts"):return report
    native=p.native_observations(report,snapshot,instant)
    from . import publisher_formats
    # Revalidate current root scope even if the snapshot was assembled before a
    # local permission change. Never allow a stale root to authorize another.
    scoped=[]
    for identity,objective in {(r.get("identity"),r.get("objective")) for r in data["receipts"] if isinstance(r,dict)}:
        scoped.extend(select(data,identity,objective,instant))
    reviews=p.reconcile(scoped,native)
    for row in report.get("stocks",[]):
        identity=row["isin"];findings=[v for v in reviews if v["identity"]==identity]
        annual,ac=latest_statement(select(data,identity,"ANNUAL_AUDITED",instant),today)
        quarter,qc=latest_statement(select(data,identity,"QUARTERLY_FILING",instant),today)
        share_receipts=select(data,identity,"SHARE_CAPITAL",instant)
        shares,sc=latest_share(share_receipts,today)
        aggregate=[r for r in share_receipts if r["status"]=="REPORTED_AGGREGATE_CAPITAL_RESEARCH_ONLY" and r["observation"].get("isin")==identity]
        if aggregate:
            newest=max(r["observation"]["period"] for r in aggregate)
            latest=[r for r in aggregate if r["observation"]["period"]==newest]
            if any(r["observation"]["reported_capital"]!=latest[0]["observation"]["reported_capital"] for r in latest):sc=True
            else:
                r=latest[0]
                row["reported_aggregate_capital"]={**r["observation"],"source_url":r["url"],"source_sha256":r["sha256"]}
        pdfs=[r for r in select(data,identity,"QUARTERLY_FILING",instant) if r["status"]=="ISSUER_PDF_QUARTER_RESEARCH_ONLY"]
        pdf,pdf_conflict=publisher_formats.latest_pdf_quarter(pdfs,identity,today)
        conflict=ac or qc or sc or pdf_conflict or any(v["status"]=="CONFLICT_REVIEW" for v in findings)
        if not (annual or quarter or shares or pdf or conflict or findings):continue
        row["alternate_source_review"]={"status":"CONFLICT_REVIEW" if conflict else "RESEARCH_ONLY","findings":findings,"qualified":False}
        if conflict:
            row.pop("valuation_scenario",None);row["action"]="WATCH_FOR_CONFIRMATION"
            # A newly reconciled alternate filing can contradict the provider
            # scenario assembled earlier in the same report.
            row["growth_outlook"]=None
            row.pop("personal_cash_scenarios",None)
            row["automated_valuation"]={"status":"AWAITING_EVIDENCE","reason":"CONFLICTING_ARCHIVE_FILING_EVIDENCE","qualified":False,
                                        "missing_dependencies":["CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE"]}
            continue
        if shares:
            row.setdefault("automated_valuation",{"status":"AWAITING_EVIDENCE","qualified":False})["alternate_share_capital"]={k:shares[k] for k in ("period","share_capital","source_url","source_sha256","qualified")}
        if pdf and not quarter:
            row["alternate_quarterly_statement"]=pdf
        if quarter:
            from . import research_synthesis
            row["alternate_quarterly_statement"]={"status":"REPORTED_CONSOLIDATED_QUARTER_RESEARCH_ONLY",
                "period":quarter["period"],"income":quarter["quarter"],
                "valuation_inputs":research_synthesis.filing_valuation_inputs(quarter,local.day(quarter["period"])),
                "source_url":quarter["source_url"],"source_sha256":quarter["source_sha256"],"qualified":False}
        if annual:
            from . import integrated_valuation,audited_capital
            av=row.setdefault("automated_valuation",{"status":"AWAITING_EVIDENCE","qualified":False});notes=[]
            for r in select(data,identity,"VALUATION_CAPITAL",instant):
                v=r["observation"]
                if r["status"]=="AUDITED_CAPITAL_CANDIDATE" and audited_capital.agrees_with_annual(v,annual):
                    notes.append({**v,"source_url":r["url"],"source_sha256":r["sha256"]})
            if notes:
                economic=lambda v:{k:x for k,x in v.items() if k not in ("source_url","source_sha256")}
                if all(economic(v)==economic(notes[0]) for v in notes):av["alternate_audited_capital"]=notes[0]
                else:
                    row["alternate_source_review"]["status"]="CONFLICT_REVIEW"
                    row.pop("valuation_scenario",None);row["action"]="WATCH_FOR_CONFIRMATION"
                    row["automated_valuation"]={"status":"AWAITING_EVIDENCE","reason":"CONFLICTING_AUDITED_CAPITAL_EVIDENCE",
                        "missing_dependencies":["CONFLICTING_TRUSTED_PUBLISHER_EVIDENCE"],"qualified":False}
                    continue
            if not av.get("source_bound_input_packet"):
                packet=integrated_valuation.source_bound_input_packet(annual,{},row.get("valuation_reference_price"),today,alternate=True)
                if packet:
                    packet["acquisition_basis"]=VERSION;packet["annual_retrieved_at"]=annual["retrieved_at"]
                    packet["missing_reviews"].append("INDEPENDENTLY_REVIEWED_ALTERNATE_PUBLISHER_BASIS_REQUIRED")
                    av["source_bound_input_packet"]=packet
    from .fund_live_evidence import CurrentSources
    fee_sources=CurrentSources(instant)
    for group in report.get("funds",[]):
        for row in group["items"]:
            code=row["identifier"];findings=[v for v in reviews if v["identity"]==code]
            fee_receipts=select(data,code,"SCHEME_TER",instant)
            fc=False
            if fee_receipts:
                try:
                    current_fees=fee_sources.fee_candidates(code,row.get("isin_growth"))
                    fc=fee(row,fee_receipts,instant,native_candidates=current_fees)
                except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
                    # A failed comparison is not a positive fee observation.
                    context=row.setdefault("fund_evidence",{})
                    if context.get("ter_status")!="CONFLICTING_SAME_DATE_TER":
                        for k in ("ter_percent","ter_basis","ter_date","ter_source_sha256","ter_status"):context.pop(k,None)
                        context["ter_status"]="CURRENT_TER_COMPARISON_UNAVAILABLE"
            hc=holding_review(row,group["category"],select(data,code,"SCHEME_HOLDINGS",instant),instant)
            mc=mandates(row,select(data,code,"SCHEME_MANDATE",instant),instant)
            conflict=fc or hc or mc or any(v["status"]=="CONFLICT_REVIEW" for v in findings)
            if conflict:row["action"]="REVIEW_BEFORE_NEW_SIP"
            if findings or conflict:row["alternate_source_review"]={"status":"CONFLICT_REVIEW" if conflict else "RESEARCH_ONLY","findings":findings,"qualified":False}
    market=[]
    for publisher in ("RBI","SEBI","MOSPI","BSE"):
        for r in select(data,publisher,"MARKET_CONTEXT",instant):
            if r["status"]=="DATED_PUBLISHER_RELEASES":
                market.extend({**v,"source_sha256":r["sha256"]} for v in r["observation"].get("events",[])[:50]
                              if isinstance(v,dict) and v.get("qualified") is False and isinstance(v.get("published_at"),str))
    report.setdefault("market_context",{})["publisher_releases"]=sorted(market,key=lambda v:v["published_at"],reverse=True)[:30]
    report["market_context"]["indian_macro"]=publisher_formats.macro_context(data,instant)
    return report


def valid_quarter(v,today):
    from . import nse_financial_filings as f
    try:
        period=local.day(v["period"])
        return (v["acquisition_method"]==VERSION and v["status"]=="TRUSTED_PUBLISHER_STATEMENT_RESEARCH_ONLY"
            and v["qualified"] is False and v["parser_revision"]==f.PARSER_REVISION
            and p.compatible(v["publisher"],"QUARTERLY_FILING",v["isin"])
            and p.valid_url(v["source_url"],v["publisher"]) and digest(v["source_sha256"])
            and f.fresh_period(period,today) and v["scope"]=="CONSOLIDATED" and v["units"]=="INR_CRORE"
            and period<=local.day(v["board_approval_date"])<=today
            and v["year_to_date_audit_status"] in ("Audited","Unaudited"))
    except (ValueError,TypeError,KeyError,AttributeError):return False

def conflicts(native,alternate):
    if not native or not alternate or native.get("period")!=alternate.get("period"):return False
    if any(native.get(k)!=alternate.get(k) for k in ("isin","scope","units","year_to_date_audit_status","audit_opinion")):return True
    # Reconciled leaves are in crore; tolerate at most the same 2-lakh
    # rounding used by the native parser, never merge absent fields.
    def different(a,b):
        if isinstance(a,dict) and isinstance(b,dict):
            return any(different(a[k],b[k]) for k in a.keys()&b.keys())
        if number(a) and number(b):return abs(a-b)>.020001
        if a is None or b is None:return False
        return a!=b
    return any(different(native.get(k),alternate.get(k)) for k in
               ("quarter","year_to_date","cash_flow_ytd","annual_balance_sheet","interim_balance_sheet","reported_share_inputs"))


PLEDGE_COUNTS=("pledged","non_disposal","other_encumbrance","total_encumbered")


def pledge_fields(v):
    """Validate actual reported aggregate counts and percentages; no imputed zero."""
    try:
        total=v["promoter_shares"]
        if type(total) is not int or not 0<total<=10**15:return None
        fields={"promoter_shares":total}
        for k in PLEDGE_COUNTS:
            n=v[k+"_shares"];pct=v[k+"_percent_of_promoter_shares"]
            if type(n) is not int or not 0<=n<=total or not number(pct) or not 0<=pct<=100 or abs(pct-100*n/total)>.020001:return None
            fields[k+"_shares"]=n
        if sum(fields[k+"_shares"] for k in PLEDGE_COUNTS[:3])!=fields["total_encumbered_shares"]:return None
        return fields
    except (TypeError,ValueError,KeyError,AttributeError):return None


def latest_pledge(receipts,isin,today,*,native=None):
    """Merge only current full, separately authorized issuer aggregates.
    
    The caller supplies select()-filtered receipts. Masked/native declaration
    rows are not promoted. Same-period disagreements withhold both sources.
    """
    from . import nse_pledge_filings as pledge
    values=[]
    for r in receipts:
        try:
            if (r.get("status") not in ("TYPED_SHARE_CAPITAL_CANDIDATE","TYPED_OWNERSHIP_AGGREGATE_RESEARCH_ONLY","REPORTED_AGGREGATE_CAPITAL_RESEARCH_ONLY")
                    or r.get("objective")!="SHARE_CAPITAL" or r.get("identity")!=isin
                    or r.get("qualified") is not False or not digest(r["sha256"])
                    or not p.compatible(r["publisher"],"SHARE_CAPITAL",isin) or not p.valid_url(r["url"],r["publisher"])):continue
            v=r["observation"];period=local.day(v["period"])
            if v.get("isin")!=isin or pledge.quarter(period.strftime("%d-%b-%Y"),today)!=period or pledge_fields(v) is None:continue
            fields={k:v[k] for k in ("promoter_shares",*[k+s for k in PLEDGE_COUNTS for s in ("_shares","_percent_of_promoter_shares")])}
            values.append({**fields,"isin":isin,"period":period.isoformat(),"source_sha256":r["sha256"],"source_url":r["url"],
                "publisher":r["publisher"],"retrieved_at":r["retrieved_at"],"acquisition_method":VERSION,
                "status":"REPORTED_QUARTERLY_AGGREGATE","qualified":False,"notice":pledge.NOTICE})
        except (TypeError,ValueError,KeyError,AttributeError):continue
    if native is not None:
        try:
            period=local.day(native["period"])
            if (native.get("isin")==isin and native.get("status")=="REPORTED_QUARTERLY_AGGREGATE"
                    and digest(native.get("source_sha256")) and pledge.archive_url(native.get("source_url"))
                    and pledge.quarter(period.strftime("%d-%b-%Y"),today)==period and pledge_fields(native) is not None):
                values.append(native)
        except (ValueError,TypeError,KeyError,AttributeError):pass
    if not values:return None,False
    latest=max(v["period"] for v in values)
    cohort=[v for v in values if v["period"]==latest]
    if any(pledge_fields(v)!=pledge_fields(cohort[0]) for v in cohort):return None,True
    # Native matching document remains the preferred representation, preserving
    # its separately reconciled capital data and prior capital checkpoints.
    if native in cohort:return native,False
    return max(cohort,key=lambda v:v["retrieved_at"]),False


def valid_share(v,today):
    from . import nse_pledge_filings as pledge,integrated_valuation as iv
    try:
        period=local.day(v["period"])
        return (v["status"]=="TRUSTED_PUBLISHER_SHARE_CAPITAL_RESEARCH_ONLY" and v["acquisition_method"]==VERSION
            and v["qualified"] is False and p.compatible(v["publisher"],"SHARE_CAPITAL",v["isin"])
            and p.valid_url(v["source_url"],v["publisher"]) and digest(v["source_sha256"])
            and pledge.quarter(period.strftime("%d-%b-%Y"),today)==period
            and v["share_capital"]["status"]=="REPORTED_FULL_CONVERSION_CAPITAL"
            and iv.capital_counts(v["share_capital"]) is not None)
    except (ValueError,TypeError,KeyError,AttributeError):return False

def latest_share(receipts,today):
    from .integrated_valuation import capital_counts
    values=[]
    for r in receipts:
        if r.get("status")!="TYPED_SHARE_CAPITAL_CANDIDATE":continue
        v={**r["observation"],"source_url":r["url"],"source_sha256":r["sha256"],
           "publisher":r["publisher"],"retrieved_at":r["retrieved_at"],"qualified":False,
           "status":"TRUSTED_PUBLISHER_SHARE_CAPITAL_RESEARCH_ONLY","acquisition_method":VERSION}
        if v.get("isin")==r["identity"] and valid_share(v,today):values.append(v)
    if not values:return None,False
    day=max(v["period"] for v in values);values=[v for v in values if v["period"]==day]
    if any(capital_counts(v["share_capital"])!=capital_counts(values[0]["share_capital"]) for v in values):return None,True
    return max(values,key=lambda v:v["retrieved_at"]),False
