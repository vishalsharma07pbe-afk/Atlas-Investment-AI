"""Strict-mode local adapter for already-sanitized payment exports.

Never point this at raw email, notification, statement or receipt directories.
No networking, credentials, source identifiers, provider scraping or vault access.
The explicit user-owned output is a sanitized file, not an encrypted vault.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from zoneinfo import ZoneInfo

MAX_BYTES = 1_000_000
MAX_ROWS = 1000
MAX_COLLECTION_ROWS = 10000
MAX_COLLECTION_BYTES = 5_000_000
MAX_FILES = 128
SUFFIX = ".atlas-payments.json"
FIELDS = {"id", "date", "paise", "kind", "method", "category", "source", "status", "confidence"}
KINDS = {"Expense", "Income", "Refund", "Cash withdrawal", "Cash deposit", "Opening cash",
         "Opening online", "Opening card debt", "Investment", "Debt payment", "Credit card payment", "Unclassified debit", "Unclassified credit"}
METHODS = {"Cash", "UPI", "Debit card", "Credit card", "Bank", "NEFT", "RTGS", "IMPS", "Net banking", "Cheque", "Wallet payment", "Prepaid card", "Bank auto debit", "Credit card UPI"}
CATEGORIES = {"Food", "Groceries", "Home", "Travel", "Shopping", "Health", "Education", "Bills", "Other", "Transport", "Fitness", "Entertainment", "Subscriptions", "Insurance", "Financial fees", "Taxes", "Gifts", "Donations", "Personal care", "Family support", "Professional", "Pets", "Utilities", "Review"}
INCOME_CATEGORIES = {"Salary", "Bonus", "Business income", "Freelance income", "Interest income", "Dividend income", "Rental income", "Pension income", "Government benefits", "Gift received", "Royalty income", "Other income", "Unclassified income"}
MERCHANT_CATEGORIES = {"Food", "Groceries", "Shopping", "Travel", "Transport"}
SOURCES = {"Sanitized statement", "Sanitized payment notice", "Sanitized SMS notice", "Sanitized receipt", "Sanitized manual export", "Earlier sanitized import"}
STATES = {"Confirmed", "Pending", "Failed"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


class Rejected(ValueError):
    """Deliberately generic, no private values or paths."""


def unique_keys(items):
    out = {}
    for k, v in items:
        if k in out:
            raise Rejected("Duplicate field")
        out[k] = v
    return out


def member(v, choices):
    return type(v) is str and v in choices


def validate_packet(value, today=None):
    today = today or dt.datetime.now(ZoneInfo("Asia/Kolkata")).date()
    if (type(value) is not dict or set(value) != {"schema_version", "currency", "entries"}
            or type(value["schema_version"]) is not int or value["schema_version"] not in {2, 3, 4, 5, 6}
            or value["currency"] != "INR" or type(value["entries"]) is not list
            or len(value["entries"]) > (MAX_COLLECTION_ROWS if value["schema_version"] in {5, 6} else MAX_ROWS)):
        raise Rejected("Unsupported payment packet")
    rows = []
    for e in value["entries"]:
        if type(e) is not dict or set(e) != (FIELDS | ({"incomeCategory"} if value["schema_version"] >= 3 else set()) | ({"sourceAlias", "transferAlias"} if value["schema_version"] >= 4 else set()) | ({"relation"} if value["schema_version"] == 6 else set())):
            raise Rejected("Unexpected payment fields")
        if type(e["id"]) is not str or not UUID.fullmatch(e["id"]):
            raise Rejected("Invalid event ID")
        if type(e["date"]) is not str or not re.fullmatch(r"20\d\d-\d\d-\d\d", e["date"]):
            raise Rejected("Invalid date")
        try:
            date = dt.date.fromisoformat(e["date"])
        except ValueError:
            raise Rejected("Invalid date") from None
        if date > today or type(e["paise"]) is not int or not 0 < e["paise"] <= 100_000_000_000:
            raise Rejected("Invalid amount or date")
        if not all(member(e[k], choices) for k, choices in [
            ("kind", KINDS), ("method", METHODS), ("category", CATEGORIES),
            ("source", SOURCES), ("status", STATES), ("confidence", {"Reported", "User confirmed"})
        ]):
            raise Rejected("Invalid payment enum")
        kind, method = e["kind"], e["method"]
        if e.get("incomeCategory") is not None and (kind != "Income" or not member(e["incomeCategory"], INCOME_CATEGORIES)):
            raise Rejected("Invalid income category")
        merchant_hint = (kind == "Unclassified debit" and e["category"] in MERCHANT_CATEGORIES
                         and e["source"] in {"Sanitized payment notice", "Sanitized SMS notice"}
                         and e["status"] == "Pending" and e["confidence"] == "Reported"
                         and e.get("sourceAlias") is None and e.get("transferAlias") is None
                         and e.get("incomeCategory") is None and e.get("relation") is None)
        if kind not in {"Expense", "Refund"} and e["category"] != "Review" and not merchant_hint:
            raise Rejected("Invalid payment category")
        if kind in {"Cash withdrawal", "Cash deposit", "Opening cash", "Opening online"} and method != "Cash":
            raise Rejected("Invalid wallet movement")
        if kind == "Opening card debt" and method != "Credit card":
            raise Rejected("Invalid card opening")
        if method in {"Credit card", "Credit card UPI"} and kind not in {"Expense", "Refund", "Opening card debt", "Unclassified debit", "Unclassified credit"}:
            raise Rejected("Invalid card movement")
        source_alias, transfer_alias = e.get("sourceAlias"), e.get("transferAlias")
        if source_alias is not None and (type(source_alias) is not str or not UUID.fullmatch(source_alias) or source_alias == e["id"] or kind not in {"Expense", "Income", "Refund", "Unclassified debit", "Unclassified credit"}):
            raise Rejected("Invalid anonymous source")
        if transfer_alias is not None and (source_alias is None or type(transfer_alias) is not str or not UUID.fullmatch(transfer_alias) or transfer_alias in {source_alias, e["id"]} or kind not in {"Expense", "Income", "Unclassified debit", "Unclassified credit"} or e.get("relation") is None and method in {"Credit card", "Credit card UPI"} or e["category"] != "Review" or e.get("incomeCategory") not in {None, "Unclassified income"}):
            raise Rejected("Invalid transfer evidence")
        relation = e.get("relation")
        if relation is not None and (not member(relation, {"Fee transfer", "Returned transfer", "Card repayment", "Split transfer", "Duplicate observation"}) or source_alias is None or transfer_alias is None or kind not in {"Unclassified debit", "Unclassified credit"} or (relation == "Card repayment" and ((method in {"Credit card", "Credit card UPI"}) != (kind == "Unclassified credit"))) or (relation != "Card repayment" and method in {"Credit card", "Credit card UPI"})):
            raise Rejected("Invalid explicit movement relation")
        rows.append(dict(e))
    return rows


def private_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Rejected("Use an owner-only directory")


def read_packet(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > MAX_COLLECTION_BYTES):
            raise Rejected("Use owner-only regular sanitized files")
        content = stream.read(MAX_COLLECTION_BYTES + 1)
    if len(content) > MAX_COLLECTION_BYTES:
        raise Rejected("Input too large")
    try:
        packet = json.loads(content.decode("utf-8"), object_pairs_hook=unique_keys)
        if len(content) > MAX_BYTES and (type(packet) is not dict or packet.get("schema_version") not in {5, 6}):
            raise Rejected("Legacy batch too large")
        return validate_packet(packet)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise Rejected("Invalid sanitized packet") from None


def merge_rows(existing, incoming):
    merged = {}
    for row in [*existing, *incoming]:
        prior = merged.get(row["id"])
        if prior:
            if any(prior[k] != row[k] for k in FIELDS - {"status", "confidence"}) or any(prior.get(k) != row.get(k) for k in ("incomeCategory", "sourceAlias", "transferAlias", "relation")):
                raise Rejected("Conflicting event identity")
            if prior["status"] == row["status"] or row["status"] == "Pending":
                continue
            if prior["status"] != "Pending":
                raise Rejected("Conflicting payment lifecycle")
        merged[row["id"]] = row
        if len(merged) > MAX_COLLECTION_ROWS:
            raise Rejected("Batch limit; archive with explicit user action")
    return sorted(merged.values(), key=lambda r: r["id"])


def synchronize(source, output):
    source, output = Path(source), Path(output)
    private_directory(source)
    private_directory(output.parent)
    if source.resolve() == output.parent.resolve():
        raise Rejected("Source and output directories must be separate")
    if not output.name.endswith(SUFFIX):
        raise Rejected("Use sanitized output extension")
    # Serialize concurrent local workers without persisting any lock payload.
    lock = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prior = read_packet(output) if os.path.lexists(output) else []
        incoming = []
        paths = sorted(p for p in source.iterdir() if p.name.endswith(SUFFIX))
        if len(paths) > MAX_FILES:
            raise Rejected("Too many source batches")
        rows = merge_rows([], prior)
        for path in paths:
            incoming = read_packet(path)
            rows = merge_rows(rows, incoming)
        version = 6 if any("relation" in row for row in rows) else 5 if len(rows) > MAX_ROWS else 4 if any("sourceAlias" in row for row in rows) else 3 if any("incomeCategory" in row for row in rows) else 2
        if version >= 3:
            rows = [{**row, "incomeCategory": row.get("incomeCategory")} for row in rows]
        if version >= 4:
            rows = [{**row, "sourceAlias": row.get("sourceAlias"), "transferAlias": row.get("transferAlias")} for row in rows]
        if version == 6:
            rows = [{**row, "relation": row.get("relation")} for row in rows]
        if rows == prior and os.path.lexists(output):
            return False
        payload = json.dumps({"schema_version": version, "currency": "INR", "entries": rows},
                             separators=(",", ":"), sort_keys=True).encode("utf-8")
        if len(payload) > (MAX_COLLECTION_BYTES if version in {5, 6} else MAX_BYTES):
            raise Rejected("Output too large")
        fd, tmp = tempfile.mkstemp(prefix=".atlas-sanitized-", dir=output.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, output)
            os.fsync(lock)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return True
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--confirm-presanitized", action="store_true")
    args = parser.parse_args()
    if not args.confirm_presanitized or not 30 <= args.interval <= 3600:
        parser.error("Confirm already-sanitized sources and use 30–3600 seconds")
    backoff = args.interval
    last = None
    try:
        while True:
            try:
                synchronize(args.source_dir, args.output)
                state = "Sanitized source checked"
                backoff = args.interval
            except (OSError, Rejected, ValueError, RecursionError):
                state = "Sanitized source stopped or unavailable; previous output retained if validation failed"
                backoff = min(3600, max(args.interval, backoff * 2))
            if state != last:
                print(state, flush=True)
                last = state
            if not args.watch:
                return 0 if state == "Sanitized source checked" else 1
            time.sleep(backoff)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
