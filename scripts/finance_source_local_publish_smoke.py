#!/usr/bin/env python3
"""Synthetic Mac socket confinement and encrypted publisher integration.

No actual account, credential, SMS, email or external server is used.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from finance_source_local_publish import SANDBOX, publisher_profile, publish_local, worker_python
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

def probe():
    assert sys.platform=="darwin" and SANDBOX.is_file()
    with tempfile.TemporaryDirectory(prefix="atlas-publish-probe-") as tmp:
        root=Path(tmp).resolve()
        source,out,work=(root/n for n in ("input","output","worker"))
        for p in (source,out,work):p.mkdir(mode=0o700)
        with socket.socket() as allowed,socket.socket() as denied:
            allowed.bind(("127.0.0.1",0));allowed.listen(1)
            denied.bind(("127.0.0.1",0));denied.listen(1)
            python=worker_python(sys.executable)
            policy=publisher_profile(python,source,out,work,allowed.getsockname()[1])
            code="""import errno,socket,sys
def attempt(host,port,allowed):
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect((host,port))
    except OSError as e:
        if allowed or e.errno not in (errno.EPERM,errno.EACCES):raise
    else:
        if not allowed:raise RuntimeError("Unexpected network access")
attempt("127.0.0.1",int(sys.argv[1]),True)
attempt("127.0.0.1",int(sys.argv[2]),False)
# Reserved documentation IP. No payload is written, even if denial fails.
attempt("192.0.2.1",int(sys.argv[1]),False)
"""
            proc=subprocess.run([str(SANDBOX),"-p",policy,str(python),"-I","-B","-c",code,
                                str(allowed.getsockname()[1]),str(denied.getsockname()[1])],
                                cwd=work,env={"PATH":"/usr/bin:/bin","HOME":str(work),"TMPDIR":str(work),"LC_ALL":"C"},
                                stdin=subprocess.DEVNULL,capture_output=True,timeout=15)
            if proc.returncode:
                # Only disposable synthetic test output.
                print(proc.stderr.decode(errors="replace")[:2000],file=sys.stderr)
                raise RuntimeError("Mac publication sandbox probe failed")
    print("Mac socket policy: paired TCP allowed; other local and remote TCP denied")

def integration():
    key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    recipient=hashlib.sha256(der).hexdigest()
    token="s"*43
    packet={"schema_version":2,"currency":"INR","entries":[{"id":"00000000-0000-4000-8000-000000000001",
       "date":"2025-01-01","paise":15325,"kind":"Unclassified debit","method":"UPI","category":"Shopping",
       "source":"Sanitized payment notice","status":"Pending","confidence":"Reported"}]}
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,value):
            raw=json.dumps(value).encode();self.send_response(200)
            self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
        def do_GET(self):
            assert self.path=="/api/v1/finance/inbox/publisher/recipient"
            assert self.headers["X-Atlas-Inbox-Publisher"]==token
            self.reply({"revision":1,"publicSpki":base64.b64encode(der).decode(),"recipient":recipient})
        def do_PUT(self):
            assert self.path=="/api/v1/finance/inbox/publisher/snapshot"
            assert self.headers["X-Atlas-Inbox-Publisher"]==token
            raw=self.rfile.read(int(self.headers["Content-Length"]))
            assert b"15325" not in raw and b"Shopping" not in raw
            value=json.loads(raw);assert value["revision"]==1
            e=json.loads(value["envelope"])
            aes=key.decrypt(base64.b64decode(e["wrappedKey"]),padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
            clear=AESGCM(aes).decrypt(base64.b64decode(e["nonce"]),base64.b64decode(e["ciphertext"]),(e["type"]+":"+recipient).encode())
            assert json.loads(clear)==packet
            seen.append(True);self.reply({"revision":2})
    with HTTPServer(("127.0.0.1",8088),Handler) as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:assert publish_local("http://127.0.0.1:8088",token,packet,expected_recipient=recipient)==2
        finally:server.shutdown();thread.join(5)
    assert seen==[True]
    print("Isolated synthetic ciphertext publication passed")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--probe-only",action="store_true")
    args=parser.parse_args()
    probe()
    if not args.probe_only:integration()
