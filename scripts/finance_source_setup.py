"""Opt-in macOS setup console for ATLAS's existing isolated source engines.

The financial dashboard remains in ATLAS. This independent loopback consent
window handles client registrations and device pairing, not financial analytics.
Only synthetic/approved test accounts and devices are permitted. No raw messages
are sent to this console or the core application; provider grants and source
rules are encrypted under a dedicated owner Keychain key.
"""
from __future__ import annotations
import argparse
import fcntl
import base64
import datetime as dt
import hashlib
import hmac
import html
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from zoneinfo import ZoneInfo
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509.oid import NameOID
try:
    from .finance_message_publisher import checked_rules, collect_diagnosed, exact, publish, request, Rejected, mail_preview_enabled
    from .finance_source_local_publish import publish_local
    from .finance_observation_spool import ObservationSpool
    from .finance_source_enrollment import GrantVault, enroll_loopback, source_scope
    from .finance_source_sync import SourceSync
    from .finance_source_oauth import token_text
    from .finance_sms_bridge import IngressServer, checked_address, handler_for, pair_file, publish_cycle
    from .private_sanitized_source import unique_keys
except ImportError:
    from finance_message_publisher import checked_rules, collect_diagnosed, exact, publish, request, Rejected, mail_preview_enabled
    from finance_source_local_publish import publish_local
    from finance_observation_spool import ObservationSpool
    from finance_source_enrollment import GrantVault, enroll_loopback, source_scope
    from finance_source_sync import SourceSync
    from finance_source_oauth import token_text
    from finance_sms_bridge import IngressServer, checked_address, handler_for, pair_file, publish_cycle
    from private_sanitized_source import unique_keys

PORT = 5182
ORIGINS = {"http://127.0.0.1:5173","http://localhost:5173","http://127.0.0.1:8088","http://localhost:8088"}
MAX_FORM = 128000
AAD = b"atlas.source.setup.preview.v1"
PROVIDERS = ("gmail","outlook")
INDIA = ZoneInfo("Asia/Kolkata")

def private_dir(p):
    p=Path(p);p.mkdir(mode=0o700,exist_ok=True,parents=True)
    info=p.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
        raise Rejected("Use a private owner directory")
    return p

def write_private(path,data):
    fd,tmp=tempfile.mkstemp(prefix=".atlas-source-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def read_private(path,limit):
    fd=os.open(path,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink != 1:raise Rejected("Unsafe source file")
        data=f.read(limit+1)
    if len(data)>limit:raise Rejected("Source file limit")
    return data

def keychain_key(root):
    if sys.platform!="darwin":raise Rejected("Local Keychain setup is macOS-only")
    helper=root/"atlas-source-keychain"
    source=Path(__file__).resolve().parents[1]/"native"/"macos"/"FinanceSourceKeychain.swift"
    if not helper.exists():
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            built=Path(tmp)/"keychain-helper"
            subprocess.run(["/usr/bin/xcrun","swiftc",str(source),"-o",str(built)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=120)
            built.chmod(0o700);os.replace(built,helper)
    info=helper.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink != 1:raise Rejected("Unsafe Keychain helper")
    account=hashlib.sha256(str(root.resolve()).encode()).hexdigest()
    def run(action):
        return subprocess.run([str(helper),action,account],capture_output=True,timeout=90,check=False)
    value=run("get")
    if value.returncode:
        if (root/"setup.enc").exists():raise Rejected("Existing encrypted setup has no available Keychain key")
        value=run("create")
    if value.returncode:raise Rejected("Keychain authorization unavailable")
    key=base64.b64decode(value.stdout,validate=True)
    if len(key)!=32:raise Rejected("Invalid Keychain key")
    return key

def publisher_expiry(value):
    # Java Instant.toString() emits up to nine fractional digits. Python
    # 3.9/3.10 fromisoformat only supports three or six; normalize to
    # microseconds before parsing, without extending the credential lifetime.
    if not isinstance(value,str):
        raise Rejected("Invalid publisher expiry")
    match=re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2})",value)
    if not match:
        raise Rejected("Invalid publisher expiry")
    base,fraction,zone=match.groups()
    if zone!="Z" and (int(zone[1:3])>23 or int(zone[4:6])>59):
        raise Rejected("Invalid publisher expiry")
    try:
        return dt.datetime.fromisoformat(base+"."+((fraction or "").ljust(6,"0")[:6])+("+00:00" if zone=="Z" else zone))
    except ValueError:
        raise Rejected("Invalid publisher expiry") from None

def validate_pair(raw,now=None,verify=False,fetch=request):
    x=exact(raw,{"version","origin","recipient","token","expiresAt"})
    if type(x["version"]) is not int or x["version"]!=1 or not isinstance(x["origin"],str) or x["origin"] not in ORIGINS or not isinstance(x["recipient"],str) or not re.fullmatch(r"[a-f0-9]{64}",x["recipient"]) or not isinstance(x["token"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",x["token"]):raise Rejected("Invalid local setup package")
    expiry=publisher_expiry(x["expiresAt"])
    if verify:
        now=now or dt.datetime.now(dt.timezone.utc)
        if expiry<=now or expiry>now+dt.timedelta(days=31):raise Rejected("Expired or invalid publisher credential")
        p=exact(fetch(x["origin"]+"/api/v1/finance/inbox/publisher/recipient",x["token"],publisher=True),{"revision","publicSpki","recipient"})
        der=base64.b64decode(p["publicSpki"],validate=True);key=serialization.load_der_public_key(der)
        if type(p["revision"]) is not int or p["revision"]<1 or not isinstance(key,rsa.RSAPublicKey) or key.key_size!=3072 or key.public_numbers().e!=65537 or p["recipient"]!=x["recipient"] or hashlib.sha256(der).hexdigest()!=x["recipient"]:raise Rejected("Local recipient verification failed")
    return x

def today():return dt.datetime.now(INDIA).date()

def start_day(value,fresh=False):
    d=dt.date.fromisoformat(value)
    if d>today() or d<dt.date(2000,1,1) or (fresh and (today()-d).days>366):raise Rejected("Invalid start date; new selections must be within the previous year")
    return value

def mail_settings(provider,x):
    exact(x,{"client","secret","folder","rules","start","port","enabled"})
    token_text(x["client"])
    if x["secret"] is not None:token_text(x["secret"])
    if provider=="outlook" and x["secret"] is not None:raise Rejected("Use a Microsoft public desktop client")
    if type(x["port"]) is not int or not 0<=x["port"]<=65535 or type(x["enabled"]) is not bool:raise Rejected("Invalid source settings")
    source_scope(provider,{"folder":x["folder"],"rules":x["rules"]});start_day(x["start"])
    return x

def sms_settings(x):
    exact(x,{"address","port","rules","start","token","enabled"})
    ip=ipaddress.IPv4Address(checked_address(x["address"]))
    if ip.is_loopback or type(x["port"]) is not int or not 1024<=x["port"]<=65535 or x["port"]==PORT or type(x["enabled"]) is not bool or not isinstance(x["token"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",x["token"]):raise Rejected("Use a private LAN address and dedicated port")
    checked_rules(x["rules"]);start_day(x["start"])
    for rule in x["rules"]:
        sender=rule["sender"]
        if not re.fullmatch(r"[A-Za-z0-9-]{2,32}",sender) or not (re.search(r"[A-Za-z]",sender) or re.fullmatch(r"[0-9]{3,8}",sender)):raise Rejected("Use approved SMS sender codes only")
    return x

class Store:
    def __init__(self,root,key):
        self.root=private_dir(root);self.path=self.root/"setup.enc"
        if len(key)!=32:raise Rejected("Invalid setup key")
        self.key=key;self.cipher=AESGCM(hmac.digest(key,AAD,"sha256"))
    def derive(self,label,recipient):return hmac.digest(self.key,(label+":"+recipient).encode(),"sha256")
    def load(self):
        try:raw=read_private(self.path,1_000_000)
        except FileNotFoundError:return {"version":1,"pairing":None,"mail":{},"sms":None}
        if len(raw)<28:raise Rejected("Invalid setup")
        x=json.loads(self.cipher.decrypt(raw[:12],raw[12:],AAD),object_pairs_hook=unique_keys)
        self.check(x);return x
    def check(self,x):
        exact(x,{"version","pairing","mail","sms"})
        if x["version"]!=1 or type(x["mail"]) is not dict or set(x["mail"])-set(PROVIDERS):raise Rejected("Invalid setup state")
        if x["pairing"] is not None:validate_pair(x["pairing"])
        elif x["mail"] or x["sms"] is not None:raise Rejected("Missing recipient binding")
        for p,c in x["mail"].items():mail_settings(p,c)
        if x["sms"] is not None:sms_settings(x["sms"])
    def save(self,x):
        self.check(x);clear=json.dumps(x,separators=(",",":")).encode()
        if len(clear)>900000:raise Rejected("Setup size limit")
        nonce=os.urandom(12);write_private(self.path,nonce+self.cipher.encrypt(nonce,clear,AAD))

def certificate(root,address):
    cert=root/"sms-cert.pem";key=root/"sms-key.pem"
    if cert.exists() or key.exists():
        c=x509.load_pem_x509_certificate(read_private(cert,20000))
        existing=serialization.load_pem_private_key(read_private(key,20000),password=None)
        if c.public_key().public_numbers()!=existing.public_key().public_numbers() or c.not_valid_after_utc<=dt.datetime.now(dt.timezone.utc) or c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)!=[ipaddress.IPv4Address(address)]:raise Rejected("Existing TLS identity belongs to a different or expired pairing; preserve it and use a fresh private setup directory")
        return cert,key
    now=dt.datetime.now(dt.timezone.utc);private=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"ATLAS local test SMS receiver")])
    c=x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(private.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(minutes=5)).not_valid_after(now+dt.timedelta(days=365)).add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.IPv4Address(address))]),critical=False).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True).sign(private,hashes.SHA256())
    write_private(key,private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    write_private(cert,c.public_bytes(serialization.Encoding.PEM))
    return cert,key

class Controller:
    def __init__(self,store):
        self.store=store;self.lock=threading.RLock();self.state=store.load()
        self.busy=set();self.status={};self.scan_counts={};self.publication_errors={};self.retry_publication=set();self.stop=threading.Event();self.wake=threading.Event()
        self.sms_server=None;self.sms_thread=None;self.last_sms_publish=None
    def save(self,next):
        self.store.save(next);self.state=next
    def pair(self,raw,fetch=request):
        p=validate_pair(raw,verify=True,fetch=fetch)
        with self.lock:
            old=self.state["pairing"]
            if old and (old["recipient"],old["origin"])!=(p["recipient"],p["origin"]):raise Rejected("Different owner or origin; retain existing setup")
            self.save({**self.state,"pairing":p});self.wake.set()
    def public_status(self,origin,recipient):
        # A paired local origin and matching public fingerprint are required.
        # Never return credentials, addresses, payment values or provider IDs.
        with self.lock:
            p=self.state["pairing"]
            if not p or p["origin"]!=origin or not hmac.compare_digest(p["recipient"],recipient):raise Rejected("Pairing required")
            def mail_code(provider):
                c=self.state["mail"].get(provider);s=self.status.get(provider,"")
                if s=="Waiting for explicit provider consent":return "authorizing"
                if not c:return "not-configured"
                if not c["enabled"]:return "paused"
                if not mail_preview_enabled():return "attention"
                if s=="Verified test scan":return "scan-verified"
                if s=="Verified test scan; encrypted publication pending":return "publication-pending"
                if s=="Read-only test grant stored; scan not yet verified":return "authorized"
                if "unavailable" in s.lower():return "attention"
                return "awaiting-scan"
            sms=self.state["sms"]
            sms_code="not-configured" if not sms else "paused" if not sms["enabled"] else "attention" if not self.sms_server else "publication-pending" if "awaiting retry" in self.status.get("sms","") else "receiver-ready"
            return {"version":1,"gmail":mail_code("gmail"),"outlook":mail_code("outlook"),"sms":sms_code}
    def binding(self):
        p=self.state["pairing"]
        if p is None:raise Rejected("Pair the encrypted ATLAS inbox first")
        return p
    def spool(self,p):
        return ObservationSpool(self.store.root/"archive",self.store.derive("archive",p["recipient"]),p["recipient"])
    def vault(self,p,provider,c):
        return GrantVault(self.store.root/"grants",self.store.derive("oauth",p["recipient"]),p["recipient"],provider,c["client"],{"folder":c["folder"],"rules":c["rules"]})
    def authorize(self,provider,c):
        if not mail_preview_enabled():raise Rejected("Mail access disabled outside explicitly approved test-account mode")
        mail_settings(provider,c)
        with self.lock:
            p=self.binding()
            old=self.state["mail"].get(provider)
            if not old:start_day(c["start"],fresh=True)
            if provider in self.busy or old and {k:v for k,v in old.items() if k!="enabled"}!={k:v for k,v in c.items() if k!="enabled"}:raise Rejected("Preserve existing source selection; disconnect or use a new reviewed setup")
            self.busy.add(provider);self.status[provider]="Waiting for explicit provider consent"
        def task():
            try:
                vault=self.vault(p,provider,c)
                with vault.locked():existing=vault.load()
                if existing is None:enroll_loopback(vault,port=c["port"],client_secret=c["secret"])
                with self.lock:
                    self.save({**self.state,"mail":{**self.state["mail"],provider:c}});self.status[provider]="Read-only test grant stored; scan not yet verified";self.wake.set()
            except Exception:
                with self.lock:self.status[provider]="Authorization unavailable or declined; no credentials displayed"
            finally:
                with self.lock:self.busy.discard(provider)
        threading.Thread(target=task,daemon=True).start()
    def mail_action(self,provider,action):
        if action=="resume" and not mail_preview_enabled():raise Rejected("Mail access disabled outside explicitly approved test-account mode")
        with self.lock:
            if provider in self.busy or provider not in self.state["mail"]:raise Rejected("Source unavailable or busy")
            c=self.state["mail"][provider];p=self.binding()
            if action=="retry-publication":
                if not c["enabled"] or not mail_preview_enabled():raise Rejected("Resume approved test source first")
                self.retry_publication.add(provider);self.wake.set();return
            if action=="pause" or action=="resume":
                self.save({**self.state,"mail":{**self.state["mail"],provider:{**c,"enabled":action=="resume"}}})
                self.status[provider]="Paused" if action=="pause" else "Waiting for verified scan";self.wake.set();return
            if action!="disconnect":raise Rejected("Invalid source action")
            self.busy.add(provider)
            # Pause before revocation. Never silently re-enable after failure.
            self.save({**self.state,"mail":{**self.state["mail"],provider:{**c,"enabled":False}}})
        def task():
            try:
                result=self.vault(p,provider,c).disconnect(remote=provider=="gmail")
                with self.lock:self.status[provider]=result
            except Exception:
                with self.lock:self.status[provider]="Disconnect failed; source remains paused"
            finally:
                with self.lock:self.busy.discard(provider)
        threading.Thread(target=task,daemon=True).start()
    def start_sms(self,c):
        sms_settings(c)
        with self.lock:
            p=self.binding()
            if self.sms_server:raise Rejected("Pause existing receiver before changing it")
            old=self.state["sms"]
            if not old:start_day(c["start"],fresh=True)
            if old and any(old[k]!=c[k] for k in ("address","port","rules","start")):raise Rejected("Preserve original pairing scope; use a new reviewed setup for changes")
            cert,key=certificate(self.store.root,c["address"])
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2;context.load_cert_chain(cert,key)
            class TLSIngress(IngressServer):
                def get_request(self):
                    sock,addr=super().get_request()
                    try:return context.wrap_socket(sock,server_side=True),addr
                    except Exception:sock.close();raise
            server=TLSIngress((c["address"],c["port"]),handler_for(self.spool(p),c["token"]))
            try:self.save({**self.state,"sms":c})
            except Exception:server.server_close();raise
            self.sms_server=server;self.sms_thread=threading.Thread(target=server.serve_forever,daemon=True);self.sms_thread.start()
            self.status["sms"]="TLS receiver running; phone pairing and receipt not verified";self.wake.set()
    def pause_sms(self):
        with self.lock:
            server=self.sms_server;self.sms_server=None
            c=self.state["sms"]
            if c:self.save({**self.state,"sms":{**c,"enabled":False}})
            self.status["sms"]="Receiver paused"
        if server:server.shutdown();server.server_close()
    def download_pairing(self):
        with self.lock:
            c=self.state["sms"];p=self.binding()
            if not c or not self.sms_server:raise Rejected("Start the local receiver first")
            cert,_=certificate(self.store.root,c["address"])
            with tempfile.TemporaryDirectory(dir=self.store.root) as tmp:
                path=Path(tmp)/"atlas-sms-pairing.json"
                pair_file(path,c["address"],c["port"],cert,c["token"],self.store.derive("sms-event",p["recipient"]),c["rules"],max(dt.date.fromisoformat(c["start"]),today()-dt.timedelta(days=366)).isoformat())
                return read_private(path,64000)
    def cycle(self):
        with self.lock:
            p=self.state["pairing"];mail=dict(self.state["mail"]);sms=self.sms_server is not None
        if not p:return
        spool=self.spool(p)
        def send(packet):return publish_local(p["origin"],p["token"],packet,expected_recipient=p["recipient"])
        for provider,c in mail.items():
            if not mail_preview_enabled():
                with self.lock:self.status[provider]="Mail access unavailable: test-account mode disabled"
                continue
            with self.lock:
                if self.state["mail"].get(provider)!=c or not c["enabled"] or provider in self.busy:continue
                self.busy.add(provider)
                retry_only=provider in self.retry_publication
                self.retry_publication.discard(provider)
            try:
                cfg={"folder":c["folder"],"rules":c["rules"]}
                start=int(dt.datetime.combine(dt.date.fromisoformat(c["start"]),dt.time.min,INDIA).timestamp())
                runner=SourceSync(spool,{provider:cfg},start,int(time.time()),namespace=provider)
                def scan(name,settings,window):return collect_diagnosed({name:settings},self.store.derive("mail-event",p["recipient"]),{name:self.vault(p,name,c).token(client_secret=c["secret"])},received_range=window)
                result=runner.cycle(int(time.time()),scan,send,retry_publication_only=retry_only)
                row=result["sources"][provider]
                with self.lock:
                    self.scan_counts[provider]=row["lastScan"]
                    if result.get("publicationError"):self.publication_errors[provider]=result["publicationError"]
                    elif not result["publicationPending"]:self.publication_errors.pop(provider,None)
                    self.status[provider]="Verified test scan; encrypted publication pending" if row["lastSuccess"] and not row["failures"] and result["publicationPending"] else "Verified test scan" if row["lastSuccess"] and not row["failures"] else "Waiting for authorized scan or retry"
            except Exception:
                with self.lock:self.status[provider]="Source unavailable; encrypted archive retained"
            finally:
                with self.lock:self.busy.discard(provider)
        if sms:
            try:self.last_sms_publish=publish_cycle(spool,send,self.last_sms_publish)
            except Exception:
                with self.lock:self.status["sms"]="Receiver running; archive publication awaiting retry"
    def run(self):
        while not self.stop.is_set():
            try:self.cycle()
            except Exception:pass
            # Test-source only: bound the ordinary polling interval to one minute.
            # Existing source windows, caps, failure backoff and consent still apply.
            self.wake.wait(60);self.wake.clear()
    def close(self):
        self.stop.set();self.wake.set()
        with self.lock:server=self.sms_server;self.sms_server=None
        if server:server.shutdown();server.server_close()

def rules_form(form):
    raw=form.get("rules","")
    if len(raw)>32000:raise Rejected("Rule size limit")
    return json.loads(raw,object_pairs_hook=unique_keys)

def approved(form):
    if form.get("testConsent")!="yes":raise Rejected("Explicit approved test-source consent required")

def render(controller,csrf,notice=""):
    e=lambda s:html.escape(str(s),quote=True)
    def form(action,content):
        return '<form method="post" action="/"><input type="hidden" name="csrf" value="'+e(csrf)+'"><input type="hidden" name="action" value="'+e(action)+'">'+content+"</form>"
    def consent():return '<label class="check"><input type="checkbox" name="testConsent" value="yes" required> I approve this test source only.</label>'
    def rulefield():
        return '<label>Approved exact payment templates (JSON; optional {masked_id} discards a visibly masked account/card suffix)<textarea name="rules" rows="5" required placeholder=\'[{"sender":"TESTBANK","template":"INR {amount} debited on {date}.","direction":"debit","method":"UPI"}]\'></textarea></label>'
    with controller.lock:
        p=controller.state["pairing"];mail=dict(controller.state["mail"]);sms=controller.state["sms"];status=dict(controller.status);counts=dict(controller.scan_counts);publication_errors=dict(controller.publication_errors);receiver=controller.sms_server is not None
    pieces=['<h1>ATLAS · Private source setup</h1><p>Local permission window · approved test sources only. No raw message uploads.</p>']
    if notice:pieces.append('<p role="status">'+e(notice)+'</p>')
    if not mail_preview_enabled():
        pieces.append('<p><strong>Mail access blocked:</strong> offline safety preview. Do not authorize a personal mailbox.</p>')
    for provider,summary in counts.items():
        if summary is not None:
            pieces.append('<section><h2>'+e(provider.title())+' · last completed scan window</h2><p>Counts include overlap and are not unique transactions. Skipped notices remain with the provider; no raw rejected content is retained.</p><ul>'+''.join('<li>'+e(reason.replace("_"," ").title())+': '+e(number)+'</li>' for reason,number in summary.items())+'</ul></section>')
    pieces.append('<section><h2>1 · Encrypted ATLAS inbox</h2><p>'+("Recipient verified · rotate expired setup credentials here." if p else "Create and copy a local setup package in Personal AI → Connections.")+"</p>"+form("pair",'<label>Paste setup package<input type="password" name="package" required autocomplete="off"></label><button>Verify and pair</button>')+'</section>')
    if p:
        for provider in PROVIDERS:
            pieces.append('<section><h2>'+("2 · Gmail" if provider=="gmail" else "3 · Outlook")+'</h2><p>'+e(status.get(provider,"Paused or not authorized"))+'</p>')
            if provider in publication_errors:pieces.append("<p>Publication diagnostic: "+e(publication_errors[provider])+"</p>")
            c=mail.get(provider)
            if c:
                pieces.append(form("authorize-"+provider,consent()+'<button>Authorize saved selection</button>'))
                pieces.extend(form(action+"-"+provider,'<button>'+label+'</button>') for action,label in (("pause","Pause"),("resume","Resume"),("retry-publication","Retry encrypted publication"),("disconnect","Disconnect grant")))
            else:
                pieces.append(form("authorize-"+provider,'<label>Registered desktop client ID<input name="client" required autocomplete="off"></label>'+('<label>Desktop client secret (if required)<input type="password" name="secret" autocomplete="off"></label>' if provider=="gmail" else "")+'<label>Dedicated label or folder ID<input name="folder" required autocomplete="off"></label>'+rulefield()+'<label>Backfill start<input type="date" name="start" value="'+today().isoformat()+'" required></label><label>Registered loopback callback port (0 for dynamic)<input type="number" name="port" min="0" max="65535" value="0"></label>'+consent()+'<button>Open provider consent</button>'))
            pieces.append('</section>')
        pieces.append('<section><h2>4 · iPhone / Android SMS</h2><p>'+e(status.get("sms","Receiver not started"))+'</p>')
        if receiver:
            pieces.append(form("download-sms",'<button>Download private phone pairing file</button>')+form("pause-sms",'<button>Pause receiver</button>')+'<small>Transfer pairing privately. On iPhone import it into the signed test companion, then set up an approved sender Message automation in Shortcuts. No historical inbox access.</small>')
        elif sms:
            pieces.append(form("start-sms",consent()+'<button>Resume saved receiver</button>'))
            pieces.append(form("rotate-sms",consent()+'<button>Rotate device capability and resume</button>'))
        else:
            pieces.append(form("start-sms",'<label>Computer private LAN IPv4<input name="address" required placeholder="192.168.1.10"></label><label>TLS port<input type="number" name="port" min="1024" max="65535" value="8443"></label>'+rulefield()+'<label>Backfill start (Android only)<input type="date" name="start" value="'+today().isoformat()+'" required></label>'+consent()+'<button>Start local TLS receiver</button>'))
        pieces.append('</section>')
    pieces.append('<p>Refresh this page for current status. Keep this owner-operated helper running for synchronization; no automatic OS startup is enabled. Gmail and Microsoft require registered OAuth clients. All phone and real-provider release acceptance remains pending.</p>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>ATLAS local source setup</title><style>body{font:15px system-ui;background:#0b1026;color:#e7eefc;max-width:760px;margin:32px auto;padding:16px}section{background:#19243b;border:1px solid #41516f;border-radius:14px;padding:16px;margin:14px 0}h1,h2{margin:5px 0 10px}label{display:grid;gap:5px;margin:10px 0}input,textarea,button{font:inherit;padding:8px;border-radius:8px;border:1px solid #62708b;background:#101a2c;color:inherit;max-width:100%;box-sizing:border-box}button{background:#5944a8;cursor:pointer}form{margin:10px 0}.check{display:flex;align-items:center}p,small{color:#bac8dd}</style>'+''.join(pieces)+'</html>').encode()

def handler_for_setup(controller,host,csrf):
    origin="http://"+host
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def reply(self,status,body,content="text/html; charset=utf-8",attachment=False,cors=None):
            self.send_response(status);self.send_header("Content-Type",content)
            self.send_header("Cache-Control","no-store");self.send_header("Referrer-Policy","same-origin")
            self.send_header("X-Content-Type-Options","nosniff");self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Frame-Options","DENY")
            if cors:self.send_header("Access-Control-Allow-Origin",cors);self.send_header("Vary","Origin")
            if attachment:self.send_header("Content-Disposition",'attachment; filename="atlas-sms-pairing.json"')
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def valid(self):
            return self.headers.get_all("Host",[])==[host] and self.path=="/"
        def do_GET(self):
            if self.path.startswith("/status?"):
                try:
                    origins=self.headers.get_all("Origin",[])
                    if self.headers.get_all("Host",[])!=[host] or len(origins)!=1 or origins[0] not in ORIGINS or not re.fullmatch(r"/status\?recipient=[a-f0-9]{64}",self.path):raise Rejected("Invalid status request")
                    value=controller.public_status(origins[0],self.path.split("=",1)[1])
                    self.reply(200,json.dumps(value,separators=(",",":")).encode(),"application/json",cors=origins[0])
                except Exception:self.reply(403,b"Unavailable","text/plain")
                return
            if not self.valid():self.reply(400,b"Rejected","text/plain");return
            self.reply(200,render(controller,csrf))
        def do_POST(self):
            # Same-origin referrer policy preserves the browser's Origin on a
            # local form POST while suppressing cross-origin referrers. The
            # exact Origin, Host and CSRF checks below remain mandatory.
            stage="LOCAL_FORM_ORIGIN"
            try:
                if not self.valid() or self.headers.get_all("Origin",[])!=[origin] or self.headers.get("Sec-Fetch-Site","same-origin")!="same-origin" or self.headers.get("Content-Type")!="application/x-www-form-urlencoded" or self.headers.get("Transfer-Encoding") is not None:raise Rejected("Local origin required")
                stage="LOCAL_FORM_FORMAT"
                lengths=self.headers.get_all("Content-Length",[])
                if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,6}",lengths[0]) or not 0<int(lengths[0])<=MAX_FORM:raise Rejected("Bounded setup request required")
                body=self.rfile.read(int(lengths[0]))
                if len(body)!=int(lengths[0]):raise Rejected("Incomplete request")
                fields=urllib.parse.parse_qs(body.decode(),keep_blank_values=True,strict_parsing=True,max_num_fields=16)
                if any(len(v)!=1 for v in fields.values()):raise Rejected("Duplicate field")
                f={k:v[0] for k,v in fields.items()}
                stage="LOCAL_FORM_CSRF"
                if not hmac.compare_digest(f.get("csrf",""),csrf):raise Rejected("Invalid local form")
                stage="SOURCE_ACTION"
                action=f["action"]
                if action=="pair":
                    stage="PAIR_PACKAGE_FORMAT"
                    package=json.loads(f["package"],object_pairs_hook=unique_keys)
                    stage="PAIR_PACKAGE_FIELDS"
                    validate_pair(package)
                    stage="PAIR_RECIPIENT_OR_STORAGE"
                    controller.pair(package)
                elif action in ("authorize-gmail","authorize-outlook"):
                    approved(f);provider=action.split("-")[1]
                    old=controller.state["mail"].get(provider)
                    c={**old,"enabled":True} if old else {"client":f["client"],"secret":f.get("secret") or None,"folder":f["folder"],"rules":rules_form(f),"start":f["start"],"port":int(f["port"]),"enabled":True}
                    controller.authorize(provider,c)
                elif action in {a+"-"+p for a in ("pause","resume","retry-publication","disconnect") for p in PROVIDERS}:
                    a,p=action.rsplit("-",1);controller.mail_action(p,a)
                elif action in ("start-sms","rotate-sms"):
                    approved(f);old=controller.state["sms"]
                    c={**old,"enabled":True} if old else {"address":f["address"],"port":int(f["port"]),"rules":rules_form(f),"start":f["start"],"token":secrets.token_urlsafe(32),"enabled":True}
                    if action=="rotate-sms":c["token"]=secrets.token_urlsafe(32)
                    controller.start_sms(c)
                elif action=="pause-sms":controller.pause_sms()
                elif action=="download-sms":self.reply(200,controller.download_pairing(),"application/json",True);return
                else:raise Rejected("Unknown action")
                self.reply(200,render(controller,csrf,"Request accepted. Verify the source status before use."))
            except Exception:self.reply(400,render(controller,csrf,"Setup request rejected or unavailable ["+stage+"]. Existing encrypted records retained."))
    return Handler

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-synthetic-preview",action="store_true")
    parser.add_argument("--root",type=Path,default=Path.home()/"Library"/"Application Support"/"ATLAS"/"FinanceSourceSetup")
    args=parser.parse_args()
    if not args.confirm_synthetic_preview:print("Explicit synthetic preview consent required",file=sys.stderr);return 1
    controller=None;instance_fd=None
    try:
        os.umask(0o077)
        root=private_dir(args.root)
        instance_fd=os.open(root/"instance.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        info=os.fstat(instance_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink != 1:raise Rejected("Unsafe setup lock")
        fcntl.flock(instance_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        controller=Controller(Store(root,keychain_key(root)))
        # Resume only previously enabled configuration; no new grant is opened on startup.
        c=controller.state["sms"]
        if c and c["enabled"]:
            try:controller.start_sms(c)
            except Exception:controller.status["sms"]="Saved receiver unavailable; pause and retry"
        host="127.0.0.1:"+str(PORT);csrf=secrets.token_urlsafe(32)
        class SetupServer(HTTPServer):
            allow_reuse_address=False
            def get_request(self):
                sock,addr=super().get_request();sock.settimeout(5);return sock,addr
            def handle_error(self,*_):pass
        with SetupServer(("127.0.0.1",PORT),handler_for_setup(controller,host,csrf)) as server:
            threading.Thread(target=controller.run,daemon=True).start()
            webbrowser.open("http://"+host+"/")
            print("ATLAS local source setup running on loopback; no credentials displayed",flush=True)
            server.serve_forever()
        return 0
    except KeyboardInterrupt:return 0
    except Exception:
        print("Local source setup unavailable; encrypted data retained",file=sys.stderr);return 1
    finally:
        if controller:controller.close()
        if instance_fd is not None:os.close(instance_fd)

if __name__=="__main__":raise SystemExit(main())
