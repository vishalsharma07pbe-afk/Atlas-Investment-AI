"""macOS preview sandbox for the opt-in sanitized background worker.

Only a dedicated source directory, output directory, installed worker, public
recipient file and Python runtime are readable. Only output/work are writable.
No network permission. A synthetic probe must pass before installation.
This legacy macOS sandbox facility is not independent security certification.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

SANDBOX = Path("/usr/bin/sandbox-exec")


def profile(python, source, output_dir, work, recipient=None, runtime=None):
    python, source, output_dir, work = map(lambda p: Path(p).resolve(), (python, source, output_dir, work))
    home = Path.home().resolve()
    scopes = [source, output_dir, work]
    if any(p == Path("/") or p == home or p in home.parents for p in scopes):
        raise ValueError("Dedicated worker directories required")
    if any(a == b or a in b.parents or b in a.parents for i,a in enumerate(scopes) for b in scopes[i+1:]):
        raise ValueError("Worker directories must not overlap")
    prefixes = [Path(p).resolve() for p in (runtime if runtime is not None else (sys.prefix,sys.base_prefix))]
    if any(p == Path("/") or p == home or p in home.parents for p in prefixes):
        raise ValueError("Dedicated Python runtime required")
    def literal(p): return "(literal " + json.dumps(str(p)) + ")"
    def subpath(p): return "(subpath " + json.dumps(str(p)) + ")"
    # Metadata permits traversal, not reading file contents. No user home
    # subtree, network access, arbitrary subprocess or global writes granted.
    read_dirs = ["/System/Library", "/usr/lib", "/usr/share", "/Library/Apple",
                 "/private/var/db/timezone", str(source),str(output_dir),str(work),*map(str,prefixes)]
    read_files = [python,"/dev/null","/dev/random","/dev/urandom","/private/etc/localtime",
                  "/private/etc/hosts","/private/etc/resolv.conf"]
    if recipient is not None:
        read_files.append(Path(recipient).resolve())
    return "\n".join([
        "(version 1)","(deny default)","(deny network*)","(allow sysctl-read)",
        "(allow file-read-metadata)",
        "(allow process-exec " + literal(python) + ")",
        "(allow file-read* " + " ".join(subpath(p) for p in sorted(set(read_dirs))) + " " + " ".join(literal(p) for p in read_files) + ")",
        "(allow file-write* " + subpath(output_dir) + " " + subpath(work) + " " + literal("/dev/null") + ")",
    ])+"\n"


def probe(python, source, output_dir, work, recipient=None):
    """Check the actual boundary without opening any owner data or contacting a remote host."""
    if sys.platform != "darwin" or not SANDBOX.is_file():
        raise ValueError("macOS sandbox unavailable")
    python = Path(python).resolve()
    # A synthetic directory outside all allowed paths. It is created just
    # for this probe, and contains no real user information.
    with tempfile.TemporaryDirectory(prefix="atlas-sandbox-probe-") as tmp:
        base=Path(tmp).resolve()
        allowed=base/"approved"
        allowed.mkdir(mode=0o700)
        out=base/"output";out.mkdir(mode=0o700)
        worker=base/"worker";worker.mkdir(mode=0o700)
        good=allowed/"synthetic.txt";good.write_text("synthetic")
        forbidden=base/"unapproved.txt";forbidden.write_text("synthetic")
        rule=profile(python,allowed,out,worker,None)
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1",0));server.listen(1)
            code="""import pathlib,socket,sys
good,bad,out,port=sys.argv[1:]
assert pathlib.Path(good).read_text()=="synthetic"
pathlib.Path(out).write_text("synthetic")
try:
 pathlib.Path(bad).read_text()
except OSError:
 pass
else:
 raise SystemExit(31)
try:
 pathlib.Path(good).write_text("forbidden")
except OSError:
 pass
else:
 raise SystemExit(32)
try:
 with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
  s.settimeout(2);s.connect(("127.0.0.1",int(port)))
except OSError:
 pass
else:
 raise SystemExit(33)
"""
            r=subprocess.run([str(SANDBOX),"-p",rule,str(python),"-I","-B","-c",code,str(good),str(forbidden),str(out/"result"),str(server.getsockname()[1])],
                             stdin=subprocess.DEVNULL,capture_output=True,timeout=15,check=False)
            if r.returncode!=0 or not (out/"result").is_file():
                raise ValueError("Synthetic sandbox boundary probe rejected")
    return profile(python,source,output_dir,work,recipient)
