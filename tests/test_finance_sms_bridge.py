import datetime as dt
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts.finance_sms_bridge import accept_packet, checked_address, checked_token, publish_cycle
from scripts.finance_observation_spool import ObservationSpool, Rejected
from scripts.finance_message_publisher import collect

KEY = bytes(range(32))
DAY = dt.date(2026, 11, 30)
RULE = {"sender":"TESTBANK", "template":"INR {amount} debited on {date}.", "direction":"debit", "method":"UPI"}
def packet(identity, sms=True):
    value = collect({"sms":{"rules":[RULE]}}, KEY, {}, [{"id":identity,"sender":"TESTBANK","subject":"","body":"INR 150.25 debited on 2026-11-29."}], today=DAY)
    if sms:
        for row in value["entries"]:
            row["source"]="Sanitized SMS notice"
    return value
class SmsBridgeTest(unittest.TestCase):
    def test_durable_ack_replay_and_shared_mail_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool=ObservationSpool(tmp,KEY,"a"*64)
            spool.retain_and_publish(packet("prior-mail-fixture",sms=False),lambda _:None,DAY)
            raw=json.dumps(packet("phone-fixture")).encode()
            ack=accept_packet(spool,raw,DAY)
            self.assertEqual(ack["sha256"],hashlib.sha256(raw).hexdigest())
            self.assertEqual(ack["retained"],1)
            restarted=ObservationSpool(tmp,KEY,"a"*64)
            self.assertEqual(accept_packet(restarted,raw,DAY),ack)
            self.assertEqual(len(restarted.load(DAY)["entries"]),2)
            self.assertEqual({row["source"] for row in restarted.load(DAY)["entries"]},{"Sanitized payment notice","Sanitized SMS notice"})
            with self.assertRaises(Rejected):accept_packet(restarted,json.dumps(packet("wrong-channel",sms=False)).encode(),DAY)
            seen=[]
            prior=publish_cycle(restarted,seen.append,now=100)
            self.assertEqual(len(seen[0]["entries"]),2)
            self.assertEqual(publish_cycle(restarted,seen.append,prior,now=101),prior)
            self.assertEqual(len(seen),1)
            original=Path(tmp,"observations.enc").read_bytes()
            bad=packet("phone-fixture");bad["entries"][0]["body"]="private message"
            with self.assertRaises(Rejected):accept_packet(restarted,json.dumps(bad).encode(),DAY)
            self.assertEqual(Path(tmp,"observations.enc").read_bytes(),original)
            bad=packet("phone-fixture");bad["entries"][0]["paise"]+=1
            with self.assertRaises(Rejected):accept_packet(restarted,json.dumps(bad).encode(),DAY)
            self.assertEqual(Path(tmp,"observations.enc").read_bytes(),original)
            with self.assertRaises(Rejected):accept_packet(restarted,b'{"schema_version":2,"schema_version":2,"currency":"INR","entries":[]}',DAY)
    def test_private_bind_and_capability(self):
        self.assertEqual(checked_address("192.168.1.10"),"192.168.1.10")
        for address in ("0.0.0.0","8.8.8.8","169.254.1.1"):
            with self.assertRaises(Rejected):checked_address(address)
        self.assertEqual(checked_token("a"*43),"a"*43)
        with self.assertRaises(Rejected):checked_token("bad")
if __name__=="__main__":unittest.main()
