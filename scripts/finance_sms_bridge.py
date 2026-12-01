"""Owner-operated TLS ingress for sanitized mobile payment observations.

Never accepts raw SMS. Shares the existing durable spool and publishes only
cumulative encrypted snapshots. The handset has no ATLAS account credential.
The synthetic/test-device gate is mandatory; no production SMS release.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

try:
    from .finance_observation_spool import ObservationSpool, merge_packets, Rejected
    from .finance_message_publisher import checked_rules, publish
    from .finance_source_local_publish import publish_local
    from .private_sanitized_source import unique_keys, validate_packet
except ImportError:
    from finance_observation_spool import ObservationSpool, merge_packets, Rejected
    from finance_message_publisher import checked_rules, publish
    from finance_source_local_publish import publish_local
    from private_sanitized_source import unique_keys, validate_packet

MAX_PACKET = 512000
NETWORKS = tuple(ipaddress.ip_network(n) for n in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))

def checked_address(address):
    ip = ipaddress.IPv4Address(address)
    if not any(ip in n for n in NETWORKS):
        raise Rejected("Bind only an explicit private IPv4 or loopback address")
    return str(ip)

def checked_token(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise Rejected("Dedicated SMS ingress capability required")
    return token

def accept_packet(spool, payload, today=None):
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_PACKET:
        raise Rejected("Invalid bounded SMS packet")
    try:
        packet = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_keys)
        validate_packet(packet, today)
        if packet["schema_version"] != 2 or not packet["entries"] or any(row["source"] != "Sanitized SMS notice" for row in packet["entries"]):
            raise Rejected("Only nonempty schema-2 sanitized notices accepted")
        with spool.locked():
            merged = merge_packets(spool.load(today), packet, today)
            spool.save(merged, today)
        # The receipt means durable local archive, not final ledger confirmation.
        return {"sha256": hashlib.sha256(payload).hexdigest(), "retained": len(packet["entries"])}
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise Rejected("Sanitized packet rejected; existing archive retained") from None

class IngressServer(HTTPServer):
    allow_reuse_address = False
    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr
    def handle_error(self, request, client_address):
        pass

def handler_for(spool, token):
    expected = "Bearer " + checked_token(token)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass
        def send_json(self, status, value):
            body = json.dumps(value, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True
        def do_POST(self):
            try:
                if self.path != "/v1/sms/observations":
                    self.send_json(404, {"status": "rejected"}); return
                auth = self.headers.get_all("Authorization", [])
                if len(auth) != 1 or not hmac.compare_digest(auth[0], expected):
                    self.send_json(401, {"status": "rejected"}); return
                length = self.headers.get_all("Content-Length", [])
                if (len(length) != 1 or not re.fullmatch(r"[0-9]{1,6}", length[0])
                        or not 0 < int(length[0]) <= MAX_PACKET
                        or self.headers.get("Transfer-Encoding") is not None
                        or self.headers.get("Content-Type") != "application/json"):
                    self.send_json(400, {"status": "rejected"}); return
                raw = self.rfile.read(int(length[0]))
                if len(raw) != int(length[0]):
                    raise Rejected("Incomplete packet")
                receipt = accept_packet(spool, raw)
                self.send_json(200, receipt)
            except (Rejected, ValueError, OSError):
                try:
                    self.send_json(400, {"status": "rejected"})
                except OSError:
                    pass
        def do_GET(self):
            self.send_json(405, {"status": "rejected"})
    return Handler

def publish_cycle(spool, send, previous=None, now=None):
    now = time.time() if now is None else now
    with spool.locked():
        packet = spool.load()
        if not packet["entries"]:
            return previous
        digest = hashlib.sha256(json.dumps(packet, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if previous and previous[0] == digest and now - previous[1] < 86400:
            return previous
        send(packet)
        return (digest, now)

def pair_file(path, address, port, cert, token, event_key, rules, start):
    import datetime as dt
    if type(port) is not int or not 1 <= port <= 65535 or len(event_key) != 32:
        raise Rejected("Invalid pairing configuration")
    checked_rules(rules)
    start_date = dt.date.fromisoformat(start)
    from zoneinfo import ZoneInfo
    today = dt.datetime.now(ZoneInfo("Asia/Kolkata")).date()
    if start_date > today or (today - start_date).days > 366:
        raise Rejected("Choose a backfill start within the previous year")
    fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(cert).read_text(encoding="ascii"))).hexdigest()
    config = {"version": 1, "mode": "approved-test-device",
              "endpoint": f"https://{checked_address(address)}:{port}/v1/sms/observations",
              "certificateSha256": fingerprint, "token": checked_token(token),
              "eventKey": base64.b64encode(event_key).decode(), "startDate": start,
              "rules": rules}
    # Never print pairing credentials or overwrite an existing pairing file.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(config, handle, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["pair", "serve"])
    parser.add_argument("--bind", required=True)
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--tls-key")
    parser.add_argument("--pair-file")
    parser.add_argument("--start")
    args = parser.parse_args()
    stop = threading.Event()
    try:
        if os.environ.get("ATLAS_FINANCE_SOURCE_PREVIEW") != "synthetic" or os.environ.get("ATLAS_SMS_BRIDGE_PREVIEW") != "approved-test-device":
            raise Rejected("Explicit test-device mode required")
        address = checked_address(args.bind)
        if not 1 <= args.port <= 65535:
            raise Rejected("Invalid port")
        token = checked_token(os.environ["ATLAS_SMS_BRIDGE_TOKEN"])
        if args.action == "pair":
            config = json.loads(Path(os.environ["ATLAS_FINANCE_SOURCE_CONFIG"]).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
            pair_file(args.pair_file, address, args.port, args.cert, token,
                      base64.b64decode(os.environ["ATLAS_SMS_EVENT_KEY"], validate=True),
                      config["sms"]["rules"], args.start)
            print("Private test-device pairing file created; transfer securely, then delete")
            return 0
        recipient = os.environ["ATLAS_FINANCE_RECIPIENT_HASH"]
        spool = ObservationSpool(os.environ["ATLAS_FINANCE_SPOOL_DIR"],
                                 base64.b64decode(os.environ["ATLAS_FINANCE_SPOOL_KEY"], validate=True), recipient)
        def send(packet):
            return publish_local(os.environ["ATLAS_FINANCE_ORIGIN"], os.environ["ATLAS_FINANCE_PUBLISHER_TOKEN"], packet, expected_recipient=recipient)
        def worker():
            prior = None
            delay = 30
            while not stop.is_set():
                try:
                    prior = publish_cycle(spool, send, prior)
                    delay = 30
                except Exception:
                    delay = min(900, delay * 2)
                stop.wait(delay)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.tls_key)
        # Wrap each accepted socket after assigning a deadline; no plaintext listener.
        class TLSIngress(IngressServer):
            def get_request(self):
                sock, addr = super().get_request()
                try:
                    return context.wrap_socket(sock, server_side=True), addr
                except Exception:
                    sock.close()
                    raise
        with TLSIngress((address, args.port), handler_for(spool, token)) as server:
            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
            print("Local TLS test-device ingress enabled", flush=True)
            try:
                server.serve_forever(poll_interval=0.5)
            finally:
                stop.set()
                thread.join(timeout=25)
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("SMS bridge rejected or unavailable; no credentials displayed", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
