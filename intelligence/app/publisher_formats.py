"""Bounded official publisher format adapters.

Specific published layouts, not general-purpose financial PDF guessing.
All outputs are reported observations. Unknown/missing labels fail closed.
PDF/XLSX extraction runs in a resource-limited, time-bounded subprocess.
"""
from calendar import monthrange
from contextlib import closing
from datetime import date,datetime,timedelta
from decimal import Decimal,InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile,BadZipFile
import csv,io,json,re,sqlite3,subprocess,sys,unicodedata
from . import fund_local_evidence as local

VERSION="PUBLISHER-FORMATS-1"
MONTHS="January|February|March|April|May|June|July|August|September|October|November|December"
FULL_DATE=rf"(?:{MONTHS})\s+[0-9]{{1,2}},\s+20[0-9]{{2}}"
MAX_DOC=32_000_000

def norm(v):
    return " ".join(v.split()).casefold() if isinstance(v,str) else ""

def single(values,code):
    if len(values)!=1:raise ValueError(code)
    return values[0]

def scheme_identity(code,publisher,today):
    """Read the existing exact AMFI NAV registry, not a provider name guess."""
    from . import nav_catalog,trusted_publisher_recovery as p
    if not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{5,8}",code):return None
    try:
        with closing(sqlite3.connect(nav_catalog.DB_PATH.resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            row=db.execute("SELECT scheme_name,isin_growth,nav_date,source FROM nav_schemes WHERE scheme_code=?",(int(code),)).fetchone()
        if not row:return None
        name,isin,day,source=row
        if (not isinstance(source,str) or not source.startswith("AMFI") or not re.fullmatch(r"INF[A-Z0-9]{9}",isin or "")
            or not 0<=(today-local.day(day)).days<=7):return None
        base=re.fullmatch(r"(.+?)\s*[-–:]\s*Direct(?:\s+Plan)?\s*[-–:]\s*Growth(?:\s+Option)?",name,re.I)
        if not base:return None
        if publisher!="AMFI" and not norm(base[1]).startswith(norm(p.AMCS.get(publisher,""))+" "):return None
        return {"scheme_code":code,"isin_growth":isin,"scheme_name":name,"base_name":base[1].strip()}
    except (OSError,ValueError,TypeError,sqlite3.Error):return None

def share_html(raw,isin,today,*,require_capital=True):
    from . import nse_pledge_filings as p
    if not 0<len(raw)<=p.MAX_BYTES:raise ValueError("CAPITAL_SIZE")
    parser=p.Tables();parser.feed(raw.decode("utf-8-sig"));parser.close()
    label="Quarter Ended / Half year ended/Date of Report (For Prelisting / Allotment)"
    value=single([r[1] for t in parser.tables for r in t if len(r)==2 and r[0]==label],"CAPITAL_PERIOD")
    period=p.quarter(value,today)
    result=p.parse(raw,isin,period,today)
    if require_capital and not result.get("share_capital"):raise ValueError("CAPITAL_FULL_CONVERSION_REQUIRED")
    return result

def reliance_aggregate_capital(pages,today):
    """Reported Table I aggregate counts, never a full dilution attestation.

    The issuer's September 2026 format combines potential securities and
    includes depositary receipts. Preserve those distinctions.
    """
    from . import nse_pledge_filings as pledge
    if not isinstance(pages,list) or len(pages)!=3 or any(not isinstance(t,str) or len(t)>200000 for t in pages):raise ValueError("CAPITAL_TEXT")
    cover,identity,table=pages
    cover=" ".join(cover.split());identity=" ".join(identity.split())
    if not all(v in cover for v in ("L17110MH1973PLC019786","500325","RELIANCE","Reliance Industries Limited")):raise ValueError("CAPITAL_ISSUER")
    period_text=single(re.findall(r"Shareholding Pattern as on ("+FULL_DATE+r")",cover,re.I),"CAPITAL_PERIOD")
    period=datetime.strptime(period_text,"%B %d, %Y").date()
    if pledge.quarter(period.strftime("%d-%b-%Y"),today)!=period or period_text not in identity or not re.search(r"Regulation\s*31\s*\(1\)\s*\(b\)",identity,re.I):raise ValueError("CAPITAL_SCOPE")
    flat=" ".join(table.split()).casefold()
    if "table i" not in flat or "summary statement holding of specified securities" not in flat or "reliance industries limited" not in flat:raise ValueError("CAPITAL_TABLE")
    if not all(v in flat for v in ("fully paid up","partly","depository receipts","outstanding convertible","fully diluted")):raise ValueError("CAPITAL_HEADERS")
    # Layout extraction preserves the large column separations, whereas the
    # Indian number groups themselves are separated by single spaces.
    def integer(v):
        # Fixed-length ASCII digit groups, no backtracking on publisher text.
        if not 1<=len(v)<=24:raise ValueError("CAPITAL_NUMBER")
        groups=v.split(" ")
        if any(not g or not g.isascii() or not g.isdecimal() for g in groups):raise ValueError("CAPITAL_NUMBER")
        digits="".join(groups)
        if len(digits)>15 or len(digits)>1 and digits[0]=="0":raise ValueError("CAPITAL_NUMBER")
        if len(groups)>1 and (not 1<=len(groups[0])<=4 or len(groups[-1])!=3 or any(len(g)!=2 for g in groups[1:-1])):raise ValueError("CAPITAL_NUMBER")
        return int(digits)
    def aggregate():
        row=single([line.strip() for line in table.splitlines() if line.strip().casefold().startswith("total ")],"CAPITAL_ROW")
        if len(row)>2048:raise ValueError("CAPITAL_LAYOUT")
        # Linear splitter for two or more spaces; retain Indian digit grouping.
        cells=[];part=[];spaces=0
        for ch in row:
            if ch.isspace():
                spaces+=1
                continue
            if spaces>=2:
                cells.append("".join(part));part=[]
            elif spaces==1:part.append(" ")
            spaces=0;part.append(ch)
        cells.append("".join(part))
        # Total row: label, shareholders, IV, V, VI, VII, VIII, voting
        # X class, Y class, voting total, voting %, X, XI, XII...
        if len(cells)<14 or cells[0].casefold()!="total":raise ValueError("CAPITAL_LAYOUT")
        a,b,c,d,x,y=[integer(cells[i]) for i in (2,3,4,5,11,12)]
        if not 0<a<=d<=y<=10**15 or a+b+c!=d or d+x!=y:raise ValueError("CAPITAL_RECONCILIATION")
        return {"fully_paid_shares":a,"partly_paid_shares":b,"depositary_receipt_shares":c,
                "reported_total_shares":d,"combined_potential_conversion_shares":x,"reported_fully_diluted_shares":y}
    value=aggregate()
    result={"isin":"INE002A01018","period":period.isoformat(),"status":"REPORTED_AGGREGATE_CAPITAL_RESEARCH_ONLY",
            "reported_capital":value,"qualified":False,"methodology":VERSION,
            "missing_reviews":["EXACT_CONVERTIBLE_WARRANT_ESOP_BREAKDOWN_REQUIRED","DEPOSITARY_RECEIPT_TREATMENT_REVIEW_REQUIRED","PRICE_DATE_CAPITAL_MOVEMENT_REVIEW_REQUIRED"]}
    # Table I explicitly separates pledge, NDU, other and total encumbrance.
    # Do not treat the declarations/check marks, locked-in shares, or total
    # shares as encumbrance. Failure to parse leaves capital research intact.
    try:
        if not all(word in flat for word in ("promoter","pledged","non-disposal","other encumbrance","total number of shares encumbered")):return result
        promoter=single([line.strip() for line in table.splitlines() if re.match(r"^\s*\(A\)\s+Promoter & Promoter Group\s",line,re.I)],"PROMOTER_ROW")
        # Category and label can occupy separate fixed layout cells.
        promoter=re.sub(r"^\(A\)\s+Promoter & Promoter Group\s+","",promoter,flags=re.I)
        cells=re.split(r"\s{2,}",promoter)
        # shareholder count, fully/partly paid, DRs, total, %, voting
        # X/Y/total/%, conversion, diluted, %, locked count/%, 4 pairs, demat.
        if len(cells)!=24:return result
        total=integer(cells[4])
        if not 0<total<=value["reported_total_shares"] or sum(integer(cells[j]) for j in (1,2,3))!=total:return result
        fields={"promoter_shares":total}
        for index,key in enumerate(("pledged","non_disposal","other_encumbrance","total_encumbered")):
            n=integer(cells[15+2*index]);pct=float(number(cells[16+2*index]))
            if not 0<=n<=total or not 0<=pct<=100 or abs(pct-100*n/total)>.020001:return result
            fields[key+"_shares"]=n;fields[key+"_percent_of_promoter_shares"]=pct
        if sum(fields[k+"_shares"] for k in ("pledged","non_disposal","other_encumbrance"))!=fields["total_encumbered_shares"]:return result
        result.update(fields)
    except (ValueError,TypeError,IndexError,ArithmeticError):pass
    return result

def number(text):
    if not isinstance(text,str) or not re.fullmatch(r"-?(?:[0-9]{1,15}|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,6})?|\([0-9,]+(?:\.[0-9]{1,6})?\)",text):
        raise ValueError("NUMBER")
    d=Decimal(text.replace(",","").replace("(","-").replace(")",""))
    if not d.is_finite() or abs(d)>Decimal("1e15"):raise ValueError("NUMBER")
    return d

def infosys_quarter(text,today):
    """Infosys audited six-column Sep quarter/half-year results format.

    Reject standalone/IFRS/other layouts. The whole-crore presentation
    supports comparison, not an independently signed full cash-flow basis.
    """
    from . import nse_financial_filings as f
    if not isinstance(text,str) or len(text)>200000:raise ValueError("PDF_TEXT")
    flat=" ".join(text.split())
    heading=re.findall(r"Statement of Consolidated Audited Results of Infosys Limited and its subsidiaries for the quarter and half-year ended ("+FULL_DATE+r")",flat,re.I)
    period=datetime.strptime(single(heading,"INFOSYS_HEADING"),"%B %d, %Y").date()
    if period.month!=9 or not f.fresh_period(period,today) or "L85110KA1981PLC013115" not in flat:raise ValueError("INFOSYS_IDENTITY")
    if not re.search(r"Indian Accounting Standards\s*\(Ind-AS\)",flat,re.I) or not re.search(r"in\s*₹\s*crore,\s*except per equity share data",flat,re.I):raise ValueError("INFOSYS_UNITS")
    # Check the actual column headings in layout extraction. Distinct
    # quarters and fiscal year must appear in the expected order.
    before=flat.split("Revenue from operations",1)[0]
    for token in ("September 30,","June 30,","March 31,"):
        if token.casefold() not in before.casefold():raise ValueError("INFOSYS_COLUMNS")
    years=re.findall(r"\b20[0-9]{2}\b",before)
    wanted=[str(period.year),str(period.year),str(period.year-1),str(period.year),str(period.year-1),str(period.year)]
    if not any(years[i:i+6]==wanted for i in range(len(years)-5)) or not re.search(r"(?:Audited\s+){5}Audited",before,re.I):
        raise ValueError("INFOSYS_COLUMNS")
    approved=re.findall(r"meeting held on\s+("+FULL_DATE+r")",flat,re.I)
    approval=datetime.strptime(single(approved,"INFOSYS_APPROVAL"),"%B %d, %Y").date()
    if not period<=approval<=today:raise ValueError("INFOSYS_APPROVAL")
    labels={"revenue":"Revenue from operations","other_income":"Other income, net","total_income":"Total Income",
        "expenses":"Total expenses","profit_before_tax":"Profit before tax","current_tax":"Current tax",
        "deferred_tax":"Deferred tax","net_profit":"Profit for the period"}
    cols={}
    for key,label in labels.items():
        rows=re.findall(r"(?im)^\s*"+re.escape(label)+r"\s+([^\n]+)$",text)
        parts=single(rows,"INFOSYS_ROW").split()
        if len(parts)!=6:raise ValueError("INFOSYS_WIDTH")
        cols[key]=[number(v) for v in parts]
    owners_block=single(re.findall(r"(?is)Profit attributable to:\s*(.*?)Total comprehensive income attributable to:",text),"INFOSYS_OWNERS")
    for key,label in (("owners_profit","Owners of the company"),("noncontrolling_profit","Non-controlling interests")):
        parts=single(re.findall(r"(?im)^\s*"+label+r"\s+([^\n]+)$",owners_block),"INFOSYS_OWNERS").split()
        if len(parts)!=6:raise ValueError("INFOSYS_WIDTH")
        cols[key]=[number(v) for v in parts]
    def column(i):
        r={k:v[i] for k,v in cols.items()}
        r["total_tax"]=r["current_tax"]+r["deferred_tax"]
        if r["revenue"]<=0 or abs(r["revenue"]+r["other_income"]-r["total_income"])>1 or abs(r["profit_before_tax"]-r["total_tax"]-r["net_profit"])>1 or abs(r["owners_profit"]+r["noncontrolling_profit"]-r["net_profit"])>1:raise ValueError("INFOSYS_RECONCILIATION")
        return {k:float(v) for k,v in r.items()}
    values=[column(i) for i in range(6)]
    for key in ("revenue","total_income","expenses","profit_before_tax","total_tax","net_profit","owners_profit"):
        if abs(values[0][key]+values[1][key]-values[3][key])>1:raise ValueError("INFOSYS_YTD")
    return {"isin":"INE009A01021","period":period.isoformat(),"prior_year_period":period.replace(year=period.year-1).isoformat(),
            "board_approval_date":approval.isoformat(),"scope":"CONSOLIDATED","units":"INR_CRORE",
            "quarter":values[0],"prior_year_quarter":values[2],"year_to_date":values[3],
            "year_to_date_audit_status":"Audited","presentation_precision_cr":1,
            "status":"ISSUER_PDF_QUARTER_RESEARCH_ONLY","qualified":False,"methodology":VERSION}

def latest_pdf_quarter(receipts,identity,today):
    from . import nse_financial_filings as f
    rows=[]
    for r in receipts:
        try:
            v=r["observation"]
            if v["isin"]!=identity or v["methodology"]!=VERSION or v["qualified"] is not False or not f.fresh_period(local.day(v["period"]),today):continue
            rows.append({**v,"source_sha256":r["sha256"],"source_url":r["url"]})
        except (KeyError,TypeError,ValueError):continue
    if not rows:return None,False
    latest=max(r["period"] for r in rows);rows=[r for r in rows if r["period"]==latest]
    return (None,True) if any(r["quarter"]!=rows[0]["quarter"] or r["year_to_date"]!=rows[0]["year_to_date"] for r in rows) else (rows[0],False)

class VisibleText(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.hidden=0;self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.hidden+=1
    def handle_endtag(self,tag):
        if tag in ("script","style"):self.hidden=max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)

def rbi_policy(raw,instant):
    if not 0<len(raw)<=2_000_000:raise ValueError("RBI_SIZE")
    parser=VisibleText();parser.feed(raw.decode("utf-8-sig"));parser.close()
    text=" ".join(" ".join(parser.parts).split())
    if not re.search(r"Monetary Policy Statement,\s*20[0-9]{2}-[0-9]{2}\s+Resolution of the Monetary Policy Committee",text,re.I):raise ValueError("RBI_SCOPE")
    d=single(re.findall(r"\bDate\s*:\s*([A-Za-z]{3}\s+[0-9]{1,2},\s+20[0-9]{2})",text),"RBI_DATE")
    day=datetime.strptime(d,"%b %d, %Y").date()
    from .trusted_publisher_recovery import IST
    if not 0<=(instant.astimezone(IST).date()-day).days<=100:raise ValueError("RBI_DATE")
    decision=single(re.findall(r"the MPC voted(?: unanimously)? to (?:increase|reduce|keep) the policy repo rate under the liquidity adjustment facility \(LAF\) (?:by [0-9]+ bps to|unchanged at) ([0-9]{1,2}(?:\.[0-9]{1,2})?) per cent",text,re.I),"RBI_REPO")
    sdf=single(re.findall(r"standing deposit facility \(SDF\) rate (?:stands adjusted|remains|stands unchanged) at ([0-9]{1,2}(?:\.[0-9]{1,2})?) per cent",text,re.I),"RBI_SDF")
    msf=single(re.findall(r"marginal standing facility \(MSF\) rate and the Bank Rate (?:at|remain at|stands adjusted at) ([0-9]{1,2}(?:\.[0-9]{1,2})?) per cent",text,re.I),"RBI_MSF")
    a,b,c=map(Decimal,(decision,sdf,msf))
    if not Decimal(0)<=b<a<c<=Decimal(25):raise ValueError("RBI_RATE_RANGE")
    return [{"key":k,"value":float(v),"unit":"PERCENT","period":day.isoformat(),"published_on":day.isoformat(),
             "basis":"MPC_REPORTED_POLICY_RATE","revision":"ANNOUNCED","qualified":False}
            for k,v in (("IN_REPO",a),("IN_SDF",b),("IN_MSF",c),("IN_BANK_RATE",c))]

def mospi_cpi(text,today):
    flat=" ".join(unicodedata.normalize("NFKC",text).split())
    if "NATIONAL STATISTICS OFFICE" not in flat.upper() or "MINISTRY OF STATISTICS AND PROGRAMME IMPLEMENTATION" not in flat.upper():raise ValueError("CPI_ISSUER")
    heading=single(re.findall(r"PRESS RELEASE OF CONSUMER PRICE INDEX ON BASE (2012|2024)\s*=\s*100 FOR ("+MONTHS+r"),?\s+(20[0-9]{2})",flat,re.I),"CPI_SCOPE")
    base,month,year=heading;period=datetime.strptime(month+" "+year,"%B %Y").date()
    raw=single(re.findall(r"\bDated\s+([0-9]{1,2})(?:st|nd|rd|th)?\s+("+MONTHS+r"),?\s+(20[0-9]{2})",flat,re.I),"CPI_DATE")
    published=datetime.strptime(" ".join(raw),"%d %B %Y").date()
    end=period.replace(day=monthrange(period.year,period.month)[1])
    if not end<published<=today or (today-published).days>90:raise ValueError("CPI_DATE")
    found=[]
    for key,series in (("IN_CPI_YOY",r"Consumer Price Index \(CPI\)(?: with base year "+base+r")?"),("IN_CFPI_YOY",r"Consumer Food Price Index \(CFPI\)")):
        expr=r"Year-on-year inflation rate based on All India "+series+r" for the month of ("+MONTHS+r"),?\s+(20[0-9]{2}) over ("+MONTHS+r"),?\s+(20[0-9]{2}) is\s+(-?[0-9]{1,2}(?:\.[0-9]{1,2})?)\s*%\s*\((Provisional|Final)\)"
        m=single(re.findall(expr,flat,re.I),"CPI_MEASURE")
        if m[0].casefold()!=month.casefold() or m[1]!=year or m[2].casefold()!=month.casefold() or int(m[3])!=int(year)-1:raise ValueError("CPI_PERIOD")
        value=float(m[4])
        if not -50<=value<=100:raise ValueError("CPI_RANGE")
        found.append({"key":key,"value":value,"unit":"PERCENT_YOY","period":period.strftime("%Y-%m"),"published_on":published.isoformat(),
                      "basis":"ALL_INDIA_COMBINED_BASE_"+base,"revision":m[5].upper(),"qualified":False})
    return found

def mospi_gdp(pages,today):
    """Reported quarterly GDP/GVA levels and growth, with unit and base checks."""
    if not isinstance(pages,list) or not pages or any(not isinstance(v,str) or len(v)>200000 for v in pages):raise ValueError("GDP_TEXT")
    text=" ".join(unicodedata.normalize("NFKC"," ".join(pages)).replace("\x02","-").replace("–","-").replace("−","-").split())
    if not re.search(r"MINISTRY OF STATISTICS (?:AND|&)\s+PROGRAMME IMPLEMENTATION",text,re.I) or "GOVERNMENT OF INDIA" not in text.upper():
        raise ValueError("GDP_ISSUER")
    headers={(q.upper(),y,t) for q,y,t in re.findall(r"QUARTERLY ESTIMATES OF GROSS DOMESTIC PRODUCT FOR THE (FIRST|SECOND|THIRD|FOURTH) QUARTER\s*\([^)]{3,40}\)\s+OF (20[0-9]{2})-([0-9]{2})",text,re.I)}
    quarter,year,tail=single(list(headers),"GDP_HEADING")
    q=("FIRST","SECOND","THIRD","FOURTH").index(quarter.upper())+1
    y=int(year)
    if int(tail)!=(y+1)%100:raise ValueError("GDP_FISCAL_YEAR")
    end=(date(y,6,30),date(y,9,30),date(y,12,31),date(y+1,3,31))[q-1]
    # All repeated official embargo dates must agree. Only published vintages
    # enter this lane, not preview numbers or figures extracted from charts.
    dates={(d,m.title(),y) for d,m,y in re.findall(r"embargoed against publication, telecast or circulation on internet till 4:00 PM of ([0-9]{1,2})\s*(?:st|nd|rd|th)?\s+("+MONTHS+r"),?\s+(20[0-9]{2})",text,re.I)}
    published=datetime.strptime(" ".join(single(list(dates),"GDP_RELEASE_DATE")),"%d %B %Y").date()
    if not end<published<=today or (today-published).days>100:raise ValueError("GDP_RELEASE_DATE")
    bases=set(re.findall(r"Constant\s*\((20[0-9]{2}-[0-9]{2})\)\s+and Current prices",text,re.I))
    base=single(list(bases),"GDP_BASE")
    if int(base[-2:])!=(int(base[:4])+1)%100:raise ValueError("GDP_BASE")
    values=[]
    for key,label,basis in (
        ("IN_REAL_GDP",r"Real GDP or GDP at Constant Prices","CONSTANT_"+base),
        ("IN_NOMINAL_GDP",r"Nominal GDP or GDP at Current Prices","CURRENT_PRICES"),
        ("IN_REAL_GVA",r"Real GVA","CONSTANT_"+base),
        ("IN_NOMINAL_GVA",r"Nominal GVA","CURRENT_PRICES")):
        expr=label+rf" in Q{q} of FY {y}-{tail} is estimated at\s*₹\s*([0-9]+(?:\.[0-9]+)?) lakh crore,\s*against\s*₹\s*([0-9]+(?:\.[0-9]+)?) lakh crore in Q{q} of FY {y-1}-{y%100:02d}, showing a growth rate of\s*(-?[0-9]+(?:\.[0-9]+)?)\s*%"
        current,prior,growth=map(Decimal,single(re.findall(expr,text,re.I),"GDP_MEASURE"))
        if not 0<current<=10000 or not 0<prior<=10000 or not -100<growth<=200 or abs((current/prior-1)*100-growth)>Decimal(".15"):raise ValueError("GDP_RECONCILIATION")
        common={"period":end.isoformat(),"published_on":published.isoformat(),"basis":basis,"revision":"PUBLISHED_ESTIMATE","qualified":False}
        values.extend([{**common,"key":key,"value":float(current),"unit":"INR_LAKH_CRORE"},
                       {**common,"key":key+"_YOY","value":float(growth),"unit":"PERCENT_YOY"}])
    return values

def workbook(raw,objective,target,today):
    """Accept exact row contracts or a dated scheme-level portfolio table.

    Percentage cells use the explicit Excel percentage format; plain numbers
    use the header's percentage points. Never guess from magnitude.
    """
    from openpyxl import load_workbook
    from . import trusted_publisher_recovery as p
    if not 0<len(raw)<=8_000_000:raise ValueError("WORKBOOK_SIZE")
    with ZipFile(io.BytesIO(raw)) as archive:
        entries=archive.infolist()
        if len(entries)>300 or sum(v.file_size for v in entries)>32_000_000 or any(v.file_size>12_000_000 for v in entries):raise ValueError("WORKBOOK_EXPANSION")
        for v in entries:
            name=v.filename.casefold()
            if name.startswith("/") or ".." in name.split("/") or "externallinks/" in name or "vbaproject" in name or v.flag_bits&1:raise ValueError("WORKBOOK_SCOPE")
            if name.endswith((".xml",".rels")):
                payload=archive.read(v)
                if b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper() or b"\x00" in payload:raise ValueError("WORKBOOK_XML")
    wb=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    candidates=[]
    try:
        if not 1<=len(wb.worksheets)<=150:raise ValueError("WORKBOOK_SHEETS")
        for ws in wb.worksheets:
            if ws.sheet_state!="visible":continue
            if ws.max_row is None or ws.max_column is None or ws.max_row>2000 or ws.max_column>40:raise ValueError("WORKBOOK_DIMENSIONS")
            rows=list(ws.iter_rows())
            def cell(c,percent=False):
                v=c.value
                if c.data_type in ("f","e"):raise ValueError("WORKBOOK_FORMULA")
                if isinstance(v,datetime):return v.date().isoformat()
                if isinstance(v,date):return v.isoformat()
                if type(v) in (int,float):
                    d=Decimal(str(v))
                    if not d.is_finite():raise ValueError("WORKBOOK_NUMBER")
                    if percent and "%" in c.number_format:d*=100
                    return format(d.quantize(Decimal(".000001")),"f").rstrip("0").rstrip(".") if d%1 else str(int(d))
                return v.strip() if isinstance(v,str) else "" if v is None else str(v)
            header=list(local.TER_FIELDS) if objective=="SCHEME_TER" else ["scheme_code","isin_growth","portfolio_date","security_isin","weight_percent"]
            for i,row in enumerate(rows[:30]):
                values=[norm(c.value) for c in row]
                if not set(header)<=set(values) or any(values.count(h)!=1 for h in header):continue
                idx=[values.index(h) for h in header]
                out=io.StringIO();w=csv.writer(out);w.writerow(header)
                for line in rows[i+1:]:
                    vals=[cell(line[j],h.endswith("_percent")) for j,h in zip(idx,header)]
                    if any(vals):w.writerow(vals)
                candidates.append(p.fund_csv(out.getvalue().encode(),objective,target["scheme_code"],target["isin_growth"],today))
            if objective!="SCHEME_HOLDINGS":continue
            # Common publisher monthly scheme portfolio: exact scheme name,
            # explicit portfolio date, ISIN and % of NAV columns. Unidentified
            # cash/debt totals are not treated as listed securities.
            titles=[norm(c.value) for row in rows[:20] for c in row if isinstance(c.value,str)]
            if norm(target["base_name"]) not in titles and norm(target["scheme_name"]) not in titles:continue
            dates=[]
            for row in rows[:20]:
                for j,c in enumerate(row):
                    value=cell(c)
                    match=re.fullmatch(r"(?:Portfolio|Portfolio statement)\s+as\s+(?:on|at)\s+(.+)",value,re.I)
                    if match:
                        if match[1].strip() and match[1]!=":":dates.append(match[1].strip(": "))
                    elif norm(value) in ("portfolio as on","portfolio date","as on","as at") and j+1<len(row):dates.append(cell(row[j+1]))
            parsed=set()
            for v in dates:
                for fmt in ("%Y-%m-%d","%d-%b-%Y","%d-%m-%Y","%d %B %Y","%B %d, %Y"):
                    try:parsed.add(datetime.strptime(v,fmt).date());break
                    except ValueError:continue
            if len(parsed)!=1:continue
            day=parsed.pop()
            if not 0<=(today-day).days<=60:continue
            for i,row in enumerate(rows[:40]):
                values=[norm(c.value) for c in row]
                if values.count("isin")!=1:continue
                weights=[j for j,v in enumerate(values) if v in ("% of nav","% to nav","% of net assets","% to net assets")]
                if len(weights)!=1:continue
                a,b=values.index("isin"),weights[0]
                out=io.StringIO();w=csv.writer(out);w.writerow(header)
                for line in rows[i+1:]:
                    sec=cell(line[a])
                    if not sec:continue
                    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",sec):continue
                    value=cell(line[b],True).removesuffix("%").strip()
                    if not value:raise ValueError("PORTFOLIO_MISSING_WEIGHT")
                    w.writerow([target["scheme_code"],target["isin_growth"],day.isoformat(),sec,value])
                candidates.append(p.fund_csv(out.getvalue().encode(),objective,target["scheme_code"],target["isin_growth"],today))
    finally:wb.close()
    if not candidates or any(v!=candidates[0] for v in candidates[1:]):raise ValueError("WORKBOOK_AMBIGUOUS_OR_UNSUPPORTED")
    return candidates[0]

def extract_document(raw,kind,today,**params):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_DOC:raise ValueError("DOCUMENT_SIZE")
    try:
        result=subprocess.run([sys.executable,"-m","app.publisher_formats",kind,today.isoformat(),json.dumps(params,allow_nan=False)],
            input=raw,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=45,check=False)
        if result.returncode or not 0<len(result.stdout)<=500000:raise ValueError("FORMAT_EXTRACTION")
        value=json.loads(result.stdout)
        if not isinstance(value,(dict,list)) or isinstance(value,dict) and "error" in value:raise ValueError("FORMAT_EXTRACTION")
        return value
    except (OSError,subprocess.TimeoutExpired,UnicodeError,ValueError):raise ValueError("FORMAT_EXTRACTION") from None

def _worker(raw,kind,today,params):
    if kind=="FUND_XLSX":return workbook(raw,params["objective"],params["target"],today)
    from pypdf import PdfReader
    if not raw.startswith(b"%PDF-"):raise ValueError("PDF_SIGNATURE")
    pdf=PdfReader(io.BytesIO(raw),strict=True)
    if pdf.is_encrypted or not 1<=len(pdf.pages)<=500:raise ValueError("PDF_PAGES")
    if kind in ("BSE_ANNOUNCEMENT","NSE_ANNOUNCEMENT"):
        from .finsight_disclosures import bse_pdf_text
        return bse_pdf_text(pdf.pages[0].extract_text() or "",params["isin"],today,kind.split("_")[0])
    if kind=="RELIANCE_FISCAL_CASH":
        from .issuer_fiscal_pdf import fiscal_reliance
        if len(pdf.pages)<19:raise ValueError("FISCAL_PAGES")
        return fiscal_reliance(*(pdf.pages[i].extract_text(extraction_mode="layout") or "" for i in (0,14,18)),today)
    if kind=="RELIANCE_SHARE_AGGREGATE":
        if len(pdf.pages)<3:raise ValueError("PDF_PAGES")
        return reliance_aggregate_capital([pdf.pages[0].extract_text() or "",pdf.pages[1].extract_text() or "",pdf.pages[2].extract_text(extraction_mode="layout") or ""],today)
    if kind=="MOSPI_CPI":return mospi_cpi(pdf.pages[0].extract_text() or "",today)
    if kind=="MOSPI_MACRO":
        first=pdf.pages[0].extract_text() or ""
        if "CONSUMER PRICE INDEX" in first.upper():return mospi_cpi(first,today)
        # GDP reports may use a cover before the dated release.
        pages=[pdf.pages[i].extract_text() or "" for i in range(min(5,len(pdf.pages)))]
        if any(len(text)>200000 for text in pages):raise ValueError("PDF_TEXT")
        return mospi_gdp(pages,today)
    if kind=="INFOSYS_QUARTER":
        matches=[]
        for page in pdf.pages:
            text=page.extract_text(extraction_mode="layout") or ""
            if len(text)>200000:raise ValueError("PDF_TEXT")
            if "statement of consolidated audited results of infosys limited" in norm(text) and "revenue from operations" in norm(text):
                try:matches.append(infosys_quarter(text,today))
                except ValueError:continue
        return single(matches,"PDF_QUARTER")
    raise ValueError("FORMAT_KIND")

def macro_context(data,instant):
    from . import publisher_integration as pi
    groups={}
    for publisher in ("RBI","MOSPI"):
        for r in pi.select(data,publisher,"MACRO_NUMERIC",instant):
            if r["status"]!="TYPED_MACRO_OBSERVATIONS":continue
            for v in r["observation"].get("events",[]):
                try:
                    published=local.day(v["published_on"])
                    if v["qualified"] is not False or not 0<=(instant.astimezone(pi.p.IST).date()-published).days<=100 or not pi.number(v["value"]):continue
                    key=(v["key"],v["period"],v["basis"],v["revision"])
                    groups.setdefault(key,[]).append({**v,"publisher":publisher,"source_sha256":r["sha256"],"source_url":r["url"]})
                except (KeyError,ValueError,TypeError):continue
    result=[]
    for key,rows in sorted(groups.items()):
        if len({r["value"] for r in rows})>1:
            result.append({"key":key[0],"period":key[1],"basis":key[2],"revision":key[3],"status":"CONFLICT_REVIEW","qualified":False})
        else:result.append({**max(rows,key=lambda r:r["published_on"]),"status":"REPORTED_OFFICIAL_OBSERVATION"})
    return {"methodology":VERSION,"status":"OBSERVATIONS_AVAILABLE" if result else "AWAITING_EVIDENCE","items":result[-60:],"qualified":False,
            "notice":"Dated reported policy rates, national inflation and GDP/GVA, not forecasts, surprises or inferred equity impact."}

if __name__=="__main__":
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(40,45))
        resource.setrlimit(resource.RLIMIT_AS,(768*1024*1024,768*1024*1024))
        raw=sys.stdin.buffer.read(MAX_DOC+1)
        if not 0<len(raw)<=MAX_DOC:raise ValueError("DOCUMENT_SIZE")
        value=_worker(raw,sys.argv[1],date.fromisoformat(sys.argv[2]),json.loads(sys.argv[3]))
        print(json.dumps(value,allow_nan=False))
    except Exception:
        print('{"error":"FORMAT_REJECTED"}')
