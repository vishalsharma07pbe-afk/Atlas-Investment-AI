#!/usr/bin/env python3
"""Generate a CANDIDATE fund-closures file for the owner to review. Not run in CI, not scheduled.

Reads AMFI's public NAVAll listing and AMFI's historical NAV report for one date per comparison
window (1, 2, 3 and 5 years back), then lists schemes that were listed at a window start and are
no longer listed. Needs --fetch to touch the network. At most 5 requests (plus up to 3 weekday
retries per window if a report is empty), at least 8 seconds apart, no parallelism, no retry on
errors. Writes only a candidate (authorization_attested false, attested_on null): the loader
ignores it until the owner reviews it and attests it. It never writes fund-closures.json.

Offline use: --current-file PATH --snapshot YEARS=YYYY-MM-DD:PATH [...]
"""
import argparse,json,sys,time,urllib.request
from datetime import date,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"intelligence"))
from app import fund_closures_candidate as cand  # noqa: E402

NAVALL="https://portal.amfiindia.com/spages/NAVAll.txt"
HISTORY="https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={d}&todt={d}"
MIN_GAP_SECONDS=8
MIN_SCHEMES=1000
_last=[0.0]

def fetch(url):
    wait=MIN_GAP_SECONDS-(time.monotonic()-_last[0])
    if wait>0:time.sleep(wait)
    request=urllib.request.Request(url,headers={"User-Agent":"research-candidate-generator"})
    try:
        with urllib.request.urlopen(request,timeout=90) as response:
            if response.status!=200:raise SystemExit(f"HTTP {response.status} from {url.split('?')[0]}")
            return response.read(40_000_000).decode("utf-8",errors="replace")
    finally:
        _last[0]=time.monotonic()

def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out",required=True,type=Path,help="candidate file to write (must not be named fund-closures.json)")
    ap.add_argument("--fetch",action="store_true",help="allow read-only public requests to AMFI")
    ap.add_argument("--current-file",type=Path);ap.add_argument("--snapshot",action="append",default=[])
    args=ap.parse_args()
    if args.out.name=="fund-closures.json" or args.out.exists():sys.exit("Refusing: choose a new file name, not fund-closures.json and not an existing file.")
    if not args.fetch and not (args.current_file and args.snapshot):sys.exit("Nothing to do: pass --fetch, or --current-file with --snapshot.")
    text=args.current_file.read_text(errors="replace") if args.current_file else fetch(NAVALL)
    current,stats=cand.parse_listing(text)
    if len(current)<MIN_SCHEMES or stats["latest_date"] is None:sys.exit("Current listing looks incomplete; stopping.")
    current_date=stats["latest_date"]
    snapshots={}
    if args.snapshot:
        for spec in args.snapshot:
            years,rest=spec.split("=",1);day,path=rest.split(":",1)
            schemes,s=cand.parse_listing(Path(path).read_text(errors="replace"))
            snapshots[int(years)]=(date.fromisoformat(day),schemes,s["unclassified_categories"])
    else:
        for years in cand.WINDOW_YEARS:
            day=cand.snapshot_target(current_date,years)
            for _ in range(4):
                schemes,s=cand.parse_listing(fetch(HISTORY.format(d=day.strftime("%d-%b-%Y"))))
                if len(schemes)>=MIN_SCHEMES and s["most_common_date"]==day:break
                day=cand.snapshot_target(day-timedelta(days=1),0)
            else:sys.exit(f"No usable AMFI report near {years} years back; stopping without a candidate.")
            snapshots[years]=(day,schemes,s["unclassified_categories"])
    candidate,result=cand.build_candidate(current,current_date,snapshots,stats["unclassified_codes"])
    args.out.write_text(json.dumps(candidate,indent=1)+"\n")
    print(json.dumps({"written":str(args.out),"current_listing_date":current_date.isoformat(),**result},indent=1))
    print("Candidate only: review it, then set authorization_attested true and attested_on to today to use it.")

if __name__=="__main__":main()
