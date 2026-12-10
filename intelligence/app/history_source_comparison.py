"""Review-only source comparisons: never merge unknown adjustment bases."""
from datetime import date,timedelta
from decimal import Decimal,InvalidOperation
from .replay_evidence import exact_isin,NSE_LIVE_SPECIAL_DATES,BSE_LIVE_SPECIAL_DATES,NSE_MOCK_REVIEW_DATES

def compare(raw,preview,calendar,start,end):
    identity=raw.get("instrument",{})
    result={"status":"RECONCILIATION_UNAVAILABLE","qualified":False,"canonical_write":False,"adjustment_basis_verified":False,
        "notice":"Local and alternative completed-date observations remain separate. An overlap or matching price does not certify corporate-action adjustment, total return, source rights or import eligibility."}
    try:
        if not exact_isin(identity.get("isin")) or identity.get("exchange") not in ("NSE","BSE") or any(identity.get(k)!=preview.get(k) for k in ("isin","exchange","symbol")):return result
        if not start<=end or (end-start).days>=180 or calendar.get("exchange")!=identity["exchange"]:return result
        states={}
        for row in calendar["days"]:
            day=date.fromisoformat(row["trade_date"])
            if day in states:return result
            states[day]=row["state"]
        expected=set();unknown=set();closed=set()
        for i in range((end-start).days+1):
            day=start+timedelta(days=i);s=day.isoformat();state=states.get(day)
            if s in (NSE_LIVE_SPECIAL_DATES if identity["exchange"]=="NSE" else BSE_LIVE_SPECIAL_DATES):expected.add(s)
            elif identity["exchange"]=="NSE" and s in NSE_MOCK_REVIEW_DATES:unknown.add(s)
            elif state=="REGULAR":expected.add(s)
            elif state=="CLOSED":closed.add(s)
            else:unknown.add(s)
        local={};alternate={}
        for row in raw["candles"]:
            day=date.fromisoformat(row["trade_date"])
            if not start<=day<=end:continue
            if row["trade_date"] in local:return result
            value=Decimal(str(row["close"]))
            if not value.is_finite() or not 0<value<=Decimal("1e12"):return result
            local[row["trade_date"]]=(value,row.get("adjustment_status"),row.get("source_code"))
        for row in preview["rows"]:
            day=date.fromisoformat(row["date"]);value=Decimal(str(row["close"]))
            if not start<=day<=end or row["date"] in alternate or not value.is_finite() or not 0<value<=Decimal("1e12"):return result
            alternate[row["date"]]=value
        overlap=sorted(set(local)&set(alternate))
        comparisons=[]
        for day in overlap:
            price,basis,source=local[day]
            comparisons.append({"date":day,"local_close":str(price),"local_adjustment_status":basis,"local_source":source,"alternate_close":str(alternate[day]),"numeric_difference_percent":round(float(100*(alternate[day]-price)/price),6)})
        return {**result,"status":"REVIEW_ONLY_SOURCE_COMPARISON","expected_sessions":len(expected),"unknown_or_special_dates":sorted(unknown),"local_missing_sessions":sorted(expected-set(local)),"alternative_missing_sessions":sorted(expected-set(alternate)),"alternative_unexpected_closed_dates":sorted(set(alternate)&closed),"alternative_gap_candidates":sorted((expected-set(local))&set(alternate)),"overlap_count":len(overlap),"comparisons":comparisons}
    except (KeyError,ValueError,TypeError,AttributeError,ArithmeticError,InvalidOperation):return result
