import datetime as dt
import json
import hashlib
import pathlib
import subprocess
import tempfile
import unittest
from scripts.release_readiness import CHECKS,WORKFLOWS,GATES,evaluate_ci,expected_jobs,verify_approval,authenticate_approval,Rejected
SHA="a"*40
def runs(event="pull_request"):
 return [{"id":i+1,"name":name,"path":".github/workflows/"+path,"head_sha":SHA,"event":event,"run_number":1,"run_attempt":1,"status":"completed","conclusion":"success"} for i,(name,path) in enumerate(WORKFLOWS.items())]
def good_jobs(event):
 names=list(WORKFLOWS)
 return lambda id,attempt:[{"name":n,"status":"completed","conclusion":"success"} for n in expected_jobs(names[id-1],event)]
class ReleaseGateTests(unittest.TestCase):
 def test_exact_commit_native_and_security_required(self):
  r=runs(); self.assertTrue(all(v["status"]=="PASS" for v in evaluate_ci(SHA,"pull_request",r,good_jobs("pull_request")).values()))
  r[-1]["head_sha"]="b"*40
  self.assertEqual(evaluate_ci(SHA,"pull_request",r,good_jobs("pull_request"))["ATLAS native preview"]["status"],"MISSING")
 def test_newer_failed_run_supersedes_older_success(self):
  r=runs();r.append(dict(r[0],run_number=2,conclusion="failure"))
  self.assertEqual(evaluate_ci(SHA,"pull_request",r,good_jobs("pull_request"))["ATLAS checks"]["status"],"BLOCKED")
 def test_resolved_runtime_dependencies_scan_is_mandatory(self):
  r=runs()
  def missing(id,attempt):
   return [j for j in good_jobs("pull_request")(id,attempt) if j["name"]!="OSV resolved Java and Python runtime dependencies"]
  result=evaluate_ci(SHA,"pull_request",r,missing)["ATLAS security scans"]
  self.assertEqual(result["status"],"BLOCKED")
  self.assertIn("OSV resolved Java and Python runtime dependencies",result["missing"])
 def test_no_skip_or_missing_job(self):
  r=runs()
  def bad(id,attempt):
   j=good_jobs("pull_request")(id,attempt)
   if id==1:j[0]["conclusion"]="skipped"
   return j
  self.assertEqual(evaluate_ci(SHA,"pull_request",r,bad)["ATLAS checks"]["status"],"BLOCKED")
 def test_approval_complete_bound_and_current(self):
  today=dt.date(2026,11,30)
  a={"version":1,"scope":"PUBLIC_RELEASE","commit":SHA,"tag":"v3.0.0","reviewed_on":"2026-11-30","expires_on":"2026-12-01","gates":{k:{"status":"APPROVED","evidence_sha256":"b"*64} for k in GATES}}
  self.assertEqual(len(verify_approval(json.dumps(a),SHA,"v3.0.0",today)),13)
  with self.assertRaises(Rejected):verify_approval(json.dumps(a),SHA,"v3.0.1",today)
  with self.assertRaises(Rejected):verify_approval(json.dumps(a),SHA,"v3.0.0",dt.date(2026,12,2))
  del a["gates"]["independent-security-review"]
  with self.assertRaises(Rejected):verify_approval(json.dumps(a),SHA,"v3.0.0",today)
 def test_detached_review_signature_and_fingerprint_reject_tampering(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);private=root/"test-key.pem";public=root/"test-pub.pem";approval=root/"approval.json";sig=root/"approval.sig"
   subprocess.run(["openssl","genpkey","-algorithm","EC","-pkeyopt","ec_paramgen_curve:P-256","-out",str(private)],check=True,capture_output=True)
   subprocess.run(["openssl","pkey","-in",str(private),"-pubout","-out",str(public)],check=True,capture_output=True)
   der=subprocess.run(["openssl","pkey","-pubin","-in",str(public),"-outform","DER"],check=True,capture_output=True).stdout
   fingerprint=hashlib.sha256(der).hexdigest();approval.write_text('{"synthetic":true}')
   subprocess.run(["openssl","dgst","-sha256","-sign",str(private),"-out",str(sig),str(approval)],check=True,capture_output=True)
   self.assertEqual(authenticate_approval(approval,sig,public,fingerprint),approval.read_bytes())
   with self.assertRaises(Rejected):authenticate_approval(approval,sig,public,"0"*64)
   approval.write_text('{"synthetic":false}')
   with self.assertRaises(Rejected):authenticate_approval(approval,sig,public,fingerprint)
 def test_unexpected_failed_job_and_wrong_event_block(self):
  r=runs()
  def unexpected(id,attempt):
   j=good_jobs("pull_request")(id,attempt)
   if id==1:j.append({"name":"new-gate","status":"completed","conclusion":"failure"})
   return j
  self.assertEqual(evaluate_ci(SHA,"pull_request",r,unexpected)["ATLAS checks"]["status"],"BLOCKED")
  self.assertTrue(all(v["status"]=="MISSING" for v in evaluate_ci(SHA,"push",r,good_jobs("push")).values()))
if __name__=="__main__":unittest.main()
