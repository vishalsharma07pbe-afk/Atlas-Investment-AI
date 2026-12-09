#!/usr/bin/env python3
"""Exact-commit engineering and independently attested public release gate.
Reads only public/repository CI metadata via gh. Does not inspect private ledgers,
credentials, local runtime data, or execute a release. Review receipts must be
redacted and signed by an independently trusted reviewer outside the repository.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, re, subprocess, sys
from pathlib import Path

CHECKS={
 "ATLAS checks": {
  "React build and tests","Python unit tests","Spring Boot unit and database integration tests",
  "Existing API endpoint compatibility","Compose config and Python syntax",
  "Private finance isolated preview integration","Private local model synthetic integration",
  "Real Spring-to-Python AI security integration","Full local stack HTTP integration",
  "Production image and gateway integration"},
 "ATLAS security scans": {"OSV full dependency scan / osv-scan","OSV resolved Java and Python runtime dependencies","codeql (java-kotlin)",
  "codeql (javascript-typescript)","codeql (python)"},
 "ATLAS native preview":{"Native macOS compile and synthetic storage acceptance",
  "Android SMS compile and synthetic parser tests","iOS selected-message action compile and parser tests"},
}
WORKFLOWS={
 "ATLAS checks":"atlas-checks.yml","ATLAS security scans":"security-scans.yml",
 "ATLAS native preview":"atlas-native-preview.yml"}
# These gates are independent attestations, NOT inferred from successful CI.
GATES={
 "scope-reconciliation","native-signed-notarized-package","owner-isolation-and-egress",
 "independent-security-review","privacy-and-regulatory-review","dependency-and-data-rights",
 "authorized-live-research-acceptance","investment-effectiveness-and-policy",
 "recovery-and-upgrade-drill","device-usability-and-resource-budget",
 "incident-response-and-operational-ownership","release-provenance-and-rollback",
 "explicit-owner-release-approval",
}
SHA=re.compile(r"^[a-f0-9]{40}$")
DIGEST=re.compile(r"^[a-f0-9]{64}$")
TAG=re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+(?:[.-][A-Za-z0-9.-]+)?$")
REPO=re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
class Rejected(ValueError): pass

def require(condition,code):
 if not condition: raise Rejected(code)

def unique_json(raw):
 def pairs(items):
  out={}
  for k,v in items:
   require(k not in out,"DUPLICATE_JSON_KEY")
   out[k]=v
  return out
 return json.loads(raw,object_pairs_hook=pairs)

def gh(endpoint):
 result=subprocess.run(["gh","api","--method","GET",endpoint],check=True,capture_output=True,timeout=60)
 return unique_json(result.stdout)

def expected_jobs(name,event):
 return CHECKS[name]|({"OSV dependency review / osv-scan"} if name=="ATLAS security scans" and event=="pull_request" else set())

def evaluate_ci(commit,event,runs,fetch_jobs):
 require(SHA.fullmatch(commit),"INVALID_COMMIT")
 require(event in ("pull_request","push"),"INVALID_EVENT")
 report={}
 for name,path in WORKFLOWS.items():
  matches=[r for r in runs if r.get("head_sha")==commit and r.get("event")==event and r.get("name")==name and r.get("path")==".github/workflows/"+path]
  if not matches:
   report[name]={"status":"MISSING","missing":sorted(expected_jobs(name,event))}
   continue
  # Newer queued or failed runs supersede older successes. Never cherry-pick.
  latest=max(matches,key=lambda r:(r["run_number"],r.get("run_attempt",1),r["id"]))
  jobs=fetch_jobs(latest["id"],latest.get("run_attempt",1))
  required=expected_jobs(name,event)
  grouped={j["name"]:[] for j in jobs}
  for j in jobs: grouped[j["name"]].append(j)
  missing=sorted(required-set(grouped))
  failed=sorted(k for k in required&set(grouped) if len(grouped[k])!=1 or grouped[k][0].get("status")!="completed" or grouped[k][0].get("conclusion")!="success")
  # No unrecognized failing job can disappear from the gate.
  unexpected=sorted(j["name"] for j in jobs if j.get("conclusion") not in ("success","skipped") and j["name"] not in required)
  passed=latest.get("status")=="completed" and latest.get("conclusion")=="success" and not missing and not failed and not unexpected
  report[name]={"status":"PASS" if passed else "BLOCKED","run_id":latest["id"],"attempt":latest.get("run_attempt",1),"missing":missing,"failed_or_pending":failed,"unexpected":unexpected}
 return report

def verify_approval(raw,commit,tag,today):
 a=unique_json(raw)
 require(isinstance(a,dict) and set(a)=={"version","scope","commit","tag","reviewed_on","expires_on","gates"},"INVALID_APPROVAL_SCHEMA")
 require(a["version"]==1 and type(a["version"]) is int and a["scope"]=="PUBLIC_RELEASE" and a["commit"]==commit and a["tag"]==tag,"APPROVAL_SCOPE_MISMATCH")
 require(SHA.fullmatch(commit) and TAG.fullmatch(tag),"INVALID_RELEASE_IDENTITY")
 reviewed=dt.date.fromisoformat(a["reviewed_on"]);expires=dt.date.fromisoformat(a["expires_on"])
 require(reviewed<=today<=expires and dt.timedelta(days=0)<=expires-reviewed<=dt.timedelta(days=30),"APPROVAL_EXPIRED")
 require(isinstance(a["gates"],dict) and set(a["gates"])==GATES,"MISSING_INDEPENDENT_GATES")
 for value in a["gates"].values():
  require(isinstance(value,dict) and set(value)=={"status","evidence_sha256"} and value["status"]=="APPROVED" and isinstance(value["evidence_sha256"],str) and DIGEST.fullmatch(value["evidence_sha256"]),"UNAPPROVED_GATE")
 return {key:"ATTESTED" for key in sorted(GATES)}

def authenticate_approval(approval,signature,key,fingerprint):
 require(DIGEST.fullmatch(fingerprint),"TRUSTED_REVIEW_FINGERPRINT_REQUIRED")
 for p,n in ((approval,100_000),(signature,8192),(key,16384)):
  require(p.is_file() and not p.is_symlink() and p.stat().st_size<=n,"INVALID_REVIEW_FILE")
 # Pinned DER key fingerprint avoids alternate PEM whitespace encodings.
 der=subprocess.run(["openssl","pkey","-pubin","-in",str(key),"-outform","DER"],check=True,capture_output=True,timeout=10).stdout
 require(hashlib.sha256(der).hexdigest()==fingerprint,"REVIEWER_KEY_MISMATCH")
 result=subprocess.run(["openssl","dgst","-sha256","-verify",str(key),"-signature",str(signature),str(approval)],capture_output=True,timeout=10)
 require(result.returncode==0,"INVALID_REVIEW_SIGNATURE")
 return approval.read_bytes()

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--repo",required=True);p.add_argument("--commit",required=True);p.add_argument("--event",choices=["pull_request","push"],default="pull_request")
 p.add_argument("--mode",choices=["engineering","public-release"],default="engineering")
 p.add_argument("--tag");p.add_argument("--approval",type=Path);p.add_argument("--signature",type=Path);p.add_argument("--review-key",type=Path);p.add_argument("--review-fingerprint")
 a=p.parse_args()
 try:
  require(REPO.fullmatch(a.repo) and SHA.fullmatch(a.commit),"INVALID_REPO_OR_COMMIT")
  base="repos/"+a.repo+"/actions/runs"
  page=gh(base+"?head_sha="+a.commit+"&event="+a.event+"&per_page=100")
  require(page["total_count"]<=100,"CI_RESULTS_REQUIRE_PAGINATION")
  def jobs(run,attempt):
   r=gh(base+"/"+str(run)+"/attempts/"+str(attempt)+"/jobs?per_page=100")
   require(r["total_count"]<=100,"CI_JOBS_REQUIRE_PAGINATION")
   return r["jobs"]
  ci=evaluate_ci(a.commit,a.event,page["workflow_runs"],jobs)
  engineering=all(x["status"]=="PASS" for x in ci.values())
  out={"commit":a.commit,"engineering":"PASS" if engineering else "BLOCKED","workflows":ci,"public_release":"NOT_AUTHORIZED","investment_qualification":"NOT_CERTIFIED_BY_CI"}
  if a.mode=="public-release":
   require(a.event=="push" and engineering,"EXACT_MAIN_CI_REQUIRED")
   require(a.tag and a.approval and a.signature and a.review_key and a.review_fingerprint,"INDEPENDENT_RELEASE_REVIEW_REQUIRED")
   raw=authenticate_approval(a.approval,a.signature,a.review_key,a.review_fingerprint)
   out["independent_gates"]=verify_approval(raw,a.commit,a.tag,dt.datetime.now(dt.timezone.utc).date())
   out["public_release"]="AUTHORIZED_BY_SIGNED_REVIEW"
  print(json.dumps(out,indent=2,sort_keys=True))
  return 0 if engineering else 1
 except (Rejected,ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as e:
  print(json.dumps({"status":"BLOCKED","reason":str(e) if isinstance(e,Rejected) else "RELEASE_EVIDENCE_UNAVAILABLE_OR_INVALID"}))
  return 1
if __name__=="__main__":sys.exit(main())
