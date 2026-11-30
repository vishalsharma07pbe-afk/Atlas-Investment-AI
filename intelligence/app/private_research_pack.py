"""Export bounded public qualified research only. No private inputs or endpoints."""
import argparse
import base64
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
from .mutual_fund_recommendations import FundEvidence, rank_candidates, METHODOLOGY_VERSION

CATEGORIES=("LARGE_CAP","MID_CAP","FLEXI_CAP","LARGE_MID_CAP","MULTI_CAP","INDEX")
RISKS=("LOW","LOW_TO_MODERATE","MODERATE","MODERATELY_HIGH","HIGH","VERY_HIGH")

def project(snapshot, today:date):
    candidates=[]
    if snapshot.get("enabled") is True and snapshot.get("scope")=="PUBLIC_MARKET_RESEARCH_ONLY" and snapshot.get("research_date")==today.isoformat():
        for section in snapshot.get("sections",[]):
            category=section.get("section")
            result=section.get("result") or {}
            if category not in CATEGORIES or section.get("status")!="READY" or result.get("category")!=category or result.get("recommendation_status")!="QUALIFIED_RESEARCH_AVAILABLE":continue
            if result.get("filters")!={"horizon_months":60,"risk_tolerance":"MODERATE"}:continue
            for list_name in ("top_performers","growth_outlook"):
                rows=result.get(list_name,[])
                if not isinstance(rows,list) or len(rows)>5:continue
                for row in rows:
                    try:
                        data=dict(row["fund"])
                        data["nav"]=Decimal(str(data["nav"]))
                        data["nav_age_days"]=(today-date.fromisoformat(data["nav_date"])).days
                        fund=FundEvidence(**data)
                        rank=row["rank"]
                        if fund.category!=category or not re.fullmatch(r"[1-9][0-9]{0,8}",fund.identifier) or not isinstance(fund.name,str) or not 1<=len(fund.name)<=180 or any(ord(c)<32 for c in fund.name):continue
                        if type(rank) is not int or not 1<=rank<=5 or not 0<=fund.nav_age_days<=7 or fund.riskometer not in RISKS or not 0<=(today-date.fromisoformat(fund.riskometer_date)).days<=60:continue
                        # Re-run authoritative gates; never treat an archived rank as qualification.
                        checked=rank_candidates([fund],category,60,"MODERATE")[list_name]
                        if len(checked)!=1:continue
                        score=checked[0]["score"]
                        if abs(score-float(row["score"]))>.0001:continue
                        candidates.append({"code":fund.identifier,"name":fund.name,"category":category,"list":list_name,"rank":rank,"score":score,"risk":fund.riskometer,"navOn":fund.nav_date})
                    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError):continue
    counts={}
    for row in candidates:
        k=(row["code"],row["list"])
        counts[k]=counts.get(k,0)+1
    rows=[r for r in candidates if counts[(r["code"],r["list"])]==1]
    rows.sort(key=lambda r:(r["category"],r["list"],r["rank"],r["code"]))
    return {"version":1,"kind":"QUALIFIED_PUBLIC_RESEARCH","methodology":METHODOLOGY_VERSION,
            "issuedOn":today.isoformat(),"expiresOn":today.isoformat(),"horizonMonths":60,
            "riskTolerance":"MODERATE","stockStatus":"WITHHELD_FINAL_VALIDATION","funds":rows[:30]}

def main():
    from .autonomous_research import read_snapshot
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    import os
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--confirm-public-distribution",action="store_true")
    args=parser.parse_args()
    if not args.confirm_public_distribution:parser.error("Confirm authorization to distribute this public research")
    key=serialization.load_pem_private_key(args.key.read_bytes(),password=None)
    if not isinstance(key,ec.EllipticCurvePrivateKey) or not isinstance(key.curve,ec.SECP256R1):raise ValueError("P-256 publisher key required")
    payload=json.dumps(project(read_snapshot(include_ai=False),datetime.now(ZoneInfo("Asia/Kolkata")).date()),separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()
    if len(payload)>12000:raise ValueError("Public payload too large")
    r,s=utils.decode_dss_signature(key.sign(payload,ec.ECDSA(hashes.SHA256())))
    envelope={"payload":base64.b64encode(payload).decode(),"signature":base64.b64encode(r.to_bytes(32,"big")+s.to_bytes(32,"big")).decode()}
    fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as out:json.dump(envelope,out,separators=(",",":"))

if __name__=="__main__":main()
