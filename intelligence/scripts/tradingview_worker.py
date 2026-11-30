"""Opt-in local worker: read ATLAS's canonical public strict-watch snapshot.

No account tokens, shell interpolation, scraping or order operations. The
operator supplies a bounded executable implementing an authorized MCP bridge.
"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler
from zoneinfo import ZoneInfo

from app.tradingview_delivery import Queue, strict_symbols

IST = ZoneInfo("Asia/Kolkata")
LIMIT = 16 * 1024 * 1024

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected local API redirect")

def read_snapshot(port):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with closing(opener.open(f"http://127.0.0.1:{port}/api/v1/intelligence/research/overview", timeout=45)) as response:
        body = response.read(LIMIT + 1)
    if len(body) > LIMIT:
        raise ValueError("Snapshot exceeds bound")
    return json.loads(body)

def current_report(snapshot, instant):
    if not isinstance(snapshot, dict) or snapshot.get("enabled") is not True:
        raise ValueError("Research disabled")
    today = instant.astimezone(IST).date()
    sessions = set()
    for venue in ("NSE", "BSE"):
        sections = [s for s in snapshot.get("sections", []) if s.get("section") == venue and s.get("status") == "READY"]
        if len(sections) != 1:
            raise ValueError("Cross-venue research not ready")
        section = sections[0]
        stamp = datetime.fromisoformat(section["generated_at"])
        if stamp.tzinfo is None or not timedelta(0) <= instant - stamp <= timedelta(hours=24):
            raise ValueError("Research snapshot stale")
        coverage = section["result"]["discovery_coverage"]
        if coverage.get("calendar_status") != "PUBLISHED_SESSION" or coverage.get("calendar_checked_on") != today.isoformat():
            raise ValueError("Calendar not verified today")
        sessions.add(coverage["expected_session"])
    if len(sessions) != 1:
        raise ValueError("Venue sessions disagree")
    session = sessions.pop()
    report = snapshot["steady_momentum"]["strict_suggestions"]
    strict_symbols(report, today, session)
    return report, today, session

def bridge(executable):
    def ensure(watchlist, section, symbol):
        payload = json.dumps({"operation": "ensure_symbol", "watchlist": watchlist,
                              "section": section, "symbol": symbol})
        # Explicit executable, no shell. No inherited output or raw provider errors.
        # Adapter must honor the same rate limit for every remote call internally.
        import tempfile
        with tempfile.TemporaryFile() as output:
            result = subprocess.run([str(executable)], input=payload.encode(), stdout=output,
                                    stderr=subprocess.DEVNULL, timeout=30, check=False)
            output.seek(0)
            raw = output.read(4097)
        if result.returncode or len(raw) > 4096:
            return {"status": "RETRY"}
        reply = json.loads(raw)
        if not isinstance(reply, dict):
            return {"status": "RETRY"}
        # Require exact acknowledgment; do not trust generic success.
        if reply.get("status") == "PRESENT" and any(reply.get(k) != v for k, v in
                (("watchlist", watchlist), ("section", section), ("symbol", symbol))):
            return {"status": "RETRY"}
        return reply
    return ensure

def cycle(queue, adapter, snapshot, instant):
    try:
        report, today, session = current_report(snapshot, instant)
        queue.enqueue(report, today, session)
    except (ValueError, TypeError, KeyError, AttributeError):
        # Do not continue publishing a batch if its current source is absent
        # or changed. Already delivered remote entries are never deleted.
        return "SOURCE_NOT_READY_OR_CHANGED"
    return queue.step(adapter, instant.timestamp(), today, session)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--state", type=Path, default=Path.home()/".atlas"/"tradingview.sqlite3")
    parser.add_argument("--adapter", type=Path, help="Authorized local MCP bridge executable")
    parser.add_argument("--enable-writes", action="store_true")
    parser.add_argument("--loop", action="store_true", help="Run while this process is alive")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid local port")
    os.umask(0o077)
    queue = Queue(args.state)
    if args.status:
        print(json.dumps(queue.status(), indent=2))
        return 0
    adapter = None
    if args.enable_writes:
        if not args.adapter or not args.adapter.is_absolute() or not args.adapter.is_file() or not os.access(args.adapter, os.X_OK):
            parser.error("Writes require an explicit absolute executable adapter path")
        adapter = bridge(args.adapter)
    elif args.adapter:
        parser.error("Adapter requires --enable-writes")
    while True:
        try:
            snapshot = read_snapshot(args.port)
            result = cycle(queue, adapter, snapshot, datetime.now(timezone.utc))
        except (OSError, ValueError, TimeoutError):
            result = "LOCAL_API_OR_STATE_UNAVAILABLE"
        print(result, flush=True)
        if not args.loop:
            return 0
        time.sleep(65)

if __name__ == "__main__":
    sys.exit(main())
