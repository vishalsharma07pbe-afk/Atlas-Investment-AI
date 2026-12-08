"""Independently signed, reusable public valuation assumptions.

A sector policy never attests an issuer's filings, share basis or balance bridge.
"""
from base64 import b64decode
from binascii import Error as Base64Error
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import json
import os
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .independent_valuation import bounded_read, num

VERSION="REVIEWED-VALUATION-ASSUMPTIONS-1"
PATH=Path("/app/filing-reports/valuation-assumptions.json")
KEY=PATH.with_name("valuation-review-public-key.bin")
FINANCIAL_PATH=PATH.with_name("financial-valuation-assumptions.json")
PIN_ENV="ATLAS_VALUATION_REVIEW_TRUST_KEY_SHA256"


def _unique(pairs):
    value=dict(pairs)
    if len(value)!=len(pairs):raise ValueError("DUPLICATE_FIELD")
    return value


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def verify_envelope(envelope, key_path=KEY):
    """Authenticate a valuation review without exposing or generating keys."""
    try:
        pin=os.getenv(PIN_ENV,"").strip()
        if (not re.fullmatch(r"[a-f0-9]{64}",pin)
                or pin==os.getenv("ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256","").strip()):return None
        key=bounded_read(key_path,32)
        if len(key)!=32 or sha256(key).hexdigest()!=pin:return None
        if not isinstance(envelope,dict) or set(envelope)!={"payload","signature"}:return None
        body=envelope["payload"]
        if not isinstance(body,dict):return None
        signature=b64decode(envelope["signature"],validate=True)
        if len(signature)!=64:return None
        Ed25519PublicKey.from_public_bytes(key).verify(signature,canonical(body))
        return body
    except (OSError,ValueError,TypeError,KeyError,AttributeError,InvalidSignature,OverflowError,Base64Error):return None


def read(today,path=PATH,key_path=KEY,*,sector_type="NON_FINANCIAL"):
    """Return only a current, pinned and independently signed sector policy."""
    try:
        envelope=json.loads(bounded_read(path,48_000),object_pairs_hook=_unique)
        body=verify_envelope(envelope,key_path)
        if body is None or set(body)!={"schema","policy_id","sector_type","reviewed_on","expires_on","scenarios"}:return None
        if (body["schema"]!=VERSION or sector_type not in ("NON_FINANCIAL","FINANCIAL")
                or body["sector_type"]!=sector_type
                or not isinstance(body["policy_id"],str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{2,79}",body["policy_id"])):return None
        reviewed=date.fromisoformat(body["reviewed_on"]);expires=date.fromisoformat(body["expires_on"])
        if not reviewed<=today<=expires<=reviewed+timedelta(days=90):return None
        scenarios=body["scenarios"]
        if not isinstance(scenarios,dict):return None
        if sector_type=="FINANCIAL":
            if set(scenarios) not in ({"RESIDUAL_INCOME"},{"RESIDUAL_INCOME","DIVIDEND_DISCOUNT"}):return None
            if "DIVIDEND_DISCOUNT" in scenarios:
                dividends=scenarios["DIVIDEND_DISCOUNT"]
                if not isinstance(dividends,list) or len(dividends)!=3 or [r.get("case") for r in dividends if isinstance(r,dict)]!=["BEAR","BASE","BULL"]:return None
                for case in dividends:
                    if set(case)!={"case","growth_percent","discount_percent","terminal_growth_percent"}:return None
                    g,d,t=(case[k] for k in ("growth_percent","discount_percent","terminal_growth_percent"))
                    if not (num(g,-40,40) and num(d,5,40) and num(t,0,8) and d-t>=2):return None
                if not dividends[0]["growth_percent"]<=dividends[1]["growth_percent"]<=dividends[2]["growth_percent"]:return None
                if not dividends[0]["discount_percent"]>=dividends[1]["discount_percent"]>=dividends[2]["discount_percent"]:return None
                if not dividends[0]["terminal_growth_percent"]<=dividends[1]["terminal_growth_percent"]<=dividends[2]["terminal_growth_percent"]:return None
            cases=scenarios["RESIDUAL_INCOME"]
            if not isinstance(cases,list) or len(cases)!=3 or [r.get("case") for r in cases if isinstance(r,dict)]!=["BEAR","BASE","BULL"]:return None
            for case in cases:
                if set(case)!={"case","roe_percent","retention_percent","terminal_roe_percent",
                              "discount_percent","terminal_growth_percent"}:return None
                roe,retention,terminal_roe,d,g=(case[k] for k in ("roe_percent","retention_percent",
                        "terminal_roe_percent","discount_percent","terminal_growth_percent"))
                if not (num(roe,0,40) and num(retention,0,100) and num(terminal_roe,.01,40)
                        and num(d,5,40) and num(g,0,8) and g<=terminal_roe and d-g>=2):return None
            for field in ("roe_percent","terminal_roe_percent","terminal_growth_percent"):
                if not cases[0][field]<=cases[1][field]<=cases[2][field]:return None
            if not cases[0]["discount_percent"]>=cases[1]["discount_percent"]>=cases[2]["discount_percent"]:return None
            return {**body,"sha256":sha256(canonical(body)).hexdigest()}
        if set(scenarios)!={"FCFF","FCFE"}:return None
        for model in ("FCFF","FCFE"):
            cases=scenarios[model]
            if not isinstance(cases,list) or len(cases)!=3 or [r.get("case") for r in cases if isinstance(r,dict)]!=["BEAR","BASE","BULL"]:return None
            for case in cases:
                if set(case)!={"case","growth_percent","discount_percent","terminal_growth_percent"}:return None
                if (not num(case["growth_percent"],-40,40) or not num(case["discount_percent"],5,40)
                        or not num(case["terminal_growth_percent"],0,8)
                        or case["discount_percent"]-case["terminal_growth_percent"]<2):return None
            if not cases[0]["growth_percent"]<=cases[1]["growth_percent"]<=cases[2]["growth_percent"]:return None
            if not cases[0]["discount_percent"]>=cases[1]["discount_percent"]>=cases[2]["discount_percent"]:return None
            if not cases[0]["terminal_growth_percent"]<=cases[1]["terminal_growth_percent"]<=cases[2]["terminal_growth_percent"]:return None
        return {**body,"sha256":sha256(canonical(body)).hexdigest()}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,InvalidSignature,OverflowError,Base64Error):return None
