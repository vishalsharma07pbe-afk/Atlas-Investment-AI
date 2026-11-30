#!/usr/bin/env python3
"""Commit-bound manifest for static-only native package; signature is separate."""
import argparse, hashlib, json, pathlib, re, sys
def require(ok):
 if not ok: raise ValueError("PACKAGE_IDENTITY_MISMATCH")
def inventory(app,commit,arch,mode):
 require(re.fullmatch(r"[0-9a-f]{40}",commit) and arch in ("arm64","x86_64") and mode in ("synthetic-preview","developer-signed-preview"))
 root=app/"Contents/Resources/web"
 require(root.is_dir() and not root.is_symlink() and {x.name for x in root.iterdir()}=={"private-finance.html","assets"})
 out={}
 total=0
 for path in root.rglob("*"):
  require(not path.is_symlink())
  if path.is_dir():require(path==root/"assets");continue
  require(path.is_file())
  name=path.relative_to(root).as_posix()
  require(name=="private-finance.html" or re.fullmatch(r"assets/[-A-Za-z0-9_]+\.(js|css)",name))
  total+=path.stat().st_size;require(total<=40_000_000)
  out[name]=hashlib.sha256(path.read_bytes()).hexdigest()
 require(len(out)>1 and "private-finance.html" in out)
 html=(root/"private-finance.html").read_text()
 require("connect-src 'none'" in html and "atlas-private-local-ai" not in html)
 links=app/"Contents/Resources/public-links.json"
 require(links.is_file() and not links.is_symlink() and links.stat().st_size<=100000)
 values=json.loads(links.read_text());require(isinstance(values,list) and 1<=len(values)<=500 and len(set(values))==len(values) and all(isinstance(v,str) and v.startswith("https://") and len(v)<2048 for v in values))
 return {"version":1,"commit":commit,"architecture":arch,"bundle":"local.atlas.private-preview","mode":mode,"web_sha256":out,"public_links_sha256":hashlib.sha256(links.read_bytes()).hexdigest()}
def main():
 p=argparse.ArgumentParser();p.add_argument("action",choices=["write","verify"]);p.add_argument("app",type=pathlib.Path);p.add_argument("commit");p.add_argument("arch");p.add_argument("mode");a=p.parse_args()
 try:
  manifest=a.app/"Contents/Resources/release-identity.json"
  data=inventory(a.app,a.commit,a.arch,a.mode)
  if a.action=="write":
   with manifest.open("x") as f:json.dump(data,f,sort_keys=True,separators=(",",":"))
  else:
   require(manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size<100000)
   require(json.loads(manifest.read_text())==data)
  print("Native package identity and static asset hashes verified")
 except (OSError,ValueError,TypeError):print("Native package identity rejected",file=sys.stderr);return 1
 return 0
if __name__=="__main__":sys.exit(main())
