import base64
import json
import tempfile
import unittest
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.private_encrypted_inbox import synchronize_encrypted, DOMAIN
from scripts.private_sanitized_source import Rejected


class EncryptedInboxTest(unittest.TestCase):
    def test_encrypts_only_validated_snapshot_and_retains_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            source, out = home / "in", home / "out"
            source.mkdir(mode=0o700)
            out.mkdir(mode=0o700)
            private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
            recipient = home / "public.txt"
            recipient.write_bytes(base64.b64encode(private.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)))
            recipient.chmod(0o600)
            row = {"id":"00000000-0000-4000-8000-000000000001","date":"2025-01-01",
                   "paise":123456,"kind":"Expense","method":"UPI","category":"Food",
                   "source":"Sanitized statement","status":"Confirmed","confidence":"Reported"}
            batch = source / "a.atlas-payments.json"
            packet = {"schema_version":2,"currency":"INR","entries":[row]}
            batch.write_text(json.dumps(packet))
            batch.chmod(0o600)
            target = out / "combined.atlas-encrypted-payments.json"
            self.assertTrue(synchronize_encrypted(source, target, recipient))
            sealed = target.read_bytes()
            self.assertFalse(synchronize_encrypted(source, target, recipient))
            self.assertEqual(target.read_bytes(), sealed)
            self.assertFalse((out / (target.name + ".checkpoints")).exists())
            self.assertNotIn(b"123456", sealed)
            self.assertNotIn(b"Sanitized statement", sealed)
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            e = json.loads(sealed)
            key = private.decrypt(base64.b64decode(e["wrappedKey"]), padding.OAEP(
                mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
            clear = AESGCM(key).decrypt(base64.b64decode(e["nonce"]),
                base64.b64decode(e["ciphertext"]), (DOMAIN+":"+e["recipient"]).encode())
            self.assertEqual(json.loads(clear), packet)
            # Rotate only ciphertext; old generation is decryptable with the
            # same owner key and failed writes never replace the active output.
            for n in range(4):
                batch.write_text(json.dumps({**packet,"entries":[{**row,"paise":123457+n}]}))
                self.assertTrue(synchronize_encrypted(source,target,recipient))
            folder = out / (target.name + ".checkpoints")
            self.assertEqual(len(list(folder.iterdir())),3)
            self.assertEqual(folder.stat().st_mode & 0o777,0o700)
            for file in folder.iterdir():
                self.assertEqual(file.stat().st_mode & 0o777,0o600)
                self.assertNotIn(b"Sanitized statement",file.read_bytes())
            sealed=target.read_bytes()
            before={file.name:file.read_bytes() for file in folder.iterdir()}
            for _ in range(3):
                self.assertFalse(synchronize_encrypted(source,target,recipient))
            self.assertEqual({file.name:file.read_bytes() for file in folder.iterdir()},before)
            self.assertEqual(target.read_bytes(),sealed)
            slot=folder / ("previous-1"+target.name[target.name.index(".atlas-encrypted-payments.json"):])
            slot.write_text("{}")
            batch.write_text(json.dumps({**packet,"entries":[{**row,"paise":200000}]}))
            with self.assertRaises(Rejected):
                synchronize_encrypted(source,target,recipient)
            self.assertEqual(target.read_bytes(),sealed)
            self.assertTrue(batch.exists())
            batch.write_text(json.dumps({**packet,"entries":[{**row,"accountNumber":"forbidden"}]}))
            with self.assertRaises(Rejected):
                synchronize_encrypted(source, target, recipient)
            self.assertEqual(target.read_bytes(), sealed)
