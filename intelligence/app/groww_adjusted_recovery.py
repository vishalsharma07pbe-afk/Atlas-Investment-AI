"""Separate opt-in whole-window adjusted source acquisition; never infer basis."""
from datetime import date,datetime,timedelta
import time
from . import groww_source as g, groww_raw_recovery as review
from .provider_router import ProviderFailure
from .replay_evidence import session_audit, DAILY_SPECIAL_MATCH

def fetch(identity,start,end,calendar,*,today=None,sleep=time.sleep):
    today=today or datetime.now(g.IST).date()
    venue=identity.get("exchange");symbol=identity.get("symbol");isin=identity.get("isin")
    if (not g._flag("ATLAS_GROWW_ADJUSTED_RECOVERY_ENABLED") or g._flag("ATLAS_GROWW_RAW_RECOVERY_ENABLED")
            or identity.get("active") is not True or identity.get("series")!="EQ" or identity.get("listing_status")!="ACTIVE"
            or identity.get("instrument_type") not in ("EQ","EQUITY","STOCK")):
        raise ProviderFailure("ADJUSTED_RECOVERY_DISABLED_OR_IDENTITY")
    if not date(2020,1,1)<=start<=end<today or not 250<=(end-start).days<=930 or (today-end).days>7:raise ValueError("INVALID_ADJUSTED_WINDOW")
    pin=review.basis(venue,today,adjusted=True)
    if not pin or review.basis(venue,today):raise ProviderFailure("EXCLUSIVE_ADJUSTED_BASIS_REVIEW_REQUIRED")
    key=venue+"_EQ|"+str(isin)
    def authorized():
        return review.basis(venue,today,adjusted=True)==pin and not review.basis(venue,today) and bool(g.resolve(symbol,key,"EQUITY_DAILY"))
    rows=[];cursor=start
    while cursor<=end:
        if not authorized():raise ProviderFailure("GROWW_REVIEW_OR_GRANT_CHANGED")
        stop=min(end,cursor+timedelta(days=179))
        body=g._request(review.ROUTE,{"exchange":venue,"segment":"CASH","trading_symbol":symbol,
            "start_time":str(int(datetime.combine(cursor,datetime.min.time(),g.IST).timestamp())),
            "end_time":str(int(datetime.combine(stop,datetime.max.time().replace(microsecond=0),g.IST).timestamp())),
            "interval_in_minutes":"1440"})
        rows.extend(g.parse_daily(body,cursor,stop,epoch=True))
        cursor=stop+timedelta(days=1)
        if cursor<=end:sleep(1.05) # shared provider cooldown; no retries around rejection
    if not authorized():raise ProviderFailure("GROWW_REVIEW_OR_GRANT_CHANGED")
    dates=[x["date"] for x in rows]
    if not 253<=len(rows)<=800 or len(set(dates))!=len(dates) or dates[-1]!=end.isoformat():raise ProviderFailure("ADJUSTED_WINDOW_INCOMPLETE")
    # Start at requested date, not first returned candle: missing early sessions
    # cannot be hidden by shortening the observed series.
    manifest={"first_date":start.isoformat(),"last_date":dates[-1],"observations":dict.fromkeys(dates,"observed")}
    audit=session_audit(manifest,calendar,venue,today,official_special=True)
    if audit["status"] not in ("STORED_SESSIONS_MATCHED",DAILY_SPECIAL_MATCH):raise ProviderFailure("ADJUSTED_WINDOW_CALENDAR_CONFLICT")
    return {"status":"REVIEWED_PROVIDER_ADJUSTED_CANDIDATES","instrument_id":identity["id"],"symbol":symbol,"isin":isin,"exchange":venue,
        "basis_review_sha256":pin,"rows":rows,"qualified":False}
