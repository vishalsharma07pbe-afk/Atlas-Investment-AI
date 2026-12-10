"""Separate loopback-only public source acceptance and unsigned reviewer export.

No authenticated response or diagnostic dictionary is printed. The redacted
source report is written to a fixed, owner-local generated file; the terminal
receives only fixed status labels. The legacy full-engine CLI is unchanged.
"""
import argparse,getpass,json,os,stat,tempfile
from datetime import datetime,timezone
from pathlib import Path
from local_research_acceptance import BASES,LocalSession
from source_acceptance import collect_sources
from source_review_packet import export_local,prepare_generated

DIRECTORY=Path(__file__).resolve().parents[1]/"data/filing-reports"
REPORT_NAME="source-acceptance-redacted.json"

def write_report(report,*,directory=DIRECTORY):
    """Atomically replace only the generated redacted report, not source grants."""
    if directory.is_symlink() or not directory.is_dir():raise ValueError("LOCAL_REPORT_DIRECTORY")
    target=directory/REPORT_NAME
    if target.is_symlink():raise ValueError("LOCAL_REPORT_SYMLINK")
    if target.exists() and not stat.S_ISREG(target.stat().st_mode):raise ValueError("LOCAL_REPORT_TARGET")
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=directory,prefix=".source-acceptance-",delete=False) as out:
            name=out.name
            json.dump({**report,"generated_at":datetime.now(timezone.utc).isoformat()},out,indent=2,sort_keys=True,allow_nan=False)
            out.write("\n")
        os.replace(name,target)
        name=None
    finally:
        if name is not None:Path(name).unlink(missing_ok=True)

def failed_report():
    return {"methodology":"SOURCE-ACCEPTANCE-2","runtime":"BLOCKED",
            "status":"SOURCE_DIAGNOSTIC_FAILED","lanes":{},
            "notice":"Current diagnostic failed; no prior observations are presented as current."}

def authenticated_session(base):
    session=LocalSession(base)
    email=input("Local ATLAS account email: ").strip()
    password=getpass.getpass("Local ATLAS password: ")
    try:
        login=session.request("/api/v1/auth/login","POST",{"email":email,"password":password})
    finally:
        del password,email
    token=login.get("access_token")
    if not isinstance(token,str) or not token:raise RuntimeError("SESSION_TOKEN_MISSING")
    session.token=token
    return session

def run(session,*,review=False,directory=DIRECTORY):
    """Returns only internal booleans; no raw response or result for logging."""
    report=None
    packet_written=False
    logout_ok=False
    try:
        session.request("/api/v1/auth/me")
        if review:
            packet_written=export_local(session.request("/intelligence/api/v1/intelligence/research/overview"),directory=directory)["packet_written"] is True
        else:
            report=collect_sources(session.request,prepare_review=lambda overview:prepare_generated(overview,directory=directory))
    except (RuntimeError,ValueError,TypeError,KeyError,AttributeError,OSError):
        if review:raise
        report=failed_report()
    finally:
        if session.token:
            try:
                session.request("/api/v1/auth/logout","POST")
                logout_ok=True
            except (RuntimeError,ValueError):pass
            finally:session.token=None
    if review:return packet_written and logout_ok,packet_written
    if report is None:return False,False
    if not logout_ok:
        report["runtime"]="BLOCKED"
        report["checks"]={"session_logout":"BLOCKED"}
    write_report(report,directory=directory)
    return report["runtime"]=="PASS" and report["status"]=="CAPABILITY_AUDIT_COMPLETED",True

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url",choices=BASES,default=BASES[0])
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--source-acceptance",action="store_true")
    mode.add_argument("--review-packet",action="store_true")
    args=parser.parse_args()
    try:
        passed,written=run(authenticated_session(args.base_url),review=args.review_packet)
    except (EOFError,RuntimeError,ValueError,TypeError,KeyError,AttributeError,OSError):
        if not args.review_packet:
            try:write_report(failed_report())
            except (OSError,ValueError):pass
        print("BLOCKED: LOCAL_ACCEPTANCE_OR_EXPORT_FAILED")
        return 1
    if args.review_packet:
        if passed:print("UNSIGNED_LOCAL_REVIEW_PACKET_WRITTEN: data/filing-reports/unsigned-public-review-packet.json")
        else:print("BLOCKED: REVIEW_PACKET_NOT_WRITTEN_OR_LOGOUT_FAILED")
    elif written:
        print("REDACTED_SOURCE_REPORT_WRITTEN: data/filing-reports/source-acceptance-redacted.json")
        if passed:print("CAPABILITY_AUDIT_COMPLETED: inspect individual evidence states; not investment acceptance")
        else:print("SOURCE_DIAGNOSTIC_OR_RUNTIME_BLOCKED")
    else:print("BLOCKED: SOURCE_REPORT_NOT_WRITTEN")
    return 0 if passed else 1

if __name__=="__main__":raise SystemExit(main())
