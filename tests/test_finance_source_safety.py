"""No-network privacy probes using synthetic notices and credentials only."""
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.finance_message_publisher import (
    collect_diagnosed, checked_rules, checked_destination, request, publish,
    mail_preview_enabled, Rejected
)
from scripts.finance_observation_spool import ObservationSpool
from scripts.finance_source_sync import SourceSync, DAY
from scripts.finance_source_setup import Controller, Store, render, read_private
from scripts.finance_source_enrollment import GrantVault

KEY=bytes(range(32))
DATE=dt.date(2026,11,30)
START=1794000000
SENDER="synthetic-bank@example.test"
RULE={"sender":SENDER,"template":"INR {amount} debited from account {masked_id} on {date}.","direction":"debit","method":"UPI"}
BODY="INR 150.25 debited from account XX9876 on 2026-11-29."
CONFIG={"gmail":{"folder":"Label_42","rules":[RULE]}}
def msg(i,body=BODY,subject="Synthetic payment",sender=SENDER):
    return {"id":"private-provider-event-"+str(i),"sender":sender,"subject":subject,"body":body}

class SourceSafety(unittest.TestCase):
    def test_no_credentials_on_unapproved_destinations(self):
        bad=[
            "https://example.test/gmail/v1/users/me/messages",
            "https://gmail.googleapis.com.evil.test/gmail/v1/users/me/messages",
            "https://gmail.googleapis.com@evil.test/gmail/v1/users/me/messages",
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            "https://gmail.googleapis.com/gmail/v1/users/me/messages/../profile",
            "https://graph.microsoft.com/v1.0/me/drive",
            "https://graph.microsoft.com/v1.0/me/messages/%2e%2e",
            "http://127.0.0.1:5182/api/v1/finance/inbox/publisher/recipient",
        ]
        with patch.dict(os.environ,{"ATLAS_FINANCE_SOURCE_PREVIEW":"synthetic","ATLAS_FINANCE_SOURCE_OAUTH_PREVIEW":"approved-test-account"},clear=True),patch("scripts.finance_message_publisher.urllib.request.build_opener") as opener:
            for url in bad:
                with self.assertRaises(Rejected):request(url,"synthetic-token")
            for url in ["https://example.test/api/v1/finance/inbox/publisher/recipient","http://127.0.0.1:5173/api/v1/auth/me","http://localhost:5173/api/v1/finance/inbox/publisher/recipient?leak=1"]:
                with self.assertRaises(Rejected):request(url,"a"*43,publisher=True)
            with self.assertRaises(Rejected):request("https://gmail.googleapis.com/gmail/v1/users/me/messages","synthetic-token",method="POST",body={})
            opener.assert_not_called()
            checked_destination("https://gmail.googleapis.com/gmail/v1/users/me/messages?labelIds=Label_42","GET",False)
            checked_destination("https://graph.microsoft.com/v1.0/me/mailFolders/abc%2Fdef/messages","GET",False)
            checked_destination("http://127.0.0.1:5173/api/v1/finance/inbox/publisher/snapshot","PUT",True)
        with patch.dict(os.environ,{},clear=True),patch("scripts.finance_message_publisher.urllib.request.build_opener") as opener:
            self.assertFalse(mail_preview_enabled())
            with self.assertRaises(Rejected):request("https://gmail.googleapis.com/gmail/v1/users/me/messages","synthetic-token")
            opener.assert_not_called()

    def test_masked_field_discard_and_aggregate_rejection_counts(self):
        notices=[msg(1),msg(2,BODY+" OTP 123456"),msg(3,BODY.replace("XX9876","123456789012")),
                 msg(4,BODY.replace("XX9876","XX123456")),msg(5,sender="unknown@example.test"),
                 msg(6,BODY.replace("2026-11-29","2026-02-30")),msg(7,BODY+" https://example.test"),
                 msg(8,BODY,subject="Login verification"),msg(9,BODY+" PAN ABCDE1234F")]
        packet,counts=collect_diagnosed({"sms":{"rules":[RULE]}},KEY,{},notices,today=DATE)
        self.assertEqual(len(packet["entries"]),1)
        self.assertEqual(packet["entries"][0]["paise"],15025)
        self.assertEqual(counts["accepted"],1)
        self.assertEqual(counts["security_notice"],3)
        self.assertEqual(counts["template_mismatch"],2)
        self.assertEqual(counts["sender_not_approved"],1)
        self.assertEqual(counts["invalid_value"],1)
        self.assertEqual(counts["unsupported_format"],1)
        clear=json.dumps([packet,counts])
        for marker in ["XX9876","123456789012","XX123456","123456","ABCDE1234F",SENDER,"unknown@example.test","private-provider-event","https://example.test"]:
            self.assertNotIn(marker,clear)
        with self.assertRaises(Rejected):checked_rules([{**RULE,"template":RULE["template"]+" {masked_id}"}])

    def test_metadata_filters_and_no_silent_skip_in_completed_window(self):
        calls=[]
        def fake(url,token):
            calls.append(url)
            if "/messages/" not in url:
                return {"messages":[{"id":"m1"},{"id":"m2"},{"id":"m3"},{"id":"m4"}]}
            i=url.split("/messages/")[1].split("?")[0]
            subject="OTP security" if i=="m3" else "Synthetic payment"
            sender="other@example.test" if i=="m2" else SENDER
            payload={"headers":[{"name":"From","value":sender},{"name":"Subject","value":subject}],"mimeType":"text/html" if i=="m4" else "text/plain","body":{"data":base64.urlsafe_b64encode(BODY.encode()).decode()}}
            return {"id":i,"labelIds":["Label_42"],"payload":payload}
        packet,counts=collect_diagnosed(CONFIG,KEY,{"gmail":"synthetic-token"},fetch=fake,today=DATE)
        self.assertEqual(len(packet["entries"]),1)
        self.assertEqual(sum(counts.values()),4)
        self.assertEqual(counts["sender_not_approved"],1)
        self.assertEqual(counts["security_notice"],1)
        self.assertEqual(counts["unsupported_format"],1)
        self.assertFalse(any(("m2?format=full" in u or "m3?format=full" in u) for u in calls))

    def test_restart_rejection_counts_and_archive_survive_failed_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            spool=ObservationSpool(tmp,KEY,"a"*64)
            runner=SourceSync(spool,CONFIG,START,START+DAY)
            def scan(*_):
                return collect_diagnosed({"sms":{"rules":[RULE]}},KEY,{},[msg(1),msg(2,BODY+" OTP 123456")],today=DATE)
            def failed(_):raise OSError("synthetic disconnect")
            r=runner.cycle(START+DAY,scan,failed,DATE)
            self.assertTrue(r["publicationPending"])
            self.assertEqual(r["sources"]["gmail"]["lastScan"]["security_notice"],1)
            restored=SourceSync(ObservationSpool(tmp,KEY,"a"*64),CONFIG,START,START+DAY+300)
            self.assertEqual(restored.load()["sources"]["gmail"]["lastScan"],r["sources"]["gmail"]["lastScan"])
            sent=[]
            r=restored.cycle(START+DAY+300,scan,sent.append,DATE)
            self.assertFalse(r["publicationPending"])
            self.assertEqual(len(sent[0]["entries"]),1)
            for file in Path(tmp).glob("*.enc"):
                for marker in [b"XX9876",b"123456",SENDER.encode(),BODY.encode(),b"Label_42"]:
                    self.assertNotIn(marker,file.read_bytes())
            with self.assertRaises(Rejected):publish("https://example.test","a"*43,sent[0],fetch=lambda *a,**k:self.fail("credential leaked"),expected_recipient="a"*64)
            with self.assertRaises(Rejected):publish("http://127.0.0.1:5173","a"*43,sent[0],fetch=lambda *a,**k:self.fail("unbound publication"))

    def test_encrypted_boundaries_reject_hardlinks_and_fifos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            spool=ObservationSpool(root,KEY,"a"*64)
            packet,_=collect_diagnosed({"sms":{"rules":[RULE]}},KEY,{},[msg(1)],today=DATE)
            spool.retain_and_publish(packet,lambda _:None,DATE)
            runner=SourceSync(spool,CONFIG,START,START+DAY)
            runner.save(runner.empty())
            vault=GrantVault(root,KEY,"a"*64,"gmail","synthetic-client",CONFIG["gmail"])
            for path,read in [
                (spool.path,lambda:spool.load(DATE)),
                (runner.path,runner.load),
                (vault.path,vault.load),
                (root/"private.enc",lambda:read_private(root/"private.enc",1024)),
            ]:
                if not path.exists():
                    path.write_bytes(b"synthetic")
                    path.chmod(0o600)
                original=path.read_bytes()
                alias=path.with_name(path.name+".alias")
                os.link(path,alias)
                with self.assertRaises(Rejected):read()
                self.assertEqual(alias.read_bytes(),original)
                alias.unlink()
                path.unlink()
                os.mkfifo(path,0o600)
                with self.assertRaises(Rejected):read()
                path.unlink()
                path.write_bytes(original)
                path.chmod(0o600)
            self.assertEqual(len(spool.load(DATE)["entries"]),1)
            self.assertEqual(runner.load()["start"],START)

    def test_merchant_allowlist_projects_category_only(self):
        rule={**RULE,"template":"INR {amount} debited at {merchant} on {date}."}
        notices=[msg(1,"INR 150.25 debited at FLIPKART on 2026-11-29."),
                 msg(2,"INR 150.25 debited at SOME PRIVATE PERSON on 2026-11-29."),
                 msg(3,"INR 150.25 debited at FLIPKART EXTRA on 2026-11-29.")]
        packet,counts=collect_diagnosed({"sms":{"rules":[rule]}},KEY,{},notices,today=DATE)
        self.assertEqual(len(packet["entries"]),1)
        self.assertEqual(packet["entries"][0]["category"],"Shopping")
        self.assertEqual(packet["entries"][0]["kind"],"Unclassified debit")
        self.assertEqual(packet["entries"][0]["status"],"Pending")
        self.assertEqual(counts["template_mismatch"],2)
        self.assertNotIn("FLIPKART",json.dumps(packet))
        self.assertNotIn("SOME PRIVATE PERSON",json.dumps(packet))
        with tempfile.TemporaryDirectory() as tmp:
            spool=ObservationSpool(tmp,KEY,"a"*64)
            spool.retain_and_publish(packet,lambda _:None,DATE)
            self.assertEqual(spool.load(DATE)["entries"][0]["category"],"Shopping")
        for field,value in [("category","Health"),("kind","Unclassified credit"),("status","Confirmed"),("source","Sanitized statement")]:
            from scripts.private_sanitized_source import validate_packet
            bad={**packet,"entries":[{**packet["entries"][0],field:value}]}
            with self.assertRaises(Rejected):validate_packet(bad,DATE)

    def test_offline_default_does_not_authorize_or_resume(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{},clear=True):
            c=Controller(Store(Path(tmp),KEY))
            with self.assertRaises(Rejected):c.authorize("gmail",{})
            with self.assertRaises(Rejected):c.mail_action("gmail","resume")
            self.assertIn(b"Mail access blocked",render(c,"synthetic-csrf"))

if __name__=="__main__":
    unittest.main()
