"""Append-only owner-local encrypted observation history.

Segments contain only validated sanitized observations, not messages, tokens,
sender names, account identifiers, or provider IDs. A committed encrypted head
authenticates every segment. No import acknowledgement or deletion is inferred.
The live inbox remains bounded independently.
"""
from __future__ import annotations
import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

try:
    from .finance_observation_spool import ObservationSpool, _validated, Rejected
    from .finance_source_archive import read_private, sync_dir, write_new, decrypt
    from .private_sanitized_source import private_directory
except ImportError:
    from finance_observation_spool import ObservationSpool, _validated, Rejected
    from finance_source_archive import read_private, sync_dir, write_new, decrypt
    from private_sanitized_source import private_directory

MAX_SEGMENTS = 1000
SEGMENT_ROWS = 1000
MAX_HISTORY_ROWS = 100_000
MAX_SEGMENT = 1_000_000
MAX_HEAD = 160_000
HEX = re.compile(r"[0-9a-f]{64}")
ZERO = "0"*64

class History:
    def __init__(self, directory, spool):
        self.directory = Path(directory)
        private_directory(self.directory.parent)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        private_directory(self.directory)
        if self.directory.resolve()==spool.directory.resolve():
            raise Rejected("Use a separate private history directory")
        self.spool = spool
        self.aad = spool.aad+b":history.v1"
        self.head = self.directory/"history-head.enc"

    def seal(self, value, suffix):
        nonce = os.urandom(12)
        clear = json.dumps(value,sort_keys=True,separators=(",",":")).encode()
        return nonce+self.spool.cipher.encrypt(nonce,clear,self.aad+suffix)

    def path(self, seq):
        return self.directory/("segment-%08d.enc"%seq)

    def load_head(self):
        head = decrypt(self.spool,read_private(self.head,MAX_HEAD),self.aad+b":head")
        if (type(head) is not dict or set(head)!={"version","segments"} or type(head["version"]) is not int
                or head["version"]!=1 or type(head["segments"]) is not list
                or len(head["segments"])>MAX_SEGMENTS
                or any(type(d) is not str or not HEX.fullmatch(d) for d in head["segments"])):
            raise Rejected("Invalid encrypted history head")
        return head["segments"]

    def write_head(self, hashes):
        blob=self.seal({"version":1,"segments":hashes},b":head")
        if len(blob)>MAX_HEAD:
            raise Rejected("History head limit")
        fd,tmp=tempfile.mkstemp(prefix=".history-head-",dir=self.directory)
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(blob);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.head)
            sync_dir(self.directory)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)

    def read_segment(self, seq, previous, today):
        blob=read_private(self.path(seq),MAX_SEGMENT)
        value=decrypt(self.spool,blob,self.aad+b":segment:"+str(seq).encode())
        if (type(value) is not dict or set(value)!={"version","sequence","previous","packet"}
                or type(value["version"]) is not int or value["version"]!=1
                or type(value["sequence"]) is not int or value["sequence"]!=seq
                or value["previous"]!=previous):
            raise Rejected("History sequence mismatch")
        rows=_validated(value["packet"],today)
        if not 1<=len(rows)<=SEGMENT_ROWS:
            raise Rejected("History segment limit")
        return hashlib.sha256(blob).hexdigest(),rows

    def checked(self, today=None, *, recover=False):
        # A previously committed head must always be present; never reconstruct
        # a missing head from an untrusted subset of files.
        if not os.path.lexists(self.head):
            if any(self.directory.glob("segment-*.enc")):
                raise Rejected("History head missing; preserve encrypted segments")
            if not recover:
                raise Rejected("History not initialized")
            write_new(self.head,self.seal({"version":1,"segments":[]},b":head"))
        hashes=self.load_head()
        names={p.name for p in self.directory.glob("segment-*.enc")}
        expected={self.path(i).name for i in range(1,len(hashes)+1)}
        extra=names-expected
        if not expected<=names or extra not in (set(),{self.path(len(hashes)+1).name}):
            raise Rejected("Missing or unexpected history segments")
        rows={};previous=ZERO
        for i,digest in enumerate(hashes,1):
            actual,part=self.read_segment(i,previous,today)
            if actual!=digest or set(part)&set(rows):
                raise Rejected("History integrity or duplicate identity failure")
            if len(rows)+len(part)>MAX_HISTORY_ROWS:
                raise Rejected("History observation capacity reached")
            rows.update(part);previous=actual
        if extra:
            if not recover or len(hashes)>=MAX_SEGMENTS:
                raise Rejected("Uncommitted history segment; recovery required")
            # A crash may occur after segment fsync but before head replacement.
            # Only one authenticated successor is recoverable, with no duplicates.
            actual,part=self.read_segment(len(hashes)+1,previous,today)
            if set(part)&set(rows):
                raise Rejected("Conflicting uncommitted history segment")
            if len(rows)+len(part)>MAX_HISTORY_ROWS:
                raise Rejected("History observation capacity reached")
            hashes=[*hashes,actual];rows.update(part)
            self.write_head(hashes)
        return hashes,rows

    def lock(self):
        fd=os.open(self.directory/"history.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        try:
            info=os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink!=1:
                raise Rejected("Invalid history lock")
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return fd
        except Exception:
            os.close(fd);raise

    def append(self, packet, today=None):
        incoming=_validated(packet,today)
        fd=self.lock()
        try:
            hashes,prior=self.checked(today,recover=True)
            for identity,row in incoming.items():
                if identity in prior and prior[identity]!=row:
                    raise Rejected("Conflicting history identity; original retained")
            new=[incoming[i] for i in sorted(incoming) if i not in prior]
            required=(len(new)+SEGMENT_ROWS-1)//SEGMENT_ROWS
            if len(hashes)+required>MAX_SEGMENTS or len(prior)+len(new)>MAX_HISTORY_ROWS:
                raise Rejected("History segment capacity reached; preserve all records")
            for offset in range(0,len(new),SEGMENT_ROWS):
                seq=len(hashes)+1
                value={"version":1,"sequence":seq,"previous":hashes[-1] if hashes else ZERO,
                       "packet":{"schema_version":5,"currency":"INR","entries":new[offset:offset+SEGMENT_ROWS]}}
                blob=self.seal(value,b":segment:"+str(seq).encode())
                if len(blob)>MAX_SEGMENT:
                    raise Rejected("History segment too large")
                write_new(self.path(seq),blob)
                hashes=[*hashes,hashlib.sha256(blob).hexdigest()]
                self.write_head(hashes)
            return {"segments":len(hashes),"observations":len(prior)+len(new),"added":len(new)}
        except Rejected:
            raise
        except Exception:
            raise Rejected("Encrypted history unavailable; existing records retained") from None
        finally:
            os.close(fd)

    def verify(self,today=None):
        fd=self.lock()
        try:
            hashes,rows=self.checked(today)
            return {"segments":len(hashes),"observations":len(rows)}
        except Exception:
            raise Rejected("History verification failed") from None
        finally:os.close(fd)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("append","verify"))
    parser.add_argument("--history",required=True,type=Path)
    args=parser.parse_args()
    try:
        if os.environ.get("ATLAS_FINANCE_SOURCE_PREVIEW")!="synthetic":
            raise Rejected("Synthetic preview required")
        root=Path(os.environ["ATLAS_FINANCE_SPOOL_DIR"])
        private_directory(root)
        spool=ObservationSpool(root,base64.b64decode(os.environ["ATLAS_FINANCE_SPOOL_KEY"],validate=True),
                               os.environ["ATLAS_FINANCE_RECIPIENT_HASH"])
        history=History(args.history,spool)
        if args.action=="append":
            with spool.locked():
                if not spool.path.is_file():
                    raise Rejected("No observation archive")
                result=history.append(spool.load())
        else:result=history.verify()
        print(json.dumps(result,separators=(",",":")));return 0
    except Exception:
        print("Encrypted history action rejected; existing records retained",file=sys.stderr);return 1

if __name__=="__main__":raise SystemExit(main())
