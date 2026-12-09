"""Unsigned public-market review material; never accepted as signed approval."""
import json,re,math
from urllib.parse import urlsplit
from datetime import date
from hashlib import sha256
FIELDS=("reported_share_checkpoints","reported_cash_debt_checkpoints","reported_annual_cash_inputs",
        "annual_fcfe_cash_flow_arithmetic_candidate_cr","reported_annual_income","reported_operating_candidates","raw_close")
def obj(v):return v if isinstance(v,dict) else {}
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def public_url(v):
    if not isinstance(v,str) or len(v)>1000:return False
    u=urlsplit(v)
    return u.scheme=="https" and u.netloc in ("nsearchives.nseindia.com","nsearchives.nseindia.in","archives.nseindia.com",
        "www.nseindia.com","www.nseindia.in","www.bseindia.com","bseindia.com","www.ril.com","ril.com","www.tcs.com","tcs.com","www.infosys.com","infosys.com") and not u.query and not u.fragment
def iso(v):
    try:return isinstance(v,str) and date.fromisoformat(v).isoformat()==v
    except ValueError:return False
def project(v,depth=0):
    # Public packet has nested financial components, statuses and source links.
    # Drop unknown free text, private/account fields and any unapproved URLs.
    if depth>8:return None
    if v is None or type(v) is bool:return v
    if type(v) in (int,float):return v if math.isfinite(v) and abs(v)<=10**16 else None
    if isinstance(v,str):
        return v if digest(v) or iso(v) or re.fullmatch(r"[A-Z][A-Z0-9_:-]{0,100}",v) or public_url(v) else None
    if isinstance(v,list):return [project(x,depth+1) for x in v[:64]]
    if isinstance(v,dict):
        return {k:project(x,depth+1) for k,x in v.items() if isinstance(k,str) and re.fullmatch(r"[a-z][a-z0-9_]{0,100}",k)
                and not any(t in k for t in ("account","token","secret","email","password","owner_id","holding_id","permission_reference","private_key"))}
    return None
def prepare(overview):
    result={"methodology":"UNSIGNED-PUBLIC-REVIEW-PACKET-1","runtime":"BLOCKED","status":"INDEPENDENT_REVIEW_REQUIRED",
            "qualified":False,"signed":False,"issuer_packets":[],"historical_review":{},
            "notice":"Unsigned review material only; not a valuation-basis or historical-review envelope. No independent approval is asserted."}
    if overview.get("scope")!="PUBLIC_MARKET_RESEARCH_ONLY" or overview.get("enabled") is not True:return result
    a=obj(overview.get("investment_analyst"))
    if a.get("methodology")!="INVESTMENT-ANALYST-1":return result
    result["runtime"]="PASS"
    stocks=a.get("stocks",[])
    if not isinstance(stocks,list):return result
    seen=set()
    for row in stocks[:100]:
        if not isinstance(row,dict):continue
        i=row.get("isin");p=obj(obj(row.get("automated_valuation")).get("source_bound_input_packet"))
        if not isinstance(i,str) or not re.fullmatch(r"INE[A-Z0-9]{9}",i) or i in seen or row.get("qualified") is not False:continue
        if p.get("status")!="OFFICIAL_ISSUER_INPUT_PACKET" or p.get("qualified") is not False or p.get("isin")!=i or not iso(p.get("annual_period")):continue
        sources=p.get("sources")
        if not isinstance(sources,list) or not 1<=len(sources)<=5 or any(not isinstance(s,dict) or not digest(s.get("sha256")) or not public_url(s.get("url")) or not iso(s.get("period")) or s.get("role") not in ("AUDITED_ANNUAL","QUARTERLY_CAPITAL","INTERIM_BALANCE") for s in sources):continue
        if sum(s["role"]=="AUDITED_ANNUAL" and s["period"]==p["annual_period"] for s in sources)!=1:continue
        if len({s["role"] for s in sources})!=len(sources):continue
        gaps=p.get("missing_reviews")
        if not isinstance(gaps,list) or not gaps or any(not isinstance(g,str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,120}",g) for g in gaps):continue
        packet={"isin":i,"annual_period":p["annual_period"],"sources":[{k:s[k] for k in ("role","period","sha256","url")} for s in sources],
                "reported_inputs":{k:project(p.get(k)) for k in FIELDS},"missing_reviews":gaps,"qualified":False}
        # A review request cannot silently convert missing numeric evidence into zero.
        packet["packet_sha256"]=sha256(json.dumps(packet,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        result["issuer_packets"].append(packet);seen.add(i)
    history=obj(obj(a.get("multi_strategy")).get("historical_validation"))
    result["historical_review"]={"turtle_channel_experiments":project(history.get("turtle_channel_experiments")),
        "shared_cash_channel_replay":project(obj(history.get("shared_cash_channel_replay")).get("status")),
        "required":["POINT_IN_TIME_UNIVERSE_AND_DELISTING_REVIEW","CORPORATE_ACTION_AND_ADJUSTMENT_REVIEW",
                    "EXECUTION_COST_AND_LIQUIDITY_REVIEW","OUT_OF_SAMPLE_AND_LEAKAGE_REVIEW","INDEPENDENT_SIGNED_REVIEW_REQUIRED"]}
    return result
