"""macOS preview publication compartment: only the paired loopback TCP port.

No mail grants, source configuration, raw messages, or account identifiers
enter this subprocess. Seatbelt is a legacy facility, so failure is blocking.
The OAuth/mail transport remains a separate, not-yet-certified network lane.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import site
import tempfile
import urllib.parse

try:
    from .private_source_sandbox import SANDBOX, profile, worker_python
    from .finance_message_publisher import LOCAL_ORIGINS, Rejected
    from .private_sanitized_source import validate_packet
except ImportError:
    from private_source_sandbox import SANDBOX, profile, worker_python
    from finance_message_publisher import LOCAL_ORIGINS, Rejected
    from private_sanitized_source import validate_packet

MODULES=("finance_message_publisher.py","private_sanitized_source.py","private_encrypted_inbox.py")
MAX_INPUT=5_100_000

# Only the active interpreter\'s installed library directories may be passed
# into the isolated child. Never use PYTHONPATH, user-site or repository paths.
def dependency_paths():
    roots={Path(sys.prefix).resolve(),Path(sys.base_prefix).resolve()}
    paths=[]
    candidates=[*site.getsitepackages([sys.prefix]),*(sysconfig.get_path(kind) for kind in ("purelib","platlib"))]
    for candidate in candidates:
        p=Path(candidate).resolve()
        if p.is_dir() and any(root in p.parents for root in roots) and p.name=="site-packages" and p not in paths:
            paths.append(p)
    return tuple(paths)

class PublicationRejected(Rejected):
    def __init__(self,stage):
        self.stage=stage
        super().__init__("Isolated local publication unavailable ["+stage+"]; encrypted archive retained")

def publisher_profile(python,source,out,work,port):
    if type(port) is not int or not 1<=port<=65535:
        raise Rejected("Invalid local publisher port")
    return profile(python,source,out,work)+f'(allow network-outbound (remote tcp "localhost:{port}"))\n'

def numeric_origin(base):
    if type(base) is not str or base.rstrip("/") not in LOCAL_ORIGINS:
        raise Rejected("Paired loopback origin required")
    return "http://127.0.0.1:"+str(urllib.parse.urlsplit(base).port)

def publish_local(base,token,packet,*,expected_recipient):
    origin=numeric_origin(base)
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        raise Rejected("Publisher credential required")
    if not isinstance(expected_recipient,str) or not re.fullmatch(r"[a-f0-9]{64}",expected_recipient):
        raise Rejected("Pinned recipient required")
    validate_packet(packet)
    if sys.platform!="darwin" or not SANDBOX.is_file():
        raise Rejected("macOS publisher sandbox unavailable")
    raw=json.dumps({"origin":origin,"token":token,"recipient":expected_recipient,"packet":packet},
                   separators=(",",":")).encode()
    if len(raw)>MAX_INPUT:
        raise Rejected("Publisher input capacity")
    stage="WORKER_SETUP"
    try:
        with tempfile.TemporaryDirectory(prefix="atlas-publisher-") as tmp:
            root=Path(tmp).resolve()
            source,out,work=(root/n for n in ("input","output","worker"))
            for p in (source,out,work):p.mkdir(mode=0o700)
            for name in MODULES:
                target=work/name
                shutil.copyfile(Path(__file__).with_name(name),target)
                target.chmod(0o600)
            python=worker_python(sys.executable)
            policy=publisher_profile(python,source,out,work,urllib.parse.urlsplit(origin).port)
            deps=dependency_paths()
            code="""import json,sys
# Explicit trusted venv paths are needed when a resolved interpreter loses
# pyvenv.cfg discovery. -I remains enabled and no .pth files are executed.
sys.path[:0]=sys.argv[1:]
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from finance_message_publisher import publish
except Exception:
    raise SystemExit(21)
try:
    value=json.loads(sys.stdin.buffer.read(5100001))
except Exception:
    raise SystemExit(22)
try:
    revision=publish(value["origin"],value["token"],value["packet"],expected_recipient=value["recipient"])
    print(revision)
except Exception:
    raise SystemExit(23)
"""
            stage="WORKER_EXECUTION"
            proc=subprocess.run([str(SANDBOX),"-p",policy,str(python),"-I","-B","-c",code,str(work),*map(str,deps)],
                                input=raw,capture_output=True,timeout=60,check=False,cwd=work,
                                env={"PATH":"/usr/bin:/bin","HOME":str(work),"TMPDIR":str(work),"LC_ALL":"C"})
            if proc.returncode:
                raise PublicationRejected({21:"WORKER_DEPENDENCIES",22:"WORKER_INPUT",23:"LOCAL_INBOX_REQUEST"}.get(proc.returncode,"WORKER_EXECUTION"))
            if not re.fullmatch(rb"[1-9][0-9]{0,18}\n?",proc.stdout):
                raise PublicationRejected("WORKER_RECEIPT")
            return int(proc.stdout)
    except PublicationRejected:
        raise
    except Exception:
        raise PublicationRejected(stage) from None
