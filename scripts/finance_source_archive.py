"""Owner-local encrypted recovery bundles for sanitized finance observations.

No credentials, source rules, raw notices, or keys are exported. A bundle is
a recovery copy, NOT a ledger import acknowledgement or permission to purge.
Restore only into a new directory; the source archive remains untouched.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import stat
import sys

try:
    from .finance_observation_spool import ObservationSpool, MAX_BYTES, _validated, Rejected
    from .finance_source_sync import MAX_STATE
    from .private_sanitized_source import private_directory, unique_keys
except ImportError:
    from finance_observation_spool import ObservationSpool, MAX_BYTES, _validated, Rejected
    from finance_source_sync import MAX_STATE
    from private_sanitized_source import private_directory, unique_keys

FILES = {"observations.enc": MAX_BYTES+28, "source-checkpoints.enc": MAX_STATE+28,
         "source-checkpoints-gmail.enc": MAX_STATE+28, "source-checkpoints-outlook.enc": MAX_STATE+28}
MAX_BUNDLE = 7_000_000
AAD_SUFFIX = b":recovery-bundle.v1"

def read_private(path, maximum):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > maximum):
            raise Rejected("Unsafe encrypted recovery file")
        data = f.read(maximum+1)
    if not 28 <= len(data) <= maximum:
        raise Rejected("Invalid encrypted recovery file size")
    return data

def sync_dir(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    sync_dir(path.parent)

def decrypt(spool, blob, aad):
    return json.loads(spool.cipher.decrypt(blob[:12], blob[12:], aad),
                      object_pairs_hook=unique_keys)

def checked_files(spool, files, today=None):
    if type(files) is not dict or "observations.enc" not in files or set(files)-set(FILES):
        raise Rejected("Invalid recovery contents")
    result = {}
    for name, value in files.items():
        if type(value) is not str or len(value) > ((FILES[name]+2)//3)*4:
            raise Rejected("Invalid recovery file")
        data = base64.b64decode(value, validate=True)
        if not 28 <= len(data) <= FILES[name]:
            raise Rejected("Invalid recovery file")
        if name == "observations.enc":
            _validated(decrypt(spool,data,spool.aad),today)
        else:
            provider = {"source-checkpoints.enc": b"",
                        "source-checkpoints-gmail.enc": b":gmail",
                        "source-checkpoints-outlook.enc": b":outlook"}[name]
            checkpoint = decrypt(spool,data,spool.aad+b":source-checkpoints.v1"+provider)
            if type(checkpoint) is not dict or checkpoint.get("version") != 1:
                raise Rejected("Invalid recovery checkpoint")
        result[name] = data
    return result

def make_backup(spool, destination, today=None):
    destination = Path(destination)
    private_directory(destination.parent)
    if destination.parent.resolve() == spool.directory.resolve():
        raise Rejected("Use a separate private recovery directory")
    with spool.locked():
        if not spool.path.is_file():
            raise Rejected("No encrypted observations to back up")
        files = {}
        for name, maximum in FILES.items():
            try:
                data = read_private(spool.directory/name, maximum)
            except FileNotFoundError:
                if name == "observations.enc":
                    raise Rejected("Observation archive missing") from None
                continue
            files[name] = base64.b64encode(data).decode("ascii")
        checked_files(spool,files,today)
        clear = json.dumps({"version":1,"files":files},separators=(",",":")).encode()
        nonce = os.urandom(12)
        blob = nonce + spool.cipher.encrypt(nonce,clear,spool.aad+AAD_SUFFIX)
        if len(blob) > MAX_BUNDLE:
            raise Rejected("Recovery bundle capacity exceeded")
        write_new(destination,blob)
        # Verify persisted bytes before reporting success.
        return verify_backup(spool,destination,today)

def bundle_files(spool, source, today=None):
    try:
        source = Path(source)
        private_directory(source.parent)
        value = decrypt(spool,read_private(source,MAX_BUNDLE),spool.aad+AAD_SUFFIX)
        if type(value) is not dict or set(value)!={"version","files"} or type(value["version"]) is not int or value["version"]!=1:
            raise Rejected("Invalid recovery version")
        return checked_files(spool,value["files"],today)
    except Exception:
        raise Rejected("Encrypted recovery bundle unavailable or invalid") from None

def verify_backup(spool, source, today=None):
    files = bundle_files(spool,source,today)
    rows = decrypt(spool,files["observations.enc"],spool.aad)["entries"]
    return {"observations":len(rows),"checkpoints":len(files)-1}

def restore_backup(spool, source, target, today=None):
    files = bundle_files(spool,source,today)
    target = Path(target)
    private_directory(target.parent)
    # Never overwrite a directory, even if empty. No live archive mutation.
    target.mkdir(mode=0o700,exist_ok=False)
    try:
        # Checkpoints first, observations last. A partial restore must not be
        # treated as a complete archive. Caller must keep workers stopped.
        for name in sorted(files,key=lambda n:n=="observations.enc"):
            write_new(target/name,files[name])
        sync_dir(target.parent)
        return {"files":len(files)}
    except Exception:
        raise Rejected("Recovery incomplete; preserve source and inspect new directory") from None

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("backup","verify","restore"))
    parser.add_argument("--bundle",required=True,type=Path)
    parser.add_argument("--target",type=Path)
    args = parser.parse_args()
    try:
        if os.environ.get("ATLAS_FINANCE_SOURCE_PREVIEW")!="synthetic":
            raise Rejected("Synthetic preview required")
        root = Path(os.environ["ATLAS_FINANCE_SPOOL_DIR"])
        private_directory(root)
        spool = ObservationSpool(root,base64.b64decode(os.environ["ATLAS_FINANCE_SPOOL_KEY"],validate=True),
                                 os.environ["ATLAS_FINANCE_RECIPIENT_HASH"])
        if args.action=="backup" and args.target is None:
            result = make_backup(spool,args.bundle)
        elif args.action=="verify" and args.target is None:
            result = verify_backup(spool,args.bundle)
        elif args.action=="restore" and args.target is not None:
            result = restore_backup(spool,args.bundle,args.target)
        else:
            raise Rejected("Invalid recovery action")
        print(json.dumps(result,separators=(",",":")))
        return 0
    except Exception:
        print("Encrypted recovery action rejected; original archive retained",file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
