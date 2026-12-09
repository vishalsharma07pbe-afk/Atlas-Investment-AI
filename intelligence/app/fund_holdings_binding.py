"""Exact current secondary composition and quarterly source binding.

Only digests of public, dated inputs enter the autonomous fund decision.
Read-side verification uses bounded local projections, not provider calls or
full annual/company reports. A matching digest is not official holdings
authentication or a qualified growth forecast.
"""
from contextlib import closing
from datetime import datetime,timedelta
from hashlib import sha256
from pathlib import Path
import json,os,re,sqlite3
from . import fund_portfolios as portfolios,fund_disclosures as disclosures,nav_catalog
from .fund_categories import LABELS

VERSION="FUND-HOLDINGS-INPUT-1"
NOTICE="Current exact secondary composition and fresh quarterly source receipts are required for a cached holdings-based assessment."

def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def stamp(value):
    d=datetime.fromisoformat(value)
    if d.tzinfo is None:raise ValueError("NAIVE_RECEIPT")
    return d

def composition(item,report,equities,category,today):
    try:
        code=item["scheme_code"];isin=item["isin"];fund=item["fund_id"]
        if (not re.fullmatch(r"[1-9][0-9]{5,8}",code) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)
            or not re.fullmatch(r"[A-Za-z0-9:_.-]{1,80}",fund)
            or item.get("source")!=disclosures.SOURCE or item.get("plan")!="DIRECT"
            or item.get("category","").strip().lower()!=LABELS[category]
            or report.get("source")!="TIGZIG_AMC_DERIVED" or report.get("fund_id")!=fund
            or not disclosures._day(report["portfolio_date"],today,60)):return None
        return digest([VERSION,category,code,isin,fund,report["portfolio_date"],
            report["reported_weight_total_percent"],report["asset_allocation_percent"],
            sorted((h["isin"],h["weight_percent"]) for h in equities)])
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None

def quarterly_input(report,isin,instant):
    """Same 24-hour report boundary as fund_growth_drivers; require a dated
    quarterly section as well, so incremental report refresh cannot redate it.
    Absent/expired report is not evidence. An invalid active quarterly receipt
    invalidates the binding, rather than hiding a potentially material change.
    """
    if not report or report.get("historical_cache_only") is True:return None
    retrieved=stamp(report["retrieved_at"])
    if not instant-timedelta(hours=24)<=retrieved<=instant:return None
    if report.get("isin")!=isin:raise ValueError("WRONG_ISSUER")
    block=report.get("sections",{}).get("quarterly_income")
    if not block or block.get("status")!="AVAILABLE":return None
    captured=stamp(block["source"]["retrieved_at"])
    if not retrieved<=captured<=instant or captured<instant-timedelta(hours=24):
        raise ValueError("STALE_QUARTER_RECEIPT")
    return [isin,report["retrieved_at"],block]

def company_digest(equities,reports,instant):
    try:
        rows=[]
        for isin in sorted({h["isin"] for h in equities}):
            value=quarterly_input(reports.get(isin),isin,instant)
            if value is not None:rows.append(value)
        return digest(rows) if rows else None
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None

def pin(item,report,equities,reports,instant,category):
    today=instant.astimezone(portfolios.IST).date()
    c=composition(item,report,equities,category,today)
    q=company_digest(equities,reports,instant)
    if not c or not q:return None
    return {"methodology":VERSION,"isin_growth":item["isin"],"portfolio_date":report["portfolio_date"],
            "composition_sha256":c,"quarterly_sha256":q}

def valid_pin(value):
    try:
        return (isinstance(value,dict) and set(value)=={"methodology","isin_growth","portfolio_date","composition_sha256","quarterly_sha256"}
            and value["methodology"]==VERSION and re.fullmatch(r"INF[A-Z0-9]{9}",value["isin_growth"]) is not None
            and datetime.strptime(value["portfolio_date"],"%Y-%m-%d").date().isoformat()==value["portfolio_date"]
            and all(re.fullmatch(r"[a-f0-9]{64}",value[k]) for k in ("composition_sha256","quarterly_sha256")))
    except (ValueError,TypeError,KeyError,AttributeError):return False

class CurrentHoldings:
    def __init__(self,instant):
        self.instant=instant;self.today=instant.astimezone(portfolios.IST).date()
        self.compositions={};self.quarters={}
    def lookup(self,category,code,isin):
        key=(category,code,isin)
        if key in self.compositions:return self.compositions[key]
        self.compositions[key]=None
        if not portfolios.permitted() or not isinstance(code,str) or not isinstance(isin,str):return None
        try:
            with nav_catalog._LOCK,closing(nav_catalog._connect()) as db:
                row=db.execute("SELECT payload,collected_at FROM fund_disclosure_snapshot WHERE scheme_code=?",(code,)).fetchone()
                if not row or not disclosures._day(row["collected_at"],self.today,2):return None
                item=json.loads(row["payload"])
                if item.get("scheme_code")!=code or item.get("isin")!=isin:return None
                fund=item["fund_id"]
                found=db.execute("SELECT payload,collected_at FROM fund_portfolio_snapshot WHERE fund_id=?",(fund,)).fetchone()
                if not found or not disclosures._day(found["collected_at"],self.today,2):return None
                report=json.loads(found["payload"]);equities=portfolios._validated_equities(report)
            if equities is None:return None
            c=composition(item,report,equities,category,self.today)
            if c:self.compositions[key]=(c,report["portfolio_date"],equities)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,OSError,sqlite3.Error):pass
        return self.compositions[key]
    def inputs(self,equities):
        from . import automatic_company_evidence as company
        if not company.permitted():return None
        ids=sorted({h["isin"] for h in equities})
        missing=[i for i in ids if i not in self.quarters]
        if missing:
            path=Path(os.getenv("ATLAS_RESEARCH_SNAPSHOT_DB","/app/ingestion-data/research_snapshots.sqlite3"))
            try:
                loaded={}
                with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
                    for start in range(0,len(missing),200):
                        chunk=missing[start:start+200];marks=",".join("?" for _ in chunk)
                        for isin,payload_isin,retrieved,block in db.execute(f"""SELECT isin,
                            json_extract(payload,'$.isin'),json_extract(payload,'$.retrieved_at'),
                            json_extract(payload,'$.sections.quarterly_income')
                            FROM automatic_company_evidence WHERE isin IN ({marks})
                            AND status IN ('AVAILABLE','PARTIAL') AND attempted_at BETWEEN ? AND ?""",
                            (*chunk,(self.instant-timedelta(hours=24)).isoformat(),self.instant.isoformat())):
                            loaded[isin]={"isin":payload_isin,"retrieved_at":retrieved,
                                "sections":{"quarterly_income":json.loads(block) if block else None}}
                for i in missing:self.quarters[i]=loaded.get(i)
            except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):return None
        return company_digest(equities,self.quarters,self.instant)
    def current(self,category,code,isin):
        found=self.lookup(category,code,isin)
        if found is None:return None
        c,day,equities=found
        q=self.inputs(equities)
        if not q:return None
        return {"methodology":VERSION,"isin_growth":isin,"portfolio_date":day,"composition_sha256":c,"quarterly_sha256":q}
    def valid(self,category,row,isin):
        saved=row.get("holdings_binding")
        return bool(valid_pin(saved) and saved["isin_growth"]==isin and saved["portfolio_date"]==row.get("portfolio_date")
                    and saved==self.current(category,row.get("identifier"),isin))

def revalidate(section,result,sources):
    """Remove superseded driver rows but preserve the NAV-only shortlist."""
    review=result.get("growth_driver_review")
    if not isinstance(review,dict):return
    watch=(result.get("historical_research_shortlist") or {}).get("items",[])
    matches={}
    for row in watch:
        if isinstance(row,dict) and isinstance(row.get("identifier"),str):
            matches.setdefault(row["identifier"],[]).append(row)
    kept=[];withdrawn=[]
    for row in review.get("items",[])[:5]:
        if not isinstance(row,dict):continue
        code=row.get("identifier");exact=matches.get(code,[]) if isinstance(code,str) else []
        if len(exact)==1 and row.get("nav_date")==exact[0].get("nav_date") and sources.valid(section,row,exact[0].get("isin_growth")):
            kept.append(row)
        elif isinstance(code,str) and re.fullmatch(r"[1-9][0-9]{5,8}",code):withdrawn.append(code)
    review["items"]=kept
    if withdrawn:
        review["status"]="MATCHED_HISTORICAL_DRIVERS" if kept else "AWAITING_MATCHED_DRIVERS"
        result["holdings_source_revalidation"]={"methodology":VERSION,"status":"RESCAN_REQUIRED","identifiers":sorted(set(withdrawn)),"notice":NOTICE}

def watch_facts(watches,instant,*,include_company=False):
    """Exact bounded watches; no extra publisher calls."""
    source=CurrentHoldings(instant);result={}
    for category,code,isin in watches[:100]:
        found=source.lookup(category,code,isin)
        if found:
            c,_,equities=found
            result[category,code,isin]=(c,source.inputs(equities) if include_company else None)
    return result
