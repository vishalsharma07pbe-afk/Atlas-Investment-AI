"""Builds a CANDIDATE fund-closures.json from AMFI listings. Pure functions, no network.

A scheme is a candidate when it is in the AMFI NAV report for a window-start date and is absent
from the current AMFI NAVAll listing. AMFI's reports do not say whether it closed, matured or
merged, so the event is NO_LONGER_LISTED and nothing is inferred. The candidate is not valid
until the owner reviews it, sets authorization_attested true and fills attested_on.
"""
from datetime import date,datetime,timedelta
import re
from .fund_closures import VERSION,WINDOW_YEARS,normalize_category

SOURCE_URL="https://www.amfiindia.com/net-asset-value/nav-download"
_PLANS={"DIRECT":"DIRECT","DIRECT PLAN":"DIRECT","REGULAR":"REGULAR","REGULAR PLAN":"REGULAR"}
_OPTIONS={"GROWTH":"GROWTH","GROWTH OPTION":"GROWTH","IDCW":"IDCW","IDCW OPTION":"IDCW"}   # same mapping as AmfiFeedService

def _day(text):
    return datetime.strptime(text.strip(),"%d-%b-%Y").date()

def parse_listing(text:str):
    """Returns (schemes, stats). schemes: code -> {category,plan,option} for rows with an explicit
    plan and option, exactly as the comparison would classify them. Other rows are counted, not used.
    Handles the NAVAll layout and the historical-report layout (detected from the header line)."""
    history=False;category="";schemes={};rows=0;unclassified=0;dates={};loose=set();loose_category={}
    for raw in text.splitlines():
        line=raw.strip()
        if not line:continue
        if ";" not in line:
            if line.endswith("Mutual Fund"):continue
            if "Scheme" in line or "Open Ended" in line or "Close Ended" in line:category=normalize_category(line)
            continue
        parts=[p.strip() for p in line.split(";")]
        if parts[0]=="Scheme Code":history=len(parts)>2 and parts[1]=="Scheme Name";continue
        if len(parts) not in (6,8) or not parts[0].isdigit():continue
        rows+=1
        try:dates[_day(parts[-1])]=dates.get(_day(parts[-1]),0)+1
        except ValueError:continue
        code=int(parts[0])
        if len(parts)!=8:unclassified+=1;loose.add(code);loose_category[code]=category;continue
        plan_text,option_text=(parts[2],parts[3]) if history else (parts[4],parts[5])
        plan=_PLANS.get(plan_text.upper());option=_OPTIONS.get(option_text.upper())
        if not category or plan is None or option is None or not 1<=code<=999999999 or code in schemes:
            unclassified+=1;loose.add(code);loose_category.setdefault(code,category);continue
        schemes[code]={"category":category,"plan":plan,"option":option}
    latest=max(dates) if dates else None
    common=max(dates,key=dates.get) if dates else None
    return schemes,{"rows":rows,"classified":len(schemes),"unclassified":unclassified,"unclassified_codes":loose,"unclassified_categories":loose_category,"latest_date":latest,"most_common_date":common}

def snapshot_target(current:date,years:int)->date:
    """The weekday on or before the same calendar date `years` earlier. Holidays are the caller's problem."""
    try:day=current.replace(year=current.year-years)
    except ValueError:day=current.replace(year=current.year-years,day=28)
    while day.weekday()>=5:day-=timedelta(days=1)
    return day

def build_candidate(current:dict,current_date:date,snapshots:dict,current_unclassified=frozenset()):
    """snapshots: years -> (snapshot_date, schemes dict[, unclassified codes]). `current_unclassified` are codes
    listed today without an explicit plan and option. Returns (candidate, stats). Schemes that left the listing but
    had no explicit plan or option cannot be placed in a cohort; they are counted in stats, never guessed."""
    entries={};per_window={};by_category={}   # the third snapshot element may be a dict code -> category
    for years in sorted(snapshots):
        if years not in WINDOW_YEARS:raise ValueError("WINDOW")
        day,schemes=snapshots[years][:2]
        loose=snapshots[years][2] if len(snapshots[years])>2 else {}
        gone=[c for c in schemes if c not in current and c not in current_unclassified]
        unplaced=[c for c in loose if c not in current and c not in current_unclassified]
        for c in unplaced:
            cat=loose.get(c) if isinstance(loose,dict) else None
            if cat:by_category[(cat,years)]=by_category.get((cat,years),0)+1
        per_window[years]={"snapshot_date":day.isoformat(),"listed_then":len(schemes),"no_longer_listed":len(gone),
            "no_longer_listed_but_not_placeable":len(unplaced)}
        for code in gone:
            meta=schemes[code]
            row=entries.setdefault(code,{"scheme_code":code,"event":"NO_LONGER_LISTED","merged_into_code":None,
                "category":meta["category"],"plan":meta["plan"],"option":meta["option"],"listed_in_years":[],
                "source_url":SOURCE_URL,"source_title":""})
            row["listed_in_years"].append(years)
    titles=", ".join(f"{snapshots[y][0].isoformat()}" for y in sorted(snapshots))
    for row in entries.values():
        row["source_title"]=f"AMFI NAV reports for {titles} compared with AMFI NAVAll {current_date.isoformat()}"
    candidate={"schema":VERSION,"authorization_attested":False,"attested_on":None,
        "current_listing_date":current_date.isoformat(),
        "snapshots":[{"years":y,"date":snapshots[y][0].isoformat()} for y in sorted(snapshots)],
        "unplaced_no_longer_listed":[{"category":k[0],"years":k[1],"count":n} for k,n in sorted(by_category.items())],
        "entries":[entries[c] for c in sorted(entries)]}
    return candidate,{"candidate_entries":len(entries),"windows":per_window}
