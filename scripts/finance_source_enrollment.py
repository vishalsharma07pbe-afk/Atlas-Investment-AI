"""Explicit owner-run desktop test-account enrollment and encrypted grant store.
This module is not an ATLAS web endpoint. Keep the dedicated key in an OS
secret store; inject it only into this isolated process. No provider tokens
or callback contents are printed, logged, or written into the core ledger.
"""
from __future__ import annotations
import argparse
import base64
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
try:
    from .finance_source_oauth import Enrollment, PROVIDERS, token_text, _scope, refresh_grant, revoke_google, Rejected
    from .finance_message_publisher import checked_rules, exact
except ImportError:
    from finance_source_oauth import Enrollment, PROVIDERS, token_text, _scope, refresh_grant, revoke_google, Rejected
    from finance_message_publisher import checked_rules, exact

MAX_GRANT=24000
def source_scope(provider, config):
    if provider not in PROVIDERS:
        raise Rejected("Unsupported source")
    r=exact(config,{"folder","rules"})
    folder=r["folder"]
    pattern=r"Label_[A-Za-z0-9_-]{1,100}" if provider=="gmail" else r"[A-Za-z0-9_+=/-]{20,512}"
    if not isinstance(folder,str) or not re.fullmatch(pattern,folder):
        raise Rejected("Choose a dedicated source label or folder")
    checked_rules(r["rules"])
    return hashlib.sha256(json.dumps(r,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()

def checked_stored(provider, grant):
    exact(grant,{"provider","scope","access_token","refresh_token","expires_at"})
    if grant["provider"]!=provider or type(grant["expires_at"]) is not int or grant["expires_at"]<0:
        raise Rejected("Invalid stored grant")
    _scope(provider,grant["scope"]);token_text(grant["access_token"]);token_text(grant["refresh_token"])
    return grant

class GrantVault:
    def __init__(self,directory,key,recipient,provider,client_id,config):
        if not isinstance(key,bytes) or len(key)!=32 or not isinstance(recipient,str) or not re.fullmatch(r"[a-f0-9]{64}",recipient):
            raise Rejected("Dedicated grant encryption key and pinned recipient required")
        self.provider=provider
        self.client_id=token_text(client_id)
        scope=source_scope(provider,config)
        self.directory=Path(directory)
        self.directory.mkdir(mode=0o700,parents=False,exist_ok=True)
        info=self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise Rejected("Private owner-controlled grant directory required")
        self.path=self.directory/(provider+".grant.enc")
        self.aad=("atlas.finance.oauth.v1:"+recipient+":"+provider+":"+hashlib.sha256(self.client_id.encode()).hexdigest()+":"+scope).encode("ascii")
        self.cipher=AESGCM(hmac.digest(key,self.aad,"sha256"))
    @contextlib.contextmanager
    def locked(self):
        fd=os.open(self.directory/(self.provider+".lock"),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink != 1:
                raise Rejected("Invalid grant lock")
            fcntl.flock(fd,fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)
    def load(self):
        try:
            fd=os.open(self.path,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        try:
            with os.fdopen(fd,"rb") as f:
                info=os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink != 1:
                    raise Rejected("Invalid grant permissions")
                data=f.read(MAX_GRANT+29)
            if len(data)<28 or len(data)>MAX_GRANT+28:
                raise Rejected("Invalid grant size")
            return checked_stored(self.provider,json.loads(self.cipher.decrypt(data[:12],data[12:],self.aad)))
        except Exception:
            raise Rejected("Grant is unavailable or bound to a different owner, client or selected source") from None
    def save(self,grant):
        clear=json.dumps(checked_stored(self.provider,grant),separators=(",",":")).encode()
        if len(clear)>MAX_GRANT:
            raise Rejected("Grant size exceeds bound")
        nonce=os.urandom(12);data=nonce+self.cipher.encrypt(nonce,clear,self.aad)
        fd,tmp=tempfile.mkstemp(prefix=".grant-",dir=self.directory)
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path);self.sync()
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    def sync(self):
        fd=os.open(self.directory,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    def token(self,*,client_secret=None,transport=None,wall=None):
        now=int(time.time() if wall is None else wall)
        with self.locked():
            grant=self.load()
            if grant is None:
                raise Rejected("Owner authorization required")
            if grant["expires_at"]<=now+120:
                grant=refresh_grant(grant,self.client_id,client_secret=client_secret,transport=transport,wall=now)
                self.save(grant)
            return grant["access_token"]
    def disconnect(self,*,remote=False,transport=None):
        with self.locked():
            grant=self.load()
            if grant is None:
                return "Not connected"
            if remote:
                revoke_google(grant,transport)
            self.path.unlink();self.sync()
            return "Provider grant revoked and local credential deleted" if remote else "Local grant deleted; remove provider consent separately"

class LoopbackServer(HTTPServer):
    allow_reuse_address=False
    def get_request(self):
        sock,address=super().get_request()
        sock.settimeout(2)
        return sock,address
    def handle_error(self,request,client_address):
        # No exception traceback or callback query in logs.
        pass

def enroll_loopback(vault,*,port=0,client_secret=None,browser=webbrowser.open,transport=None,timeout=300):
    if type(port) is not int or not 0<=port<=65535 or not 1<=timeout<=300:
        raise Rejected("Invalid callback configuration")
    with vault.locked():
        if vault.load() is not None:
            raise Rejected("Disconnect existing grant before replacing it")
        callback=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass
            def reply(self,status):
                body=b"Authorization response received. Return to ATLAS source setup." if status==200 else b"Invalid authorization callback."
                self.send_response(status)
                self.send_header("Content-Type","text/plain; charset=utf-8")
                self.send_header("Cache-Control","no-store")
                self.send_header("Referrer-Policy","no-referrer")
                self.send_header("Content-Security-Policy","default-src 'none'; frame-ancestors 'none'")
                self.send_header("Connection","close")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_GET(self):
                try:
                    path=urllib.parse.urlsplit(self.path)
                    query=urllib.parse.parse_qs(path.query,strict_parsing=True,max_num_fields=12)
                    if self.headers.get("Host")!=host or path.scheme or path.netloc or path.path!="/atlas-finance-oauth" or path.fragment or len(self.path)>16384 or any(len(v)!=1 for v in query.values()) or not hmac.compare_digest(query.get("state",[""])[0],session.state):
                        self.reply(400);return
                    if callback:
                        self.reply(400);return
                    callback.append("http://"+host+self.path)
                    self.reply(200)
                except (ValueError,OSError):
                    return
        with LoopbackServer(("127.0.0.1",port),Handler) as server:
            server.timeout=0.5
            host="127.0.0.1:"+str(server.server_port)
            session=Enrollment.begin(vault.provider,vault.client_id,"http://"+host+"/atlas-finance-oauth")
            if not browser(session.url()):
                raise Rejected("Could not open the owner consent browser")
            deadline=time.monotonic()+timeout
            while not callback and time.monotonic()<deadline:
                server.handle_request()
            if not callback:
                raise Rejected("Owner consent expired")
            grant=session.exchange(callback[0],client_secret=client_secret,transport=transport)
            vault.save(grant)

def configured_vault(provider,config):
    if os.environ.get("ATLAS_FINANCE_SOURCE_OAUTH_PREVIEW")!="approved-test-account":
        raise Rejected("Explicit test-account authorization mode required")
    prefix="ATLAS_GMAIL" if provider=="gmail" else "ATLAS_OUTLOOK"
    return GrantVault(os.environ["ATLAS_FINANCE_OAUTH_DIR"],base64.b64decode(os.environ["ATLAS_FINANCE_OAUTH_KEY"],validate=True),os.environ["ATLAS_FINANCE_RECIPIENT_HASH"],provider,os.environ[prefix+"_CLIENT_ID"],config),os.environ.get(prefix+"_CLIENT_SECRET")

def source_token(provider,config):
    vault,secret=configured_vault(provider,config)
    return vault.token(client_secret=secret)

def main():
    parser=argparse.ArgumentParser(description="ATLAS isolated test-account source authorization")
    parser.add_argument("action",choices=["authorize","status","disconnect","revoke-google"])
    parser.add_argument("provider",choices=sorted(PROVIDERS))
    parser.add_argument("--port",type=int,default=0)
    parser.add_argument("--confirm-read-only-test-account",action="store_true")
    args=parser.parse_args()
    try:
        cfg=json.loads(Path(os.environ["ATLAS_FINANCE_SOURCE_CONFIG"]).read_text(encoding="utf-8"))
        vault,secret=configured_vault(args.provider,cfg[args.provider])
        if args.action=="authorize":
            if not args.confirm_read_only_test_account:
                raise Rejected("Explicit consent required")
            enroll_loopback(vault,port=args.port,client_secret=secret)
            print("Read-only test-account grant saved locally. Mail selection remains application-scoped.")
        elif args.action=="status":
            with vault.locked():
                grant=vault.load()
                print("Not connected" if grant is None else "Grant stored; access token expired or near refresh" if grant["expires_at"]<=time.time()+120 else "Grant stored; access token within lifetime")
        else:
            print(vault.disconnect(remote=args.action=="revoke-google"))
        return 0
    except Exception:
        print("Source authorization operation rejected; no credentials displayed",file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
