from datetime import date
from copy import deepcopy
import unittest
from unittest.mock import patch
from app import reviewed_market_history as h

ISIN="INE002A01018"
ROLES=sorted(h.ROLES)
SOURCES=[{"sha256":str(i+1)*64,"role":role,"venue":"INDIA" if role in ("CALENDAR","BENCHMARK_TRI","MEMBERSHIP") else "BSE"} for i,role in enumerate(ROLES)]
H={s["role"]:s["sha256"] for s in SOURCES}
TODAY=date(2026,12,9)
def fixture():
    base={"isin":ISIN,"exchange":"BSE","symbol":"TEST","known_on":"2026-12-01"}
    initial={**base,"status":"ACTIVE","member":True,"listed_on":"2020-01-01","source_sha256":H["LISTING_EVENTS"],"membership_sha256":H["MEMBERSHIP"]}
    rows=[]
    for i,close in enumerate((100,50,49,49,40)):
        day=f"2026-12-0{i+1}"
        rows.append({"date":day,"calendar_sha256":H["CALENDAR"],"benchmark_sha256":H["BENCHMARK_TRI"],
            "benchmark_tri":100,"listing_events":[],"membership_events":[],"corporate_actions":[],"members":[ISIN],
            "observations":{ISIN:{"exchange":"BSE","symbol":"TEST","basis":"RAW_CLOSE","close":close,
                "turnover_cr":10,"source_sha256":H["RAW_PRICES"]}}})
    rows[1]["corporate_actions"]=[{**base,"source_sha256":H["CORPORATE_ACTIONS"],"method":"REVIEWED_GROSS_EX_DATE_TERMS","post_shares_per_pre_share":"2","cash_per_pre_share":"0"}]
    rows[2]["corporate_actions"]=[{**base,"source_sha256":H["CORPORATE_ACTIONS"],"method":"REVIEWED_GROSS_EX_DATE_TERMS","post_shares_per_pre_share":"1","cash_per_pre_share":"1"}]
    rows[3]["listing_events"]=[{**base,"kind":"SUSPEND","source_sha256":H["LISTING_EVENTS"]}]
    rows[3]["members"]=[];rows[3]["observations"][ISIN].update(basis="REVIEWED_SUSPENDED_MARK",turnover_cr=0)
    rows[4]["listing_events"]=[{**base,"kind":"MERGER","source_sha256":H["LISTING_EVENTS"],"terminal_sha256":H["TERMINAL_EVENTS"]}]
    rows[4]["members"]=[];rows[4]["observations"][ISIN].update(basis="REVIEWED_TERMINAL_CASH_EQUIVALENT",turnover_cr=0,source_sha256=H["TERMINAL_EVENTS"])
    return {"methodology":h.VERSION,"initial_listings":[initial],"sessions":rows,"calendar_sessions":[r["date"] for r in rows],"benchmark":"NIFTY 500 TRI"}


class BatchOneReconciliationTest(unittest.TestCase):
    def test_verified_terms_reinvest_and_terminal(self):
        r=h.materialize(fixture(),SOURCES,TODAY)
        assert [s["observations"][ISIN][0] for s in r["sessions"][:4]]==[100,100,100,100]
        assert r["sessions"][-1]["terminal"]==[ISIN]
        self.assertAlmostEqual(r["sessions"][-1]["observations"][ISIN][0],100*40/49)
        assert r["_nontradable_by_date"]=={"2026-12-04":[ISIN]}
        assert r["_listing_event_counts"]=={"SUSPEND":1,"MERGER":1}

    def test_no_inferred_membership_or_missing_mark(self):
        for mutation in (
            lambda x:x["sessions"][1]["members"].clear(),
            lambda x:x["sessions"][3]["observations"].clear(),
            lambda x:x["sessions"][1]["corporate_actions"][0].update(known_on="2026-12-09"),
            lambda x:x["sessions"][1]["corporate_actions"][0].update(exchange="NSE"),
            lambda x:x["sessions"][4]["observations"][ISIN].update(source_sha256=H["RAW_PRICES"]),
            lambda x:x["sessions"][3]["observations"][ISIN].update(turnover_cr=1)):
            root=fixture();mutation(root)
            with self.assertRaises(ValueError):h.materialize(root,SOURCES,TODAY)


    def test_signed_manifest_verifies_bytes_and_revocation(self):
        import tempfile,os
        from pathlib import Path
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        tmp_path=Path(directory.name)
        patcher=patch.dict(os.environ,{})
        patcher.start()
        self.addCleanup(patcher.stop)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        from hashlib import sha256
        from base64 import b64encode
        import json
        key=Ed25519PrivateKey.generate()
        public=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
        (tmp_path/h.KEY).write_bytes(public)
        os.environ[h.PIN]=sha256(public).hexdigest()
        root=fixture();sources=[]
        mapping={}
        for n,source in enumerate(SOURCES):
            file=f"source-{n}.json";raw=f"test fixture {n}".encode()
            (tmp_path/file).write_bytes(raw)
            pin=sha256(raw).hexdigest();mapping[source["sha256"]]=pin
            sources.append({**source,"sha256":pin,"file":file})
        # Replace fixture receipt digests in the extracted corpus with the
        # exact supporting file hashes, never with a fabricated live source.
        raw=json.dumps(root)
        for old,new in mapping.items():raw=raw.replace(old,new)
        payload=raw.encode();(tmp_path/"corpus.json").write_bytes(payload)
        body={"schema":h.VERSION,"reviewed_on":"2026-12-08","expires_on":"2027-01-01","scope":"DECLARED_HISTORICAL_UNIVERSE",
            "authorization_attested":True,"coverage_reviewed":True,"corpus":{"file":"corpus.json","sha256":sha256(payload).hexdigest()},"sources":sources}
        (tmp_path/h.MANIFEST).write_text(json.dumps({"payload":body,"signature":b64encode(key.sign(h.canonical(body))).decode()}))
        _,fingerprint=h.manifest(tmp_path,TODAY)
        assert h.load(tmp_path,TODAY,fingerprint)["_verified_history"]["qualified"] is False
        (tmp_path/sources[0]["file"]).write_bytes(b"changed")
        with self.assertRaises(ValueError):h.load(tmp_path,TODAY,fingerprint)
        os.environ[h.PIN]=""
        with self.assertRaises(ValueError):h.manifest(tmp_path,TODAY)
