"""Authenticated internal recovery: raw source semantics must be independently reviewed."""
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from hashlib import sha256
from base64 import b64decode
import json,os,re
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature
from . import groww_source as g
from .independent_valuation import bounded_read
from .reviewed_market_history import canonical,unique,PIN,KEY
from .provider_router import ProviderFailure

DIRECTORY=Path("/app/filing-reports")
VERSION="ATLAS-GROWW-RAW-BASIS-1"
ROUTE="/v1/historical/candle/range"
def basis(venue,today,directory=DIRECTORY,*,adjusted=False):
    kind="adjusted" if adjusted else "raw"
    schema="ATLAS-GROWW-ADJUSTED-BASIS-1" if adjusted else VERSION
    semantics="PRICE_ADJUSTED_SPLIT_BONUS_DEMERGER_OHLCV_NOT_TOTAL_RETURN" if adjusted else "RAW_UNADJUSTED_OHLCV"
    if venue not in ("NSE","BSE"):return None
    try:
        pin=os.getenv(PIN,"").strip()
        if not re.fullmatch(r"[a-f0-9]{64}",pin) or pin in (os.getenv("ATLAS_VALUATION_REVIEW_TRUST_KEY_SHA256",""),os.getenv("ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256","")):return None
        key=bounded_read(directory/KEY,32)
        if len(key)!=32 or sha256(key).hexdigest()!=pin:return None
        envelope=json.loads(bounded_read(directory/f"groww-{kind}-basis-{venue}.json",32000),object_pairs_hook=unique)
        if set(envelope)!={"payload","signature"}:return None
        body=envelope["payload"]
        Ed25519PublicKey.from_public_bytes(key).verify(b64decode(envelope["signature"],validate=True),canonical(body))
        if set(body)!={"schema","provider","venue","route","basis","reviewed_on","expires_on","receipt_sha256","receipt_file"} or any(body[k]!=v for k,v in {"schema":schema,"provider":"GROWW","venue":venue,"route":ROUTE,"basis":semantics}.items()):return None
        reviewed=date.fromisoformat(body["reviewed_on"]);expires=date.fromisoformat(body["expires_on"])
        if not reviewed<=today<=expires<=reviewed+timedelta(days=90):return None
        name=body["receipt_file"]
        if not re.fullmatch(rf"groww-{kind}-basis-[A-Za-z0-9_-]{{1,60}}\.(?:pdf|json|txt)",name) or name==f"groww-{kind}-basis-{venue}.json":return None
        if not re.fullmatch(r"[a-f0-9]{64}",body["receipt_sha256"]) or sha256(bounded_read(directory/name,8_000_000)).hexdigest()!=body["receipt_sha256"]:return None
        return sha256(canonical(body)).hexdigest()
    except (OSError,ValueError,TypeError,KeyError,AttributeError,InvalidSignature):return None

def fetch(identity,start,end,*,today=None):
    today=today or datetime.now(g.IST).date()
    venue=identity.get("exchange");symbol=identity.get("symbol");isin=identity.get("isin")
    if g._flag("ATLAS_GROWW_ADJUSTED_RECOVERY_ENABLED") or not g._flag("ATLAS_GROWW_RAW_RECOVERY_ENABLED") or identity.get("active") is not True or identity.get("series")!="EQ" or identity.get("listing_status")!="ACTIVE" or identity.get("instrument_type") not in ("EQ","EQUITY","STOCK"):raise ProviderFailure("RAW_RECOVERY_DISABLED_OR_IDENTITY")
    review=basis(venue,today)
    if not review:raise ProviderFailure("GROWW_RAW_BASIS_REVIEW_REQUIRED")
    if not date(2020,1,1)<=start<=end<today or (end-start).days>=180:raise ValueError("INVALID_RECOVERY_RANGE")
    key=venue+"_EQ|"+str(isin)
    if not g.resolve(symbol,key,"EQUITY_DAILY"):raise ProviderFailure("GROWW_IDENTITY_OR_AUTHORIZATION_REQUIRED")
    body=g._request("/historical/candle/range",{"exchange":venue,"segment":"CASH","trading_symbol":symbol,
        "start_time":str(int(datetime.combine(start,datetime.min.time(),g.IST).timestamp())),
        "end_time":str(int(datetime.combine(end,datetime.max.time().replace(microsecond=0),g.IST).timestamp())),
        "interval_in_minutes":"1440"})
    rows=g.parse_daily(body,start,end,epoch=True)
    if basis(venue,today)!=review or not g.resolve(symbol,key,"EQUITY_DAILY"):raise ProviderFailure("GROWW_REVIEW_OR_GRANT_CHANGED")
    return {"status":"REVIEWED_PROVIDER_RAW_CANDIDATES","instrument_id":identity["id"],"symbol":symbol,"isin":isin,"exchange":venue,
        "basis_review_sha256":review,"rows":rows,"qualified":False}
