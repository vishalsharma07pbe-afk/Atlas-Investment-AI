"""Opt-in macOS user LaunchAgent for already-sanitized local payment files.

No bank, mailbox, phone, vault, credential or network access. Never use raw
financial sources. Install only after confirming the exported files are safe.
The agent aggregates sanitized files, not encrypted-vault transactions.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import sys
import tempfile
if __package__:
    from .private_sanitized_source import Rejected, SUFFIX, private_directory, synchronize
    from .private_encrypted_inbox import ENCRYPTED_SUFFIX, synchronize_encrypted, recipient_key
    from .private_source_sandbox import SANDBOX, probe, worker_python
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from private_sanitized_source import Rejected, SUFFIX, private_directory, synchronize
    from private_encrypted_inbox import ENCRYPTED_SUFFIX, synchronize_encrypted, recipient_key
    from private_source_sandbox import SANDBOX, probe, worker_python

LABEL = "local.atlas.private-sanitized-source"
LAUNCHCTL = "/bin/launchctl"


def owned_directory(path: Path, private=False):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & (0o077 if private else 0o022):
        raise Rejected("Unsafe local directory")


def make_owned_directory(path: Path, private=False):
    path.mkdir(mode=0o700, exist_ok=True)
    owned_directory(path, private)


def paths(home: Path):
    library = home / "Library"
    support = library / "Application Support"
    atlas = support / "ATLAS"
    work = atlas / "PrivateSourceAgent"
    agents = library / "LaunchAgents"
    return (library, support, atlas, work, agents, agents / (LABEL + ".plist"))


def atomic_write(path: Path, data: bytes, create_only=False):
    fd, tmp = tempfile.mkstemp(prefix=".atlas-agent-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if create_only:
            # Exclusive link avoids replacing an existing LaunchAgent.
            os.link(tmp, path, follow_symlinks=False)
        else:
            os.replace(tmp, path)
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def checked_inputs(source: Path, output: Path, recipient=None):
    suffix = ENCRYPTED_SUFFIX if recipient else SUFFIX
    if not source.is_absolute() or not output.is_absolute() or not output.name.endswith(suffix):
        raise Rejected("Use absolute sanitized source and output paths")
    private_directory(source)
    private_directory(output.parent)
    if recipient is not None:
        if not recipient.is_absolute() or recipient.resolve() == output.resolve():
            raise Rejected("Invalid recipient path")
        recipient_key(recipient)
    if source.resolve() == output.parent.resolve():
        raise Rejected("Source and output must be separate")


def agent_configuration(python: Path, runner: Path, source: Path, output: Path, status: Path, interval: int, recipient=None, sandbox_profile=None):
    if not 30 <= interval <= 3600 or not all(p.is_absolute() for p in (python, runner, source, output, status)):
        raise Rejected("Invalid agent configuration")
    checked_inputs(source, output, recipient)
    if status.parent.resolve() in {source.resolve(), output.parent.resolve()}:
        raise Rejected("Keep status in a separate private directory")
    return {
        "Label": LABEL,
        "ProgramArguments": [
            *([str(SANDBOX), "-f", str(sandbox_profile)] if sandbox_profile is not None else []),
            str(python), "-I", "-B", str(runner), "run-once",
            "--source-dir", str(source), "--output", str(output),
            "--status-file", str(status), "--confirm-presanitized",
            *(["--recipient-key", str(recipient)] if recipient else []),
        ],
        "RunAtLoad": True,
        "StartInterval": interval,
        "ProcessType": "Background",
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": "/dev/null",
        "Umask": 0o077,
        "WorkingDirectory": str(runner.parent),
    }


def run_once(source: Path, output: Path, status: Path, recipient=None):
    private_directory(status.parent)
    if status.name != "status.json" or status.parent.resolve() in {source.resolve(), output.parent.resolve()}:
        raise Rejected("Invalid status destination")
    try:
        checked_inputs(source, output, recipient)
        changed = synchronize_encrypted(source, output, recipient) if recipient else synchronize(source, output)
        result = "UPDATED" if changed else "UNCHANGED"
        code = 0
    except (OSError, Rejected, ValueError, RecursionError, ImportError):
        result, code = "REJECTED_OR_UNAVAILABLE", 1
    # Generic health record only; never persist exception text, paths, event
    # identifiers, transaction amounts, or any source content here.
    atomic_write(status, json.dumps({"version": 1, "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                                    "state": result}, separators=(",", ":")).encode("utf-8"))
    return code


def launch(*args):
    return subprocess.run([LAUNCHCTL, *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=30, check=False).returncode


def loaded(domain):
    return launch("print", domain + "/" + LABEL) == 0


def safe_existing_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
        raise Rejected("Unsafe local agent file")


def install(home, source, output, interval, domain, recipient=None):
    library, support, atlas, work, agents, plist = paths(home)
    owned_directory(home)
    for path in (library, support, atlas, agents):
        make_owned_directory(path)
    make_owned_directory(work, private=True)
    if os.path.lexists(plist) or loaded(domain):
        raise Rejected("Agent already installed; uninstall before replacing")
    checked_inputs(source, output, recipient)
    runner = work / "private_source_agent.py"
    python = worker_python(sys.executable)
    # No fallback for a new installed worker if the OS boundary cannot be demonstrated.
    rules = probe(python, source, output.parent, work, recipient)
    sandbox_profile = work / "source-worker.sb"
    atomic_write(sandbox_profile, rules.encode("utf-8"))
    config = agent_configuration(python, runner, source, output, work / "status.json", interval, recipient, sandbox_profile)
    # Install only our known source files; no broad filesystem copy.
    for name in ("private_source_agent.py", "private_sanitized_source.py", "private_encrypted_inbox.py", "private_source_sandbox.py"):
        content = Path(__file__).resolve().with_name(name).read_bytes()
        if len(content) > 200_000:
            raise Rejected("Unexpected worker size")
        atomic_write(work / name, content)
    atomic_write(plist, plistlib.dumps(config), create_only=True)
    if launch("bootstrap", domain, str(plist)) != 0:
        # Do not delete a configuration if launchd actually loaded it.
        if not loaded(domain):
            plist.unlink()
        raise Rejected("LaunchAgent activation failed")
    return 0


def uninstall(home, domain):
    library, _, _, _, agents, plist = paths(home)
    for p in (library, agents):
        if os.path.lexists(p):
            owned_directory(p)
    if loaded(domain) and launch("bootout", domain + "/" + LABEL) != 0:
        raise Rejected("Could not stop agent; configuration retained")
    if os.path.lexists(plist):
        safe_existing_file(plist)
        plist.unlink()
    # Deliberately retain user input, output and installed private work directory.
    return 0


def status(home, domain):
    library, support, atlas, work, agents, plist = paths(home)
    for p in (library, support, atlas, work, agents):
        if os.path.lexists(p):
            owned_directory(p, private=p == work)
    print("Agent loaded" if loaded(domain) else "Agent not loaded")
    if os.path.lexists(plist):
        safe_existing_file(plist)
        print("Agent configuration installed")
    health = work / "status.json"
    if os.path.lexists(health):
        safe_existing_file(health)
        if health.stat().st_size > 512:
            raise Rejected("Invalid agent status")
        value = json.loads(health.read_text())
        if type(value) is not dict or set(value) != {"version", "checked_at", "state"} or value["version"] != 1 or value["state"] not in {"UPDATED", "UNCHANGED", "REJECTED_OR_UNAVAILABLE"}:
            raise Rejected("Invalid agent status")
        checked = dt.datetime.fromisoformat(value["checked_at"])
        if checked.tzinfo is None:
            raise Rejected("Invalid agent status")
        print("Last check:", checked.astimezone(dt.timezone.utc).isoformat(), value["state"])
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("install", "run-once"):
        command = sub.add_parser(action)
        command.add_argument("--source-dir", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--confirm-presanitized", action="store_true")
        command.add_argument("--recipient-key", type=Path)
        if action == "install":
            command.add_argument("--interval", type=int, default=60)
        else:
            command.add_argument("--status-file", type=Path, required=True)
    sub.add_parser("status")
    sub.add_parser("uninstall")
    args = parser.parse_args()
    try:
        if args.action in {"install", "run-once"} and not args.confirm_presanitized:
            raise Rejected("Explicit pre-sanitized source confirmation required")
        if args.action == "run-once":
            return run_once(args.source_dir, args.output, args.status_file, args.recipient_key)
        if sys.platform != "darwin" or os.getuid() == 0:
            raise Rejected("Requires an unprivileged macOS user session")
        domain = "gui/" + str(os.getuid())
        if args.action == "install":
            install(Path.home(), args.source_dir, args.output, args.interval, domain, args.recipient_key)
            print("Sanitized source agent installed")
            return 0
        if args.action == "uninstall":
            uninstall(Path.home(), domain)
            print("Agent removed; financial files retained")
            return 0
        return status(Path.home(), domain)
    except (OSError, Rejected, ValueError, TypeError, subprocess.SubprocessError, RecursionError, ImportError):
        print("Private source agent operation rejected or unavailable", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
