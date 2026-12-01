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


def worker_python(python, base_prefix=None, platform=None):
    """Use the exact framework executable rather than the macOS launcher stub.

    Python.org framework builds can spawn Python.app even with -I. Resolve
    only the known interpreter inside the current runtime, never authorize
    general subprocesses or a runtime-wide process-exec rule.
    """
    path = Path(python).resolve()
    prefix = Path(sys.base_prefix if base_prefix is None else base_prefix).resolve()
    if (sys.platform if platform is None else platform) != "darwin":
        return path
    if prefix.parent.name != "Versions" or prefix.parent.parent.name != "Python.framework":
        return path
    if not path.is_relative_to(prefix):
        return path
    candidate = (prefix / "Resources" / "Python.app" / "Contents" / "MacOS" / "Python").resolve()
    if candidate.is_relative_to(prefix) and candidate.is_file() and os.access(candidate, os.X_OK):
        return candidate
    return path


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
    # Loading signed executable images is a distinct Seatbelt permission,
    # not implied by file-read*. Restrict it to OS and Python runtime paths;
    # the approved financial source and output directories remain data-only.
    executable_dirs = ["/System/Library", "/usr/lib",
                       "/System/Cryptexes/OS", "/System/Volumes/Preboot/Cryptexes/OS",
                       *map(str,prefixes)]
    read_dirs = [*executable_dirs, "/usr/share", "/Library/Apple",
                 "/private/var/db/timezone", str(source),str(output_dir),str(work)]
    read_files = [python,"/","/dev/null","/dev/random","/dev/urandom","/private/etc/localtime",
                  "/private/etc/hosts","/private/etc/resolv.conf"]
    executables = [python]
    # Framework builds launch this second binary before executing Python code.
    for prefix in prefixes:
        helper = prefix / "Resources/Python.app/Contents/MacOS/Python"
        if (python.parent == prefix / "bin" and helper.is_file()
                and helper.resolve() == helper and helper not in executables):
            executables.append(helper)
    if recipient is not None:
        read_files.append(Path(recipient).resolve())
    return "\n".join([
        "(version 1)","(deny default)","(deny network*)","(allow sysctl-read)",
        "(allow file-read-metadata)",
        "(allow process-exec " + " ".join(literal(p) for p in executables) + ")",
        "(allow process-info-pidinfo (target self))",
        "(allow file-map-executable " + " ".join(subpath(p) for p in sorted(set(executable_dirs))) + " " + literal(python) + ")",
        "(allow file-read* " + " ".join(subpath(p) for p in sorted(set(read_dirs))) + " " + " ".join(literal(p) for p in read_files) + ")",
        "(allow file-write* " + subpath(output_dir) + " " + subpath(work) + " " + literal("/dev/null") + ")",
    ])+"\n"


def probe(python, source, output_dir, work, recipient=None, *, synthetic_diagnostics=False):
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
            code="""import errno,pathlib,socket,sys
good,bad,out,port=sys.argv[1:]
assert pathlib.Path(good).read_text()=="synthetic"
pathlib.Path(out).write_text("synthetic")
def denied(action, unexpected):
 try:
  action()
 except OSError as e:
  if e.errno not in (errno.EPERM,errno.EACCES):
   raise
 else:
  raise SystemExit(unexpected)
denied(lambda: pathlib.Path(bad).read_text(),31)
denied(lambda: pathlib.Path(good).write_text("forbidden"),32)
def connect():
 with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
  s.settimeout(2)
  s.connect(("127.0.0.1",int(port)))
denied(connect,33)
"""
            r=subprocess.run([str(SANDBOX),"-p",rule,str(python),"-I","-B","-c",code,str(good),str(forbidden),str(out/"result"),str(server.getsockname()[1])],
                             stdin=subprocess.DEVNULL,capture_output=True,timeout=15,check=False,
                             cwd=worker,env={"PATH":"/usr/bin:/bin","HOME":str(worker),"TMPDIR":str(worker),"LC_ALL":"C"})
            if r.returncode!=0 or not (out/"result").is_file():
                # CI uses only disposable synthetic inputs. Installed agents
                # never emit runtime exception text or file paths.
                if synthetic_diagnostics:
                    print("Synthetic sandbox exit:",r.returncode,file=sys.stderr)
                    print(r.stderr.decode("utf-8",errors="replace")[:2000],file=sys.stderr)
                raise ValueError("Synthetic sandbox boundary probe rejected")
    return profile(python,source,output_dir,work,recipient)
