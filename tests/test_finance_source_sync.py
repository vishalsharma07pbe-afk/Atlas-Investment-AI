import datetime as dt
import tempfile
import unittest
from pathlib import Path
from scripts.finance_source_sync import SourceSync,DAY
from scripts.finance_source_local_publish import PublicationRejected
from scripts.finance_observation_spool import ObservationSpool,Rejected
from scripts.finance_message_publisher import collect,SourceWindowLimit,gmail_messages
from urllib.parse import parse_qs,urlsplit
KEY=bytes(range(32))
RULE={"sender":"test@example.test","template":"INR {amount} debited on {date}.","direction":"debit","method":"UPI"}
CONFIG={"gmail":{"folder":"Label_42","rules":[RULE]}}
DAY_TEST=dt.date(2026,11,30)
START=1794000000
MESSAGE={"id":"synthetic-event","sender":RULE["sender"],"subject":"Test payment","body":"INR 150.25 debited on 2026-11-29."}
class SourceSyncTest(unittest.TestCase):
    def test_restart_overlap_retry_and_no_discard(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool=ObservationSpool(tmp,KEY,"a"*64)
            runner=SourceSync(spool,CONFIG,START,START+10*DAY)
            calls=[]
            def scan(provider,config,window):
                calls.append(window)
                return collect({"sms":{"rules":[RULE]}},KEY,{},[MESSAGE],today=DAY_TEST)
            def fail(_):raise Rejected("network")
            state=runner.cycle(START+10*DAY,scan,fail,DAY_TEST)
            self.assertEqual(state["sources"]["gmail"]["through"],START+7*DAY)
            self.assertTrue(state["publicationPending"])
            restarted=SourceSync(ObservationSpool(tmp,KEY,"a"*64),CONFIG,START,START+10*DAY+300)
            seen=[]
            state=restarted.cycle(START+10*DAY+300,scan,seen.append,DAY_TEST)
            self.assertEqual(calls[1][0],START+5*DAY)
            self.assertEqual(len(seen[0]["entries"]),1)
            self.assertFalse(state["publicationPending"])
            self.assertNotIn(b"Label_42",Path(tmp,"source-checkpoints.enc").read_bytes())
            with self.assertRaises(Rejected):SourceSync(spool,{"gmail":{**CONFIG["gmail"],"folder":"Label_43"}},START,START+11*DAY).cycle(START+11*DAY,scan,seen.append,DAY_TEST)
            spool.path.unlink()
            with self.assertRaises(Rejected):restarted.cycle(START+11*DAY,scan,seen.append,DAY_TEST)
    def test_archive_only_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool=ObservationSpool(tmp,KEY,"a"*64)
            now=START+10*DAY
            runner=SourceSync(spool,CONFIG,START,now)
            def scan(*args):
                return collect({"sms":{"rules":[RULE]}},KEY,{},[MESSAGE],today=DAY_TEST)
            def fail(_):
                raise PublicationRejected("WORKER_DEPENDENCIES")
            first=runner.cycle(now,scan,fail,DAY_TEST)
            self.assertEqual(first["publicationError"],"WORKER_DEPENDENCIES")
            self.assertTrue(first["publicationPending"])
            self.assertGreater(first["publishRetry"],now)
            seen=[]
            def no_scan(*args):
                self.fail("Publication retry must not read mail")
            second=runner.cycle(now,no_scan,seen.append,DAY_TEST,retry_publication_only=True)
            self.assertEqual(first["sources"],second["sources"])
            self.assertFalse(second["publicationPending"])
            self.assertIsNone(second["publicationError"])
            self.assertEqual(len(seen[0]["entries"]),1)
            self.assertEqual(spool.load(DAY_TEST),seen[0])
    def test_window_cap_shrinks_and_failure_does_not_advance(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner=SourceSync(ObservationSpool(tmp,KEY,"a"*64),CONFIG,START,START+7*DAY)
            windows=[]
            def scan(p,c,w):
                windows.append(w)
                if w[1]-w[0]>DAY:raise SourceWindowLimit("cap")
                return {"schema_version":2,"currency":"INR","entries":[]}
            result=runner.cycle(START+7*DAY,scan,lambda _:self.fail("empty publish"),DAY_TEST)
            self.assertGreater(len(windows),1);through=result["sources"]["gmail"]["through"]
            self.assertGreater(through,START)
            def fail(*_):raise Rejected("unavailable")
            result=runner.cycle(START+7*DAY+300,fail,lambda _:None,DAY_TEST)
            self.assertEqual(result["sources"]["gmail"]["through"],through)
            self.assertGreater(result["sources"]["gmail"]["nextRetry"],START+7*DAY+300)
    def test_gmail_checks_received_time_before_body(self):
        calls=[]
        def fetch(url,token):
            calls.append(url)
            if "/messages/" not in url:
                q=parse_qs(urlsplit(url).query)
                self.assertIn("after:",q["q"][0]);self.assertEqual(q["labelIds"],["Label_42"])
                return {"messages":[{"id":"old"}]}
            return {"id":"old","labelIds":["Label_42"],"internalDate":str((START-2)*1000)}
        self.assertEqual(list(gmail_messages("Label_42","test",fetch,{RULE["sender"]},(START,START+DAY))),[])
        self.assertFalse(any("format=full" in u for u in calls))
if __name__=="__main__":unittest.main()
