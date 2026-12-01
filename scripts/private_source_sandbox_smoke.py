#!/usr/bin/env python3
"""Disposable macOS worker isolation check, no installed LaunchAgent or real data."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from private_source_sandbox import SANDBOX, probe, worker_python
from private_source_agent import agent_configuration
from private_sanitized_source import SUFFIX

def main():
    with tempfile.TemporaryDirectory(prefix="atlas-worker-ci-") as tmp:
        root=Path(tmp).resolve()
        source,out,work=[root/n for n in ("source","out","work")]
        for path in (source,out,work):path.mkdir(mode=0o700)
        row={"id":"00000000-0000-4000-8000-000000000001","date":"2025-01-01","paise":12345,"kind":"Expense","method":"UPI","category":"Food","source":"Sanitized statement","status":"Confirmed","confidence":"Reported"}
        batch=source/("synthetic"+SUFFIX)
        batch.write_text(json.dumps({"schema_version":2,"currency":"INR","entries":[row]}));batch.chmod(0o600)
        for name in ("private_source_agent.py","private_sanitized_source.py","private_encrypted_inbox.py","private_source_sandbox.py"):
            dest=work/name;dest.write_bytes(Path(__file__).with_name(name).read_bytes());dest.chmod(0o600)
        python=worker_python(sys.executable)
        sb=work/"worker.sb";sb.write_text(probe(python,source,out,work,synthetic_diagnostics=True));sb.chmod(0o600)
        target=out/("combined"+SUFFIX)
        config=agent_configuration(python,work/"private_source_agent.py",source,target,work/"status.json",60,sandbox_profile=sb)
        subprocess.run(config["ProgramArguments"],check=True,timeout=30,cwd=config["WorkingDirectory"])
        assert json.loads(target.read_text())["entries"]==[row]
        assert json.loads((work/"status.json").read_text())["state"]=="UPDATED"
        print("Synthetic macOS worker file and network isolation probe passed")
if __name__=="__main__":main()
