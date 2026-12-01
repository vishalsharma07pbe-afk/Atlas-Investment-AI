"""Encrypted cumulative sanitized observations for the isolated source preview.
A successful publication is not an import acknowledgement. Keep all observations
until an explicit retention/acknowledgement protocol is implemented.
No provider tokens, message IDs, raw bodies or source addresses are stored.
"""
from __future__ import annotations
import contextlib
import datetime as dt
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
try:
    from .private_sanitized_source import validate_packet, Rejected, MERCHANT_CATEGORIES
except ImportError:
    from private_sanitized_source import validate_packet, Rejected, MERCHANT_CATEGORIES

MAX_ROWS = 10000
MAX_BYTES = 5_000_000
AAD = b"atlas.finance.source.spool.v1:"

def _validated(packet, today):
    validate_packet(packet, today)
    if packet["schema_version"] not in (2, 5):
        raise Rejected("Unsupported observation spool schema")
    rows = {}
    for row in packet["entries"]:
        if row["status"] != "Pending" or row["confidence"] != "Reported" or row["kind"] not in ("Unclassified debit", "Unclassified credit") or row["category"] not in (MERCHANT_CATEGORIES | {"Review"}) or row["source"] not in {"Sanitized payment notice", "Sanitized SMS notice"}:
            raise Rejected("Only pending sanitized notice observations may be retained")
        if packet["schema_version"] == 5 and any(row[k] is not None for k in ("incomeCategory", "sourceAlias", "transferAlias")):
            raise Rejected("Unexpected source fields")
        normalized = {**row, "incomeCategory": None, "sourceAlias": None, "transferAlias": None}
        if normalized["id"] in rows and rows[normalized["id"]] != normalized:
            raise Rejected("Conflicting observation identity")
        rows[normalized["id"]] = normalized
    return rows

def merge_packets(old, incoming, today=None):
    rows = _validated(old, today)
    for identity, row in _validated(incoming, today).items():
        if identity in rows and rows[identity] != row:
            raise Rejected("Conflicting observation identity; archive retained")
        rows[identity] = row
    if len(rows) > MAX_ROWS:
        raise Rejected("Encrypted observation capacity reached; archive retained")
    packet = {"schema_version": 5, "currency": "INR", "entries": sorted(rows.values(), key=lambda row: row["id"])}
    validate_packet(packet, today)
    return packet

class ObservationSpool:
    def __init__(self, directory, key, recipient):
        if not isinstance(key, bytes) or len(key) != 32 or not isinstance(recipient, str) or not re.fullmatch(r"[a-f0-9]{64}", recipient):
            raise Rejected("Dedicated spool key and pinned recipient required")
        self.directory = Path(directory)
        self.directory.mkdir(mode=0o700, parents=False, exist_ok=True)
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Rejected("Spool directory must be private and owner-controlled")
        self.path = self.directory / "observations.enc"
        self.aad = AAD + recipient.encode("ascii")
        self.cipher = AESGCM(hmac.digest(key, self.aad, hashlib.sha256))

    @contextlib.contextmanager
    def locked(self):
        fd = os.open(self.directory / "spool.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                raise Rejected("Invalid spool lock")
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def load(self, today=None):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return {"schema_version": 5, "currency": "INR", "entries": []}
        try:
            with os.fdopen(fd, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
                    raise Rejected("Invalid observation archive permissions")
                blob = handle.read(MAX_BYTES + 29)
            if len(blob) < 28 or len(blob) > MAX_BYTES + 28:
                raise Rejected("Invalid encrypted observation archive")
            packet = json.loads(self.cipher.decrypt(blob[:12], blob[12:], self.aad))
            _validated(packet, today)
            return packet
        except Exception:
            raise Rejected("Encrypted observation archive unavailable; do not overwrite") from None

    def save(self, packet, today=None):
        _validated(packet, today)
        clear = json.dumps(packet, separators=(",", ":")).encode()
        if len(clear) > MAX_BYTES:
            raise Rejected("Encrypted observation archive capacity reached")
        nonce = os.urandom(12)
        blob = nonce + self.cipher.encrypt(nonce, clear, self.aad)
        fd, temp = tempfile.mkstemp(prefix=".observations-", dir=self.directory)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(blob)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self.path)
            directory_fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def retain_and_publish(self, incoming, publish, today=None):
        # Serialize retention AND publication. A concurrent older scan may never
        # replace the newer cumulative packet. On network error the archive stays.
        with self.locked():
            packet = merge_packets(self.load(today), incoming, today)
            self.save(packet, today)
            if not packet["entries"]:
                raise Rejected("No approved observations")
            return publish(packet)
