#!/usr/bin/env python3
"""Opt-in daily local backup runner. No deletion, remote upload or restore."""
import argparse
from datetime import datetime, timezone
import fcntl
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
IST = ZoneInfo("Asia/Kolkata")
STAMP = re.compile(r"\d{8}T\d{6}Z")

def verifier():
    spec = importlib.util.spec_from_file_location("atlas_backup_verify", ROOT/"scripts"/"verify-production-backup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.verify

def current_backup(root, today, verify):
    for path in sorted(root.iterdir(), reverse=True):
        if path.is_symlink() or not path.is_dir() or not STAMP.fullmatch(path.name):
            continue
        try:
            created = datetime.strptime(path.name, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            if created.astimezone(IST).date() != today:
                continue
            manifest = path/"MANIFEST.txt"
            if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 4096:
                continue
            if manifest.read_text().splitlines()[0] != "ATLAS local backup":
                continue
            if verify(path)["status"] == "VERIFIED":
                return path
        except Exception:
            continue
    return None

def run_daily(root, instant, verify, create):
    if instant.tzinfo is None:
        raise ValueError("Timezone required")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077:
        raise ValueError("Backup destination must be a private directory (chmod 700)")
    lock_path = root/".daily-backup.lock"
    fd = os.open(lock_path, os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return "BACKUP_ALREADY_RUNNING"
        today = instant.astimezone(IST).date()
        if current_backup(root, today, verify):
            return "DAILY_BACKUP_VERIFIED"
        if create(root) != 0:
            return "BACKUP_FAILED"
        return "DAILY_BACKUP_VERIFIED" if current_backup(root, today, verify) else "BACKUP_NOT_VERIFIED"

def create_local(root):
    env = dict(os.environ, ATLAS_BACKUP_DIR=str(root))
    # The existing backup script stops intelligence briefly and restarts it in
    # its cleanup trap. Do not wrap it in an abrupt kill timeout.
    return subprocess.run(["bash", str(ROOT/"scripts"/"backup-production.sh"), "--local"],
                          cwd=ROOT, env=env, check=False).returncode

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-local-backup", action="store_true",
                        help="Explicitly allow the backup script to briefly stop intelligence")
    parser.add_argument("--directory", type=Path, default=ROOT/"backups")
    args = parser.parse_args()
    if not args.enable_local_backup:
        parser.error("Explicit --enable-local-backup required")
    os.umask(0o077)
    try:
        status = run_daily(args.directory.absolute(), datetime.now(timezone.utc), verifier(), create_local)
    except (OSError, ValueError):
        status = "BACKUP_CONFIGURATION_OR_STORAGE_FAILED"
    print(status)
    return 0 if status in ("DAILY_BACKUP_VERIFIED","BACKUP_ALREADY_RUNNING") else 1

if __name__ == "__main__":
    sys.exit(main())
