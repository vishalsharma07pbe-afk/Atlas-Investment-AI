"""Explicit local-model preview setup. Never pulls a model or reads private finance data."""
import argparse
import os
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]


def validate_config(env):
    image=env.get("ATLAS_LOCAL_MODEL_IMAGE","")
    model=env.get("ATLAS_LOCAL_MODEL","")
    folder=env.get("ATLAS_LOCAL_MODEL_DIR","")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./:_-]*@sha256:[a-f0-9]{64}",image):
        raise ValueError("Provide an approved image pinned by SHA-256 digest")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}",model):
        raise ValueError("Provide an installed model name")
    if not folder or not Path(folder).is_absolute():
        raise ValueError("Provide an absolute model storage directory")
    p=Path(folder)
    if p.is_symlink() or not p.is_dir() or any((p/x).is_symlink() or not (p/x).is_dir() for x in ("blobs","manifests")):
        raise ValueError("Use an existing model-only directory with blobs and manifests")
    return image


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-approved-model",action="store_true")
    args=parser.parse_args()
    if not args.confirm_approved_model:
        parser.error("Confirm the pinned model image, model license and synthetic-data preview")
    try:
        image=validate_config(os.environ)
        subprocess.run(["docker","image","inspect",image],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        subprocess.run(["docker","compose","-f","docker-compose.private-finance-ai.yml","config","--quiet"],cwd=ROOT,check=True)
        subprocess.run(["docker","compose","-f","docker-compose.private-finance-ai.yml","up","-d","--build"],cwd=ROOT,check=True)
    except (ValueError, OSError, subprocess.CalledProcessError):
        print("Local model preview not started. Check the approved installed image and model configuration.")
        return 1
    print("Local model preview: http://127.0.0.1:5182/private-finance.html")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
