"""Offline, redacted source configuration audit and opt-in proposal.

Run from repository root using python3 -m intelligence.app.source_configuration.
No external calls, no secret output, no active configuration writes.
"""
import argparse,json,os,re,stat
from datetime import datetime,timezone
from pathlib import Path
from hashlib import sha256
from . import publisher_scope as scope,entitlement_registry as ent

ROOT=Path(__file__).resolve().parents[2]
CATALOG=ROOT/"docs/atlas-publisher-review-candidates.json"
LOCAL=ROOT/"data/filing-reports"
APPROVALS=LOCAL/"publisher-approvals.json"
ACTIVE=LOCAL/"publisher-recovery.json"
PROPOSED=LOCAL/"publisher-recovery.proposed.json"
FLAGS=("MARKET_DATA_USAGE_RIGHTS_CONFIRMED","MARKET_DATA_ENTITLEMENT_CONFIRMED",
       "ATLAS_TRUSTED_PUBLISHER_RECOVERY_ENABLED","ATLAS_NSE_ARCHIVE_AUTHORIZED","ATLAS_BSE_ARCHIVE_AUTHORIZED",
       "ATLAS_UPSTOX_PRICE_ADJUSTED_NSE_CONFIRMED","ATLAS_UPSTOX_PRICE_ADJUSTED_BSE_CONFIRMED",
       "ATLAS_NSE_CORPORATE_ACTIONS_ENABLED","ATLAS_NSE_FINANCIAL_FILINGS_ENABLED","ATLAS_NSE_FINANCIAL_INDEX_ENABLED",
       "ATLAS_NSE_PLEDGE_FILINGS_ENABLED","ATLAS_MF_AMFI_TER_AUTO_ENABLED","ATLAS_MF_OFFICIAL_AMC_ENABLED",
       "ATLAS_MF_OFFICIAL_TRI_ENABLED","ATLAS_MF_TRI_WEBSITE_ENABLED","ATLAS_VALUATION_EVIDENCE_ENABLED",
       "ATLAS_LONG_HISTORY_VALIDATION_ENABLED")
PINS=("ATLAS_VALUATION_REVIEW_TRUST_KEY_SHA256","ATLAS_POLICY_REVIEW_TRUST_KEY_SHA256",
      "ATLAS_HISTORICAL_REVIEW_TRUST_KEY_SHA256")
EXPIRES=("ATLAS_NSE_ARCHIVE_AUTHORIZED_UNTIL","ATLAS_BSE_ARCHIVE_AUTHORIZED_UNTIL")
WANTED=set(FLAGS+PINS+EXPIRES+("ATLAS_SOURCE_GRANT_ACCOUNT","ATLAS_OPEN_MACRO_PUBLICATIONS_ENABLED"))

def candidate_id(row):
    return sha256(json.dumps(scope.validate_scope(row),separators=(",",":")).encode()).hexdigest()

def candidates(root):
    if (not isinstance(root,dict) or root.get("schema")!="ATLAS-PUBLISHER-REVIEW-CANDIDATES-1"
            or root.get("authorization_attested") is not False or not isinstance(root.get("sources"),list)):raise ValueError("CATALOG_SCHEMA")
    out={}
    for row in root["sources"]:
        i=candidate_id(row)
        if i in out or row["valid_until"] is not None or row["permission_reference"] is not None:raise ValueError("CATALOG_SCOPE")
        out[i]=row
    return out

def proposal(catalog,approvals,existing,instant):
    choices=candidates(catalog)
    if (not isinstance(approvals,dict) or set(approvals)!={"schema","approved"}
            or approvals["schema"]!="ATLAS-EXPLICIT-SOURCE-APPROVALS-1" or not isinstance(approvals["approved"],list)
            or not approvals["approved"]):raise ValueError("APPROVAL_SCHEMA")
    scope.validate_manifest(existing,instant)
    rows=list(existing["sources"]);seen={scope.validate_scope(v)[:4] for v in rows};selected=set()
    for item in approvals["approved"]:
        if not isinstance(item,dict) or set(item)!={"candidate_id","permission_reference","valid_until","rights_confirmed"} or item["rights_confirmed"] is not True:raise ValueError("APPROVAL_REQUIRED")
        key=item["candidate_id"]
        if not isinstance(key,str) or key not in choices or key in selected:raise ValueError("APPROVAL_IDENTITY")
        selected.add(key)
        row={**choices[key],"permission_reference":item["permission_reference"],"valid_until":item["valid_until"]}
        checked,status,_=scope.validate_manifest({"schema":scope.VERSION,"sources":[row]},instant)
        if status!="ACTIVE_DECLARATIONS" or len(checked)!=1:raise ValueError("APPROVAL_EXPIRED")
        identity=scope.validate_scope(row)[:4]
        if identity in seen:raise ValueError("EXISTING_DECLARATION_REQUIRES_MANUAL_REVIEW")
        seen.add(identity);rows.append(row)
    result={"schema":scope.VERSION,"sources":rows}
    scope.validate_manifest(result,instant)
    return result

def read_env(path):
    values={};ambiguous=set()
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):raise ValueError("ENV_FILE")
            raw=f.read(256001)
        if len(raw)>256000:raise ValueError("ENV_SIZE")
        for line in raw.decode().splitlines():
            key,sep,value=line.partition("=");key=key.strip()
            if not sep or key not in WANTED:continue
            value=value.strip()
            if value.startswith(("'",'"')) and value.endswith(value[0]):value=value[1:-1]
            elif " #" in value:value=value.split(" #",1)[0].strip()
            if key in values:ambiguous.add(key)
            values[key]=value
    except FileNotFoundError:pass
    for key in WANTED:
        if key in os.environ:values[key]=os.environ[key]
    return values,ambiguous

def pin_state(pin,path):
    if not re.fullmatch(r"[a-f0-9]{64}",pin or ""):return "PIN_MISSING_OR_INVALID"
    try:
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):return "PUBLIC_KEY_INVALID"
            key=f.read(33)
        if len(key)!=32:return "PUBLIC_KEY_INVALID"
        return "PIN_MATCHES_PUBLIC_KEY" if sha256(key).hexdigest()==pin else "PIN_MISMATCH"
    except OSError:return "PUBLIC_KEY_UNAVAILABLE"

def audit(root,env,ambiguous,instant,existing,*,key_dir=LOCAL):
    entries=candidates(root)
    _,state,expired=scope.validate_manifest(existing,instant)
    flags={k:"AMBIGUOUS" if k in ambiguous else "ENABLED" if env.get(k,"").lower()=="true" else "DISABLED" if env.get(k,"").lower() in ("","false") else "INVALID" for k in FLAGS}
    names=("valuation-review-public-key.bin","policy-review-public-key.bin","historical-review-public-key.bin")
    pins={k:"AMBIGUOUS" if k in ambiguous else pin_state(env.get(k),key_dir/name) for k,name in zip(PINS,names)}
    for k in PINS:
        if k not in ambiguous and env.get(k) and any(other!=k and other not in ambiguous and env.get(other)==env.get(k) for other in PINS):
            pins[k]="CONFLICTING_REVIEW_PIN"
    expiries={}
    for k in EXPIRES:
        if k in ambiguous:
            expiries[k]="AMBIGUOUS"
            continue
        try:
            t=datetime.fromisoformat(env.get(k,""));expiries[k]="DECLARED_CURRENT" if t.tzinfo is not None and t>instant else "EXPIRED_OR_INVALID"
        except (ValueError,TypeError):expiries[k]="MISSING_OR_INVALID"
    # The built-in public macro lane requires no private grant file; report
    # it independently from the operator's explicitly scoped declarations.
    from . import trusted_publisher_recovery as recovery
    open_flag=env.get("ATLAS_OPEN_MACRO_PUBLICATIONS_ENABLED","true").lower()
    open_config=(open_flag=="true" and flags["MARKET_DATA_USAGE_RIGHTS_CONFIRMED"]=="ENABLED"
                 and "ATLAS_OPEN_MACRO_PUBLICATIONS_ENABLED" not in ambiguous)
    open_count=len(recovery.published_terms_sources(instant,env)) if open_config else 0
    return {"methodology":"SOURCE-CONFIGURATION-PREFLIGHT-1","source_candidates":len(entries),
            "published_terms_document_count":open_count,
            "published_terms_access":"CONFIGURED_OPEN_PUBLICATIONS" if open_count else "NOT_CONFIGURED_OR_NO_CURRENT_SEED",
            "publisher_manifest":state,"expired_declarations":expired,"flags":flags,"review_pins":pins,
            "archive_expiries":expiries,"scoped_grant_account":"CONFIGURED" if env.get("ATLAS_SOURCE_GRANT_ACCOUNT") else "NOT_CONFIGURED",
            "authorization_verified":False,"activation_performed":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--candidate-list",action="store_true",help="Print public candidate IDs for an explicit local approval file")
    mode.add_argument("--prepare",action="store_true",help="Prepare a new inactive proposed manifest from explicit owner approvals")
    args=parser.parse_args()
    instant=datetime.now(timezone.utc)
    try:
        root=scope.load_json(CATALOG)
        if args.candidate_list:
            print(json.dumps({"sources":[{"candidate_id":k,"publisher":v["publisher"],"objective":v["objective"],"identity":v["identity"],"url":v["url"],"kind":v["kind"]} for k,v in candidates(root).items()]},indent=2))
            return 0
        missing=False
        try:existing=scope.load_json(ACTIVE)
        except FileNotFoundError:
            existing={"schema":scope.VERSION,"sources":[]};missing=True
        if args.prepare:
            result=proposal(root,scope.load_json(APPROVALS),existing,instant)
            if LOCAL.is_symlink() or not LOCAL.is_dir():raise ValueError("LOCAL_DIRECTORY")
            # Preserve active grants. Only create a separate, inactive local proposal.
            fd=os.open(PROPOSED,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"w") as f:
                json.dump(result,f,indent=2,allow_nan=False);f.write("\n")
            print(json.dumps({"status":"INACTIVE_PROPOSAL_PREPARED","declaration_count":len(result["sources"]),"activation_performed":False}))
            return 0
        env,ambiguous=read_env(ROOT/".env")
        report=audit(root,env,ambiguous,instant,existing)
        if missing:report["publisher_manifest"]="MANIFEST_MISSING"
        grants,error=ent.load_manifest(ROOT/"data/entitlements/sources.json")
        report["scoped_entitlements"]={"status":error or "DECLARATIONS_PRESENT","count":len(grants)}
        print(json.dumps(report,indent=2,sort_keys=True));return 0
    except (ValueError,TypeError,KeyError,OSError,AttributeError,OverflowError):
        print(json.dumps({"status":"CONFIGURATION_REVIEW_REQUIRED","activation_performed":False}));return 1
if __name__=="__main__":raise SystemExit(main())
