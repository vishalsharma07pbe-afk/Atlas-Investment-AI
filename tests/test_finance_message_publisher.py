import base64
import datetime as dt
import hashlib
import json
import unittest

from scripts.finance_message_publisher import (
    checked_rules, collect, extract, gmail_messages, outlook_messages, publish, Rejected,
)

DAY = dt.date(2026, 11, 30)
KEY = bytes(range(32))
RULE = {"sender": "test@example.test", "template": "INR {amount} debited on {date}.", "direction": "debit", "method": "UPI"}
MESSAGE = {"id": "synthetic-event", "sender": RULE["sender"], "subject": "Test payment", "body": "INR 150.25 debited on 2026-11-29."}

class FinanceMessagePublisherTest(unittest.TestCase):
    def test_projection_contains_only_pending_financial_fields(self):
        row = extract("gmail", MESSAGE, checked_rules([RULE]), KEY, DAY)
        self.assertEqual(row["paise"], 15025)
        self.assertEqual(row["status"], "Pending")
        self.assertEqual(row["kind"], "Unclassified debit")
        self.assertEqual(row, extract("gmail", MESSAGE, checked_rules([RULE]), KEY, DAY))
        self.assertNotEqual(row["id"], extract("sms", MESSAGE, checked_rules([RULE]), KEY, DAY)["id"])
        for value in (MESSAGE["id"], MESSAGE["sender"], MESSAGE["body"], MESSAGE["subject"]):
            self.assertNotIn(value, json.dumps(row))

    def test_security_and_ambiguity_fail_closed(self):
        for override in [
            {"body": MESSAGE["body"] + " OTP 123456"},
            {"subject": "Login verification"},
            {"body": MESSAGE["body"] + " Account 123456789"},
            {"body": "INR 150.25 debited on 2026-12-01."},
            {"body": "INR 150.25 debited on 2026-02-30."},
            {"sender": "other@example.test"},
            {"body": "INR 0.00 debited on 2026-11-29."},
        ]:
            self.assertIsNone(extract("gmail", {**MESSAGE, **override}, checked_rules([RULE]), KEY, DAY))
        self.assertIsNone(extract("gmail", MESSAGE, checked_rules([RULE, RULE]), KEY, DAY))
        with self.assertRaises(Rejected):
            checked_rules([{**RULE, "template": "PAN ABCDE1234F {amount} on {date}"}])

    def test_gmail_only_selected_label_and_no_attachment(self):
        requests = []
        def fake(url, token):
            requests.append(url)
            if "/messages/" not in url:
                return {"messages": [{"id": "m1"}, {"id": "m2"}, {"id":"m3"}]}
            identity = url.split("/messages/")[1].split("?")[0]
            return {"id": identity, "labelIds": ["Label_42"], "payload": {
                "mimeType": "text/plain" if identity == "m1" else "multipart/mixed",
                "headers": [{"name": "From", "value": "Synthetic <test@example.test>" if identity != "m3" else "Other <other@example.test>"}, {"name": "Subject", "value": "Test payment"}],
                "body": {"data": base64.urlsafe_b64encode(MESSAGE["body"].encode()).decode()},
            }}
        packet = collect({"gmail": {"folder": "Label_42", "rules": [RULE]}}, KEY, {"gmail": "test"}, fetch=fake, today=DAY)
        self.assertEqual(len(packet["entries"]), 1)
        self.assertIn("labelIds=Label_42", requests[0])
        self.assertFalse(any("/messages/m3?format=full" in url for url in requests))
        with self.assertRaises(Rejected):
            list(gmail_messages("INBOX", "test", fake))

    def test_outlook_rejects_redirected_pagination(self):
        folder = "abcdefghijklmnopqrstuv"
        def fake(url, token, **kwargs):
            return {"value": [], "@odata.nextLink": "https://example.test/steal"}
        with self.assertRaises(Rejected):
            list(outlook_messages(folder, "test", fake))

    def test_outlook_pagination_cannot_expand_scope_or_read_bodies(self):
        from urllib.parse import urlsplit, parse_qs, urlencode, urlunsplit
        folder = "abcdefghijklmnopqrstuv"
        def check(change, accepted):
            calls=[]
            def fake(url, token, **kwargs):
                calls.append(url)
                if len(calls)>1:
                    return {"value":[]}
                parsed=urlsplit(url)
                query=parse_qs(parsed.query)
                query["$skiptoken"]=["synthetic-cursor"]
                change(query)
                return {"value":[], "@odata.nextLink":urlunsplit(parsed._replace(query=urlencode(query,doseq=True)))}
            if accepted:
                self.assertEqual(list(outlook_messages(folder,"test",fake,received_range=(1794000000,1794086400))),[])
                self.assertEqual(len(calls),2)
            else:
                with self.assertRaises(Rejected):
                    list(outlook_messages(folder,"test",fake,received_range=(1794000000,1794086400)))
                self.assertEqual(len(calls),1)
        check(lambda q:None,True)
        check(lambda q:q.update({"$select":["id,body"]}),False)
        check(lambda q:q.pop("$filter"),False)
        check(lambda q:q.update({"$top":["999"]}),False)
        check(lambda q:q.update({"$expand":["attachments"]}),False)
        check(lambda q:q.update({"$skiptoken":["one","two"]}),False)

    def test_sms_is_explicit_and_duplicate_event_is_idempotent(self):
        packet = collect({"sms": {"rules": [RULE]}}, KEY, {}, [MESSAGE, MESSAGE], today=DAY)
        self.assertEqual(len(packet["entries"]), 1)
        changed = {**MESSAGE, "body": "INR 151 debited on 2026-11-29."}
        with self.assertRaises(Rejected):
            collect({"sms": {"rules": [RULE]}}, KEY, {}, [MESSAGE, changed], today=DAY)

    def test_publish_ciphertext_and_only_publisher_scope(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        der = private.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        hash_value = hashlib.sha256(der).hexdigest()
        seen = []
        def fake(url, token, **kwargs):
            self.assertTrue(kwargs["publisher"])
            self.assertEqual(token, "a" * 43)
            seen.append(url)
            if url.endswith("/recipient"):
                return {"revision": 4, "publicSpki": base64.b64encode(der).decode(), "recipient": hash_value}
            self.assertEqual(kwargs["method"], "PUT")
            self.assertEqual(kwargs["body"]["revision"], 4)
            raw = json.loads(kwargs["body"]["envelope"])
            self.assertEqual(raw["recipient"], hash_value)
            self.assertEqual(set(raw), {"type", "version", "recipient", "nonce", "wrappedKey", "ciphertext"})
            self.assertNotIn(MESSAGE["body"], json.dumps(kwargs))
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            content_key = private.decrypt(base64.b64decode(raw["wrappedKey"]), padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
            clear = AESGCM(content_key).decrypt(base64.b64decode(raw["nonce"]), base64.b64decode(raw["ciphertext"]), (raw["type"] + ":" + hash_value).encode())
            self.assertEqual(json.loads(clear), packet)
            return {"revision": 5}
        packet = collect({"sms": {"rules": [RULE]}}, KEY, {}, [MESSAGE], today=DAY)
        self.assertEqual(publish("http://127.0.0.1:5173", "a"*43, packet, fake, expected_recipient=hash_value), 5)
        self.assertEqual(len(seen), 2)
        with self.assertRaises(Rejected):
            publish("http://atlas.example.test", "a"*43, packet, fake)

if __name__ == "__main__":
    unittest.main()
