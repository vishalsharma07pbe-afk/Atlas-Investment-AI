"""Exact same-venue raw/adjusted overlap diagnostics; never certify total return."""
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from hashlib import sha256
import json,re

VERSION="RAW-ADJUSTED-OVERLAP-1"
NOTICE="Same-listing price-factor arithmetic only. Neither corporate-action completeness, dividend reinvestment, point-in-time history nor qualification is established."
FIELDS=("open","high","low","close")


def audit(raw,adjusted,identity,expected,events=()):
    """Use exact calendar overlap and provider provenance; do not splice histories.

    Only venue-specific explicit split/bonus ratios can corroborate a factor
    change. Unknown, concurrent or absent events cannot establish clearance.
    """
    if not isinstance(raw,list) or not isinstance(adjusted,list) or min(len(raw),len(adjusted))<21:return None
    try:
        venue=identity["exchange"];isin=identity["isin"];identifier=identity["id"]
        if venue not in ("NSE","BSE") or type(identifier) is not int or identifier<=0 or not re.fullmatch(r"INE[A-Z0-9]{9}",isin):return None
        if len(raw)>253 or len(adjusted)>253:return None
        n=min(len(raw),len(adjusted));raw=raw[-n:];adjusted=adjusted[-n:]
        if raw[-1]["trade_date"]!=expected or adjusted[-1]["trade_date"]!=expected:return None
        days=[];factors=[];receipts={};issues=set();provenance=[]
        with localcontext() as context:
            context.prec=40
            for a,b in zip(raw,adjusted):
                day=a["trade_date"];d=date.fromisoformat(day)
                if (b["trade_date"]!=day or days and not 0<(d-date.fromisoformat(days[-1])).days<=7
                    or any(x.get("instrument_id")!=identifier or x.get("quality_status")!="PROVIDER_VALIDATED" or type(x.get("revision")) is not int or x["revision"]<1 for x in (a,b))
                    or a.get("source_code")!=venue+"_UDIFF_FINAL" or b.get("source_code")!="UPSTOX"
                    or a.get("adjustment_status")!="RAW_UNADJUSTED" or b.get("adjustment_status")!="ADJUSTED"
                    or not isinstance(a.get("source_sha256"),str) or not re.fullmatch(r"[a-f0-9]{64}",a["source_sha256"])):return None
                def values(row):
                    if any(isinstance(row[k],bool) for k in FIELDS):raise ValueError("PRICE")
                    vals=[Decimal(str(row[k])) for k in FIELDS]
                    if any(not x.is_finite() or not Decimal(".000001")<=x<=Decimal("100000000") for x in vals):raise ValueError("PRICE")
                    o,h,l,c=vals
                    if h<max(o,l,c) or l>min(o,h,c):raise ValueError("OHLC")
                    return vals
                x,y=values(a),values(b);factor=y[-1]/x[-1]
                if any(abs(q-p*factor)>Decimal(".01")+abs(q)*Decimal(".00005") for p,q in zip(x,y)):
                    issues.add("NONPROPORTIONAL_ADJUSTED_OHLC")
                days.append(day);factors.append(factor);receipts[day]=a["source_sha256"]
                provenance.append([day,a["source_sha256"],a["revision"],b["revision"],*[str(v) for v in x+y]])
            # A factor on the last completed session can reflect a later
            # corporate action. Flag review, not an assumed provider defect.
            if abs(Decimal(str(raw[-1]["close"]))-Decimal(str(adjusted[-1]["close"])))>Decimal(".0051"):
                issues.add("LATEST_ADJUSTED_CLOSE_DIFFERS_FROM_RAW")
            indexed={}
            for e in events:
                day=e.get("date")
                if isinstance(day,str) and days[0]<day<=days[-1]:indexed.setdefault(day,[]).append(e)
            changes=matches=0
            for i in range(1,n):
                actual=factors[i]/factors[i-1];day=days[i]
                changed=abs(actual-1)>Decimal(".002")
                if changed:changes+=1
                candidates=indexed.get(day,[])
                if len(candidates)==1 and candidates[0].get("action_type") in ("SPLIT","BONUS") and candidates[0].get("multiplier_conflict") is not True:
                    try:
                        value=Fraction(str(candidates[0]["multiplier_exact"]))
                        if not Fraction(1,1000)<=value<=1000 or value==1:raise ValueError("RATIO")
                        expected_factor=Decimal(value.numerator)/Decimal(value.denominator)
                        if abs(actual/expected_factor-1)<=Decimal(".002"):matches+=1
                        else:issues.add("KNOWN_SPLIT_OR_BONUS_FACTOR_CONFLICT")
                    except (ValueError,KeyError,ZeroDivisionError,TypeError):issues.add("ACTION_RATIO_UNVERIFIED")
                elif changed:issues.add("FACTOR_CHANGE_REQUIRES_ACTION_REVIEW")
                elif candidates:issues.add("ACTION_TREATMENT_NOT_VERIFIED")
            if any(d not in days for d in indexed):issues.add("ACTION_SESSION_NOT_IN_OVERLAP")
        digest=sha256(json.dumps([VERSION,venue,isin,identifier,provenance],separators=(",",":"),allow_nan=False).encode()).hexdigest()
        return {"methodology":VERSION,"status":"REVIEW_REQUIRED" if issues else "PRICE_FACTOR_ARITHMETIC_MATCHED",
                "exchange":venue,"isin":isin,"id":identifier,"first_date":days[0],"last_date":days[-1],
                "observations":n,"factor_changes":changes,"known_action_matches":matches,"findings":sorted(issues),
                "source_fingerprint":digest,"total_return_status":"DIVIDEND_REINVESTMENT_NOT_VERIFIED",
                "qualification_eligible":False,"qualified":False,"notice":NOTICE}
    except (ValueError,TypeError,KeyError,AttributeError,ArithmeticError,InvalidOperation,OverflowError):return None
