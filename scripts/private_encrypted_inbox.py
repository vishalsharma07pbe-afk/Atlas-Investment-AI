"""Encrypt validated local payment snapshots using a profile public key only.

RSA-OAEP SHA-256 wraps a fresh AES-256-GCM key, with recipient/domain AAD.
No raw bank input, native decryption key, password, or plaintext output file.
Approved input files must be retained until vault import is complete.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import tempfile
import fcntl

if __package__:
    from .private_sanitized_source import (
        Rejected, SUFFIX, MAX_FILES, MAX_ROWS, MAX_COLLECTION_BYTES, MAX_BYTES,
        merge_rows, private_directory, read_packet, validate_packet,
    )
else:
    from private_sanitized_source import (
        Rejected, SUFFIX, MAX_FILES, MAX_ROWS, MAX_COLLECTION_BYTES, MAX_BYTES,
        merge_rows, private_directory, read_packet, validate_packet,
    )

DOMAIN = "atlas.private.encrypted.payments.v1"
ENCRYPTED_SUFFIX = ".atlas-encrypted-payments.json"


def recipient_key(path):
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
    path = Path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > 1025):
            raise Rejected("Use owner-only recipient key file")
        der = base64.b64decode(stream.read(1026).strip(), validate=True)
    key = load_der_public_key(der)
    if not isinstance(key, RSAPublicKey) or key.key_size != 3072 or key.public_numbers().e != 65537:
        raise Rejected("Unsupported recipient key")
    return key, hashlib.sha256(der).hexdigest()


def encrypt_snapshot(payload, key, recipient):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives import hashes
    if len(payload) > MAX_COLLECTION_BYTES:
        raise Rejected("Snapshot too large")
    content_key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    ciphertext = AESGCM(content_key).encrypt(nonce, payload, (DOMAIN + ":" + recipient).encode())
    wrapped = key.encrypt(content_key, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),
                                                   algorithm=hashes.SHA256(), label=None))
    encode = lambda x: base64.b64encode(x).decode("ascii")
    return json.dumps({"type": DOMAIN, "version": 1, "recipient": recipient,
                       "nonce": encode(nonce), "wrappedKey": encode(wrapped),
                       "ciphertext": encode(ciphertext)}, separators=(",", ":")).encode()


def read_sealed(path, recipient):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > MAX_COLLECTION_BYTES * 2):
            raise Rejected("Unsafe encrypted checkpoint")
        raw = stream.read(MAX_COLLECTION_BYTES * 2 + 1)
    if len(raw) > MAX_COLLECTION_BYTES * 2:
        raise Rejected("Encrypted checkpoint too large")
    value = json.loads(raw)
    if (type(value) is not dict or set(value) != {"type", "version", "recipient", "nonce", "wrappedKey", "ciphertext"}
            or value["type"] != DOMAIN or type(value["version"]) is not int or value["version"] != 1 or value["recipient"] != recipient):
        raise Rejected("Encrypted checkpoint recipient or format mismatch")
    for name, size in (("nonce", 12), ("wrappedKey", 384), ("ciphertext", None)):
        encoded = value[name]
        if type(encoded) is not str:
            raise Rejected("Invalid encrypted checkpoint")
        decoded = base64.b64decode(encoded, validate=True)
        if base64.b64encode(decoded).decode("ascii") != encoded or (size is not None and len(decoded) != size) or (name == "ciphertext" and len(decoded) < 16):
            raise Rejected("Invalid encrypted checkpoint")
    return raw


def write_sealed(path, raw):
    fd, temp = tempfile.mkstemp(prefix=".atlas-encrypted-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        if os.path.lexists(temp):
            os.unlink(temp)


def archive_previous(output, recipient, previous):
    # Only encrypted copies, fixed owner-only filenames and bounded slots.
    # Validate all slots before writing; never overwrite an unrelated file.
    folder = output.parent / (output.name + ".checkpoints")
    folder.mkdir(mode=0o700, exist_ok=True)
    private_directory(folder)
    slots = [folder / ("previous-" + str(n) + ENCRYPTED_SUFFIX) for n in range(1, 4)]
    old = [read_sealed(slot, recipient) if os.path.lexists(slot) else None for slot in slots]
    for slot, raw in zip(reversed(slots), reversed([previous, *old[:2]])):
        if raw is not None:
            write_sealed(slot, raw)


def read_checkpoint_metadata(path, length):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size != length):
            raise Rejected("Unsafe checkpoint metadata")
        raw = stream.read(length + 1)
    if len(raw) != length:
        raise Rejected("Invalid checkpoint metadata")
    return raw


def checkpoint_marker(output, recipient, payload, previous):
    # An owner-only random HMAC key avoids a persisted unkeyed financial
    # content digest. The marker also binds the active encrypted bytes.
    # Neither this key nor the marker decrypts the payment snapshot.
    key_path = output.parent / (output.name + ".checkpoint-key")
    marker_path = output.parent / (output.name + ".checkpoint-marker")
    if os.path.lexists(key_path):
        secret = read_checkpoint_metadata(key_path, 32)
    else:
        if os.path.lexists(marker_path):
            raise Rejected("Checkpoint key missing; retain encrypted output")
        secret = os.urandom(32)
        write_sealed(key_path, secret)

    def marker(sealed):
        return hmac.digest(secret, b"atlas-inbox-checkpoint-v1\x00" + recipient.encode("ascii")
                           + hashlib.sha256(sealed).digest() + payload, "sha256")

    prior_marker = read_checkpoint_metadata(marker_path, 32) if os.path.lexists(marker_path) else None
    same = previous is not None and prior_marker is not None and hmac.compare_digest(prior_marker, marker(previous))
    return same, marker_path, marker


def synchronize_encrypted(source, output, recipient_file):
    source, output, recipient_file = map(Path, (source, output, recipient_file))
    private_directory(source)
    private_directory(output.parent)
    if source.resolve() == output.parent.resolve() or not output.name.endswith(ENCRYPTED_SUFFIX):
        raise Rejected("Use separate encrypted output directory")
    if recipient_file.resolve() == output.resolve():
        raise Rejected("Recipient and output must be separate")
    key, recipient = recipient_key(recipient_file)
    lock = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        paths = sorted(p for p in source.iterdir() if p.name.endswith(SUFFIX))
        if not paths or len(paths) > MAX_FILES:
            raise Rejected("No approved inputs or too many batches")
        rows = []
        for path in paths:
            rows = merge_rows(rows, read_packet(path))
        version = 6 if any("relation" in row for row in rows) else 5 if len(rows) > MAX_ROWS else 4 if any("sourceAlias" in row for row in rows) else 3 if any("incomeCategory" in row for row in rows) else 2
        if version >= 3:
            rows = [{**r, "incomeCategory": r.get("incomeCategory")} for r in rows]
        if version >= 4:
            rows = [{**r, "sourceAlias": r.get("sourceAlias"), "transferAlias": r.get("transferAlias")} for r in rows]
        if version == 6:
            rows = [{**r, "relation": r.get("relation")} for r in rows]
        packet = {"schema_version": version, "currency": "INR", "entries": rows}
        validate_packet(packet)
        payload = json.dumps(packet, separators=(",", ":"), sort_keys=True).encode()
        if len(payload) > (MAX_COLLECTION_BYTES if version in {5, 6} else MAX_BYTES):
            raise Rejected("Output too large")
        previous = read_sealed(output, recipient) if os.path.lexists(output) else None
        same, marker_path, marker = checkpoint_marker(output, recipient, payload, previous)
        if same:
            return False
        sealed = encrypt_snapshot(payload, key, recipient)
        # Preserve the preceding encrypted generation before replacing the
        # active snapshot. A failed archive leaves the active output untouched.
        if previous is not None:
            archive_previous(output, recipient, previous)
        write_sealed(output, sealed)
        write_sealed(marker_path, marker(sealed))
        return True
    finally:
        os.close(lock)
