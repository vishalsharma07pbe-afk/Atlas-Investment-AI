"""Bounded, owner-run incremental mail test collector.
A durable archive is committed before its received-time checkpoint. Cursors
are not evidence of complete mailbox history; late relabeling older than the
overlap requires an explicit backfill. No raw message or provider ID is stored.
"""
from __future__ import annotations
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
try:
    from .finance_observation_spool import ObservationSpool,merge_packets,Rejected
    from .finance_message_publisher import collect_diagnosed,publish,SourceWindowLimit,checked_scan_counts
    from .finance_source_local_publish import publish_local,PublicationRejected
    from .finance_source_enrollment import source_scope,source_token
except ImportError:
    from finance_observation_spool import ObservationSpool,merge_packets,Rejected
    from finance_message_publisher import collect_diagnosed,publish,SourceWindowLimit,checked_scan_counts
    from finance_source_local_publish import publish_local,PublicationRejected
    from finance_source_enrollment import source_scope,source_token

DAY=86400
MAX_WINDOW=7*DAY
OVERLAP=2*DAY
MAX_STATE=32768
def backoff(failures):
    return min(3600,60*(2**min(6,failures-1)))

class SourceSync:
    def __init__(self,spool,config,start,now,namespace=None):
        if type(config) is not dict or not config or set(config)-{"gmail","outlook"} or type(start) is not int or not 946684800<=start<=now or now-start>5*366*DAY:
            raise Rejected("Choose an explicit bounded mail backfill start")
        self.spool=spool
        self.config=config
        self.scope={p:source_scope(p,c) for p,c in config.items()}
        self.start=start
        if namespace is not None and (namespace not in ("gmail","outlook") or set(config)!={namespace}):
            raise Rejected("Invalid source checkpoint namespace")
        self.path=spool.directory/("source-checkpoints.enc" if namespace is None else "source-checkpoints-"+namespace+".enc")
        self.aad=spool.aad+b":source-checkpoints.v1"+(b"" if namespace is None else b":"+namespace.encode("ascii"))
    def empty(self):
        return {"version":1,"start":self.start,"scope":self.scope,"sources":{p:{"through":self.start,"lastSuccess":0,"failures":0,"nextRetry":0,"lastScan":None} for p in self.config},"publishedDigest":None,"publishedAt":0,"publishFailures":0,"publishRetry":0}
    def checked(self,x):
        template=self.empty()
        if type(x) is not dict or set(x)!=set(template) or x["version"]!=1 or x["scope"]!=self.scope or x["start"]!=self.start or type(x["sources"]) is not dict or set(x["sources"])!=set(self.config):
            raise Rejected("Source selection or backfill changed; explicit migration required")
        def integer(n,minimum=0,maximum=4102444800):
            return type(n) is int and minimum<=n<=maximum
        for row in x["sources"].values():
            # Preserve older encrypted checkpoints; add only aggregate diagnostics.
            if type(row) is dict and set(row)=={"through","lastSuccess","failures","nextRetry"}:
                row["lastScan"]=None
            if type(row) is not dict or set(row)!={"through","lastSuccess","failures","nextRetry","lastScan"} or not integer(row["through"],self.start) or not integer(row["lastSuccess"]) or not integer(row["failures"],0,1000000) or not integer(row["nextRetry"]):
                raise Rejected("Invalid source checkpoint")
            if row["lastScan"] is not None:checked_scan_counts(row["lastScan"])
        d=x["publishedDigest"]
        if d is not None and (not isinstance(d,str) or len(d)!=64 or any(c not in "0123456789abcdef" for c in d)):
            raise Rejected("Invalid publication digest")
        if not integer(x["publishedAt"]) or not integer(x["publishFailures"],0,1000000) or not integer(x["publishRetry"]):
            raise Rejected("Invalid publication checkpoint")
        return x
    def load(self):
        try:
            fd=os.open(self.path,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return self.empty()
        try:
            with os.fdopen(fd,"rb") as f:
                info=os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_nlink != 1:
                    raise Rejected("Invalid source checkpoint permissions")
                data=f.read(MAX_STATE+29)
            if len(data)<28 or len(data)>MAX_STATE+28 or not self.spool.path.exists():
                raise Rejected("Archive missing or checkpoint invalid")
            return self.checked(json.loads(self.spool.cipher.decrypt(data[:12],data[12:],self.aad)))
        except Exception:
            raise Rejected("Encrypted source checkpoints unavailable; preserve archive and investigate") from None
    def save(self,state):
        clear=json.dumps(self.checked(state),separators=(",",":")).encode()
        if len(clear)>MAX_STATE:
            raise Rejected("Checkpoint too large")
        nonce=os.urandom(12);data=nonce+self.spool.cipher.encrypt(nonce,clear,self.aad)
        fd,tmp=tempfile.mkstemp(prefix=".checkpoints-",dir=self.spool.directory)
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,self.path)
            dfd=os.open(self.spool.directory,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(dfd)
            finally:os.close(dfd)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    def cycle(self,now,collector,publisher,today=None,*,retry_publication_only=False):
        if type(now) is not int or now<self.start or now>4102440000:
            raise Rejected("Invalid scan clock")
        with self.spool.locked():
            state=self.load()
            packet=self.spool.load(today)
            # Create the archive even if the first bounded scan is empty.
            if not self.spool.path.exists():
                self.spool.save(packet,today)
            for provider,row in state["sources"].items():
                if retry_publication_only or row["nextRetry"]>now or row["through"]>=now:
                    continue
                # Overlap the already committed interval. At least one hour of
                # forward progress; split only the new portion on a cap error.
                old=row["through"]
                begin=max(self.start,old-OVERLAP)
                end=min(now,begin+MAX_WINDOW)
                if end<=old:continue
                try:
                    while True:
                        try:
                            incoming=collector(provider,self.config[provider],(begin,end))
                            break
                        except SourceWindowLimit:
                            if end-old<=3600:
                                raise
                            end=old+max(3600,(end-old)//2)
                    counts=None
                    if type(incoming) is tuple and len(incoming)==2:
                        incoming,counts=incoming
                        counts=checked_scan_counts(counts)
                    merged=merge_packets(packet,incoming,today)
                    self.spool.save(merged,today)
                    packet=merged
                    previous=dict(row)
                    row.update(through=end,lastSuccess=now,failures=0,nextRetry=0,lastScan=counts)
                    try:self.save(state)
                    except Exception:
                        row.update(previous)
                        raise
                except Exception:
                    # Never advance a checkpoint for a failed/partial scan.
                    row["through"]=old
                    row["failures"]=min(1000000,row["failures"]+1)
                    row["nextRetry"]=now+backoff(row["failures"])
                    self.save(state)
            digest=hashlib.sha256(json.dumps(packet,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            publication_error=None
            if packet["entries"] and (retry_publication_only or state["publishRetry"]<=now) and (retry_publication_only or state["publishedDigest"]!=digest or now-state["publishedAt"]>=DAY):
                try:
                    publisher(packet)
                    state.update(publishedDigest=digest,publishedAt=now,publishFailures=0,publishRetry=0)
                except Exception as error:
                    publication_error=error.stage if isinstance(error,PublicationRejected) else "PUBLICATION_REJECTED"
                    state["publishFailures"]=min(1000000,state["publishFailures"]+1)
                    state["publishRetry"]=now+backoff(state["publishFailures"])
                self.save(state)
            return {"sources":{p:dict(r) for p,r in state["sources"].items()},"retained":len(packet["entries"]),"publicationPending":bool(packet["entries"]) and state["publishedDigest"]!=digest,"publishRetry":state["publishRetry"],"publicationError":publication_error}

def main():
    parser=argparse.ArgumentParser(description="ATLAS isolated incremental mail preview")
    parser.add_argument("--loop",action="store_true",help="Run until stopped; one bounded scan per source per interval")
    args=parser.parse_args()
    try:
        if os.environ.get("ATLAS_FINANCE_SOURCE_PREVIEW")!="synthetic" or os.environ.get("ATLAS_FINANCE_SOURCE_OAUTH_PREVIEW")!="approved-test-account":
            raise Rejected("Explicit synthetic/test-account preview required")
        config=json.loads(Path(os.environ["ATLAS_FINANCE_SOURCE_CONFIG"]).read_text(encoding="utf-8"))
        key=base64.b64decode(os.environ["ATLAS_FINANCE_EVENT_KEY"],validate=True)
        recipient=os.environ["ATLAS_FINANCE_RECIPIENT_HASH"]
        spool=ObservationSpool(os.environ["ATLAS_FINANCE_SPOOL_DIR"],base64.b64decode(os.environ["ATLAS_FINANCE_SPOOL_KEY"],validate=True),recipient)
        from zoneinfo import ZoneInfo
        start=int(dt.datetime.combine(dt.date.fromisoformat(os.environ["ATLAS_FINANCE_BACKFILL_FROM"]),dt.time.min,ZoneInfo("Asia/Kolkata")).timestamp())
        runner=SourceSync(spool,config,start,int(time.time()))
        def scan(provider,settings,window):
            return collect_diagnosed({provider:settings},key,{provider:source_token(provider,settings)},received_range=window)
        def send(packet):
            return publish_local(os.environ["ATLAS_FINANCE_ORIGIN"],os.environ["ATLAS_FINANCE_PUBLISHER_TOKEN"],packet,expected_recipient=recipient)
        while True:
            result=runner.cycle(int(time.time()),scan,send)
            # Only counts and coarse status, never source IDs, messages or tokens.
            print(json.dumps(result,separators=(",",":")),flush=True)
            if not args.loop:return 0
            time.sleep(300)
    except KeyboardInterrupt:return 0
    except Exception:
        print("Incremental source preview rejected; archive retained",file=sys.stderr)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
