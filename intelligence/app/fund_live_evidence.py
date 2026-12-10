"""Read-time source binding for cached public fund decisions.

No provider requests. Shared per-read local snapshots, lazy by evidence lane.
A changed or absent source withholds the old comparison; only a new full
category scan may recompute it. Never replace missing sources with proxies.
"""
from datetime import timedelta
from hashlib import sha256
import json,re,sqlite3
from . import fund_local_evidence as local,fund_mandates as mandates,official_amfi_ter as ter,official_tri as tri

VERSION="FUND-CURRENT-SOURCE-BINDING-1"
NOTICE="Cached fund evidence must still agree with the current authorized source; missing or revised evidence requires a category rescan."

def marks_digest(segments,loaded):
    """Hash exact effective date ranges, source transports and stored gross marks.

    Extra observations outside the compared ranges do not invalidate a result.
    Changed observations inside a range conservatively require recomputation.
    """
    try:
        rows=[]
        for segment in segments:
            name=segment["benchmark"];a=local.day(segment["from_close"]);b=local.day(segment["through_close"])
            values=loaded["indices"][name]
            if a>=b or a not in values or b not in values:return None
            provenance=loaded.get("downloaded_tri_provenance",{}).get(name)
            transport=("TRUSTED_PUBLISHER_CSV" if provenance.get("status")=="AUTHORIZED_TRUSTED_PUBLISHER_CSV" else "WEBSITE_JSON" if provenance.get("status")=="AUTHORIZED_WEBSITE_JSON" else "DIRECT_CSV") if provenance else "LOCAL_EXPORT"
            if segment["transport"]!=transport:return None
            points=[(d.isoformat(),float(v)) for d,v in sorted(values.items()) if a<=d<=b]
            if len(points)<2 or len(points)>2000 or not all(local.num(v,.000001,1e12) for _,v in points):return None
            rows.append((name,a.isoformat(),b.isoformat(),transport,points))
        if not rows:return None
        return sha256(json.dumps(rows,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None

SINGLE_TRI_BASES={"MATCHED_LOCAL_TRI_EXPORT":"LOCAL_EXPORT",
    "MATCHED_AUTHORIZED_DIRECT_TRI_CSV":"DIRECT_CSV",
    "MATCHED_AUTHORIZED_WEBSITE_TRI":"WEBSITE_JSON",
    "MATCHED_AUTHORIZED_TRUSTED_PUBLISHER_TRI":"TRUSTED_PUBLISHER_CSV"}

def single_tri_digest(benchmark,first,last,basis,loaded):
    """Bind a non-mandate comparison to its full compared gross-return range."""
    transport=SINGLE_TRI_BASES.get(basis)
    if not transport or benchmark not in local.INDEXES:return None
    return marks_digest([{"benchmark":benchmark,"from_close":first,
                          "through_close":last,"transport":transport}],loaded)

class CurrentSources:
    def __init__(self,instant):
        self.instant=instant;self.today=instant.astimezone(mandates.IST).date()
        self._local=None;self._components=None;self._website=None;self._tri=None
        self._documents={}
    def local(self):
        if self._local is None:self._local=local.load(self.today)
        return self._local
    def components(self):
        if self._components is None:self._components=local.load_ter(self.today)
        return self._components
    def website(self):
        if self._website is None:self._website=ter.read(self.today)
        return self._website
    def indices(self):
        if self._tri is None:
            from . import publisher_integration
            self._tri=publisher_integration.combine_tri(self.local(),tri.read(self.instant),tri.local_csv_exports(self.today),self.instant)
        return self._tri
    def scheme(self,code,isin):
        s=self.local().get("schemes",{}).get(int(code))
        if (not isinstance(s,dict) or s.get("isin_growth")!=isin
            or s.get("plan")!="DIRECT" or s.get("option")!="GROWTH"):return None
        try:
            if not 0<=(self.today-local.day(s["disclosure_date"])).days<=60:return None
        except (KeyError,ValueError,TypeError):return None
        return s
    def fee_candidates(self,code,isin):
        candidates=[]
        for row,basis,age in ((self.scheme(code,isin),"OPERATOR_OFFICIAL_EXPORT",90),
                              (self.components().get("items",{}).get(code),"OPERATOR_OFFICIAL_EXPORT",7),
                              (self.website().get("items",{}).get(code),"AMFI_WEBSITE_OPERATOR_CROSSWALK",7)):
            if not isinstance(row,dict) or row.get("isin_growth")!=isin:continue
            try:
                if not local.num(row.get("ter_percent"),0,100) or not 0<=(self.today-local.day(row["ter_date"])).days<=age:continue
                candidates.append((row["ter_date"],basis,row["ter_percent"]))
            except (ValueError,TypeError,KeyError):continue
        return candidates
    def single_tri_current(self,code,isin,nav_date,b):
        if b.get("basis") not in SINGLE_TRI_BASES:return False
        if b.get("tri_through_close")!=nav_date:return False
        if b.get("benchmark_scope") not in ("DISCLOSED_BENCHMARK","CATEGORY_PROXY_NOT_FUND_MANDATE"):return False
        if b["benchmark_scope"]=="DISCLOSED_BENCHMARK":
            s=self.scheme(code,isin)
            if not s or s.get("benchmark")!=b.get("benchmark"):return False
        digest=b.get("tri_marks_sha256")
        if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):return False
        return single_tri_digest(b.get("benchmark"),b.get("tri_from_close"),nav_date,
                                 b["basis"],self.indices())==digest
    def mandate_current(self,code,isin,nav_date,b):
        if not mandates.valid_context(b,code,nav_date,isin):return False
        digest=b.get("mandate_marks_sha256")
        if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):return False
        s=self.scheme(code,isin)
        if not s or s.get("benchmark")!=b.get("benchmark"):return False
        directory=self.local().get("mandate_directory")
        if not directory:return False
        start=local.day(b["mandate_segments"][0]["from_close"]);end=local.day(nav_date)
        expected=[]
        for row in s.get("mandate_history",[]):
            a=max(start,local.day(row["from_close"]));z=min(end,local.day(row["through_close"]))
            if a>=z:continue
            h=row["source_sha256"]
            if h not in self._documents:self._documents[h]=mandates.verify_document(directory,h)
            if not self._documents[h]:return False
            expected.append((a.isoformat(),z.isoformat(),row["benchmark"],row["published_on"],h))
        saved=[tuple(row[k] for k in ("from_close","through_close","benchmark","published_on","source_sha256")) for row in b["mandate_segments"]]
        return expected==saved and marks_digest(b["mandate_segments"],self.indices())==digest

def project_current_fee(context,item,sources):
    """Attach a current exact fee observation to an existing research watch.

    This changes neither historical ranking nor fund qualification. It uses
    the same authorized local source reader as cached-evidence revalidation,
    and deliberately leaves an existing dated conflict unresolved.
    """
    c=dict(context)
    code=item.get("identifier");isin=item.get("isin_growth")
    if (not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{5,8}",code)
            or not isinstance(isin,str) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin)):
        return c
    if c.get("ter_status")=="CONFLICTING_SAME_DATE_TER":return c
    def withhold():
        if c.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED":
            for k in ("ter_percent","ter_date","ter_basis","ter_source_sha256","ter_status"):c.pop(k,None)
            c["ter_status"]="CURRENT_TER_COMPARISON_UNAVAILABLE"
        return c
    try:
        if not 0<=(sources.today-local.day(item["nav_date"])).days<=7:return withhold()
        candidates=sources.fee_candidates(code,isin)
        if not candidates:return withhold()
        latest=max(v[0] for v in candidates)
        same=[v for v in candidates if v[0]==latest]
        if max(v[2] for v in same)-min(v[2] for v in same)>.0002:
            for k in ("ter_percent","ter_date","ter_basis","ter_source_sha256"):c.pop(k,None)
            c.update(ter_status="CONFLICTING_SAME_DATE_TER",ter_conflict_date=latest)
        else:
            day,basis,fee=same[0]
            # Do not mix this directly observed research value with a
            # different stored source digest or an older conflict date.
            for k in ("ter_conflict_date","ter_source_sha256"):c.pop(k,None)
            c.update(ter_status="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED",
                     ter_date=day,ter_basis=basis,ter_percent=fee)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
        # Do not manufacture a positive result on a failed source read.
        return withhold()
    return c


def revalidate(context,item,sources):
    """Remove superseded positive evidence; do not automatically upgrade a row."""
    c=dict(context)
    code=item.get("identifier");isin=item.get("isin_growth")
    if not isinstance(code,str) or not re.fullmatch(r"[1-9][0-9]{5,8}",code) or not isinstance(isin,str) or not re.fullmatch(r"INF[A-Z0-9]{9}",isin):
        return c
    findings=[]
    if c.get("ter_status")=="REPORTED_NOT_INDEPENDENTLY_AUTHENTICATED":
        try:
            candidates=sources.fee_candidates(code,isin)
            latest=max((v[0] for v in candidates),default=None)
            current=[v for v in candidates if v[0]==latest]
            conflict=bool(current) and max(v[2] for v in current)-min(v[2] for v in current)>.0002
            matches=any(v[0]==c.get("ter_date") and v[1]==c.get("ter_basis")
                        and abs(v[2]-c["ter_percent"])<=.0002 for v in current)
            if not matches or conflict:
                for k in ("ter_percent","ter_date","ter_basis","ter_status"):c.pop(k,None)
                if conflict:c.update(ter_status="CONFLICTING_SAME_DATE_TER",ter_conflict_date=latest)
                findings.append("FUND_TER_SOURCE_CONFLICT" if conflict else "FUND_TER_SOURCE_CHANGED_OR_UNAVAILABLE")
        except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):
            for k in ("ter_percent","ter_date","ter_basis","ter_status"):c.pop(k,None)
            findings.append("FUND_TER_SOURCE_UNAVAILABLE")
    b=c.get("benchmark_context")
    if isinstance(b,dict) and b.get("basis")==mandates.BASIS:
        try:valid=sources.mandate_current(code,isin,item.get("nav_date"),b)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):valid=False
        if not valid:
            c.pop("benchmark_context",None)
            findings.append("FUND_MANDATE_OR_TRI_SOURCE_CHANGED_OR_UNAVAILABLE")
    elif isinstance(b,dict) and b.get("basis") in SINGLE_TRI_BASES:
        try:valid=sources.single_tri_current(code,isin,item.get("nav_date"),b)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error):valid=False
        if not valid:
            c.pop("benchmark_context",None)
            findings.append("FUND_TRI_SOURCE_CHANGED_OR_UNAVAILABLE")
    if findings:c["source_revalidation"]={"methodology":VERSION,"status":"RESCAN_REQUIRED","findings":findings,"notice":NOTICE}
    return c
