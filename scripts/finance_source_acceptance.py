#!/usr/bin/env python3
"""Verify independently signed, redacted private-source acceptance evidence.

Never grants mailbox access or changes configuration. CI and actual owner/device
review are separate. A successful signature attests review; it cannot prove the
evidence itself. Keep production connections blocked until explicit release.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

try:
    from .release_readiness import SHA,DIGEST,REPO,unique_json,require,Rejected,gh,evaluate_ci
except ImportError:
    from release_readiness import SHA,DIGEST,REPO,unique_json,require,Rejected,gh,evaluate_ci

GATES={
 "synthetic-leakage-and-recovery","merchant-template-catalog",
 "anonymous-account-owner-and-exporter","encrypted-archive-and-ledger-acknowledgement",
 "macos-source-and-publication-egress","physical-mobile-and-provider-consent",
 "independent-adversarial-security-review","explicit-owner-production-approval",
}

def checked_approval(raw,commit,today):
    a=unique_json(raw)
    require(type(a) is dict and set(a)=={"version","scope","commit","reviewed_on","expires_on","gates"},"INVALID_SOURCE_APPROVAL")
    require(type(a["version"]) is int and a["version"]==1 and a["scope"]=="PRIVATE_SOURCE_PRODUCTION" and a["commit"]==commit and SHA.fullmatch(commit),"SOURCE_SCOPE_OR_COMMIT_MISMATCH")
    reviewed=dt.date.fromisoformat(a["reviewed_on"]);expires=dt.date.fromisoformat(a["expires_on"])
    require(reviewed.isoformat()==a["reviewed_on"] and expires.isoformat()==a["expires_on"] and reviewed<=today<=expires and (expires-reviewed).days<=30,"SOURCE_APPROVAL_EXPIRED")
    require(type(a["gates"]) is dict and set(a["gates"])==GATES,"MISSING_SOURCE_GATES")
    for gate in a["gates"].values():
        require(type(gate) is dict and set(gate)=={"status","evidence_sha256"} and gate["status"]=="APPROVED" and type(gate["evidence_sha256"]) is str and DIGEST.fullmatch(gate["evidence_sha256"]),"UNAPPROVED_SOURCE_GATE")
    return {g:"ATTESTED" for g in sorted(GATES)}

def read_once(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        info=os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid==os.getuid() and info.st_nlink==1 and not info.st_mode&0o022 and 0<info.st_size<=limit,"UNSAFE_REVIEW_FILE")
        raw=f.read(limit+1)
    require(0<len(raw)<=limit,"REVIEW_FILE_LIMIT")
    return raw

def verify_review(approval,signature,key,fingerprint,commit,today):
    require(type(fingerprint) is str and DIGEST.fullmatch(fingerprint),"INDEPENDENT_REVIEWER_PIN_REQUIRED")
    raw=read_once(approval,100_000)
    sig=read_once(signature,8192)
    pub=serialization.load_pem_public_key(read_once(key,16384))
    require(isinstance(pub,ec.EllipticCurvePublicKey) and isinstance(pub.curve,ec.SECP256R1),"SOURCE_REVIEW_KEY_TYPE")
    der=pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    require(hashlib.sha256(der).hexdigest()==fingerprint,"INDEPENDENT_REVIEWER_PIN_MISMATCH")
    try:pub.verify(sig,raw,ec.ECDSA(hashes.SHA256()))
    except Exception:raise Rejected("INVALID_SOURCE_REVIEW_SIGNATURE") from None
    return checked_approval(raw,commit,today)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True);p.add_argument("--commit",required=True)
    p.add_argument("--approval",type=Path,required=True);p.add_argument("--signature",type=Path,required=True)
    p.add_argument("--review-key",type=Path,required=True);p.add_argument("--review-fingerprint",required=True)
    args=p.parse_args()
    try:
        require(REPO.fullmatch(args.repo) and SHA.fullmatch(args.commit),"INVALID_REPO_OR_COMMIT")
        base="repos/"+args.repo+"/actions/runs"
        page=gh(base+"?head_sha="+args.commit+"&event=pull_request&per_page=100")
        require(page["total_count"]<=100,"CI_RESULTS_REQUIRE_PAGINATION")
        def jobs(run,attempt):
            v=gh(base+"/"+str(run)+"/attempts/"+str(attempt)+"/jobs?per_page=100")
            require(v["total_count"]<=100,"CI_JOBS_REQUIRE_PAGINATION")
            return v["jobs"]
        ci=evaluate_ci(args.commit,"pull_request",page["workflow_runs"],jobs)
        require(all(v["status"]=="PASS" for v in ci.values()),"EXACT_SOURCE_CI_REQUIRED")
        accepted=verify_review(args.approval,args.signature,args.review_key,args.review_fingerprint,args.commit,dt.datetime.now(dt.timezone.utc).date())
        print(json.dumps({"commit":args.commit,"engineering":"PASS","review":accepted,"production_access":"REQUIRES_SEPARATE_OWNER_RELEASE"},sort_keys=True))
        return 0
    except Exception as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e) if isinstance(e,Rejected) else "SOURCE_REVIEW_UNAVAILABLE_OR_INVALID","production_access":"NOT_AUTHORIZED"}))
        return 1

if __name__=="__main__":sys.exit(main())
