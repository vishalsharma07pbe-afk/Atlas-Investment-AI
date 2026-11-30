import datetime as dt
import json
import unittest
from scripts.release_readiness import CHECKS,WORKFLOWS,GATES,evaluate_ci,expected_jobs,verify_approval,Rejected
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
if __name__=="__main__":unittest.main()
