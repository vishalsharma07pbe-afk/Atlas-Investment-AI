"""Automatic bounded public strategy replay cache, independent of current picks."""
from contextlib import closing
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import json
from .market_client import backend_json
from . import nse_listing_dates
from .strategy_validation import replay, WINDOWS, attach_market_benchmark
from .horizon_research import VERSION
from .automatic_company_evidence import cached_action_reports, cached_action_events
from .corporate_action_normalization import reported_crossings, archived_crossings
from .replay_evidence import (VERSION as EVIDENCE_VERSION, exact_isin, fingerprint,
    full_manifest, corporate_action_status, revision_audit, session_audit, listing_audit, DAILY_SPECIAL_MATCH)
CACHE_VERSION = VERSION + ':' + EVIDENCE_VERSION + ':market-price-index-v1:signal-regime-v1:chronological-folds-v1:execution-proxy-v1:full-provenance-v1:session-continuity-v1:listing-evidence-v1:scoped-action-v1:provider-action-and-rotation-v1:multi-strategy-v5-period-diagnostics'

IST=ZoneInfo("Asia/Kolkata")
DESCRIPTIVE_WINDOW=316
HOLDOUT_REVIEW_VERSION="QSA-HOLDOUT-RECOVERY-1"

def recent_calendar_window(payload,calendar,exchange,today):
    """Predeclared latest 316 observations, not a search for a winning window.
    The full audit stays blocked; this separate descriptive lane never supplies
    matched candidate qualification, bracket or strict FIP replay.
    """
    rows=payload.get("candles")
    if not isinstance(rows,list) or len(rows)<=DESCRIPTIVE_WINDOW:return None
    recent=[r for r in rows if isinstance(r,dict) and isinstance(r.get("trade_date"),str) and r["trade_date"]<today.isoformat()]
    if len(recent)<=DESCRIPTIVE_WINDOW:return None
    subset={**payload,"candles":recent[-DESCRIPTIVE_WINDOW:]}
    manifest=full_manifest(subset["candles"],today)
    if manifest is None:return None
    continuity=session_audit(manifest,calendar,exchange,today,official_special=True)
    if continuity["status"] not in ("STORED_SESSIONS_MATCHED",DAILY_SPECIAL_MATCH):return None
    return subset,manifest,continuity
def _table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS strategy_validation(
        exchange TEXT NOT NULL, instrument_id INTEGER NOT NULL, symbol TEXT NOT NULL,
        methodology TEXT NOT NULL, attempted_at TEXT NOT NULL,status TEXT NOT NULL,payload TEXT,
        PRIMARY KEY(exchange,instrument_id))""")
    # Persist the actual selection order independently of attempt timestamps.
    db.execute("""CREATE TABLE IF NOT EXISTS strategy_replay_rotation(
        exchange TEXT PRIMARY KEY, selection_basis TEXT NOT NULL)""")

def replay_section_usable(section):
    # A corporate-action-invalidated broad ranking is not publishable, but
    # its exact identity hints can schedule an independent full-history audit.
    # Never use other failed/stale sections or mark the source READY.
    return section.get("status")=="READY" or (
        section.get("status")=="STALE" and section.get("error_code")=="NEW_REPORTED_ACTION_RESCAN_REQUIRED")


def _ready_hints(snapshot,exchange,today):
    """Bounded public adjusted-history hints; identity is verified separately."""
    for section in snapshot.get("sections",[]):
        if section.get("section")!=exchange or not replay_section_usable(section):
            continue
        result=section.get("result") or {}
        rows=result.get("replay_research_universe")
        count=result.get("eligible_count")
        if not isinstance(rows,list) or type(count) is not int or not 0<=len(rows)<=count<=20000:
            return {}
        ids={}
        seen=set()
        for row in rows:
            if not isinstance(row,dict) or type(row.get("id")) is not int or row["id"] in seen:
                return {}
            i=row["id"]
            seen.add(i)
            if i<=0 or row.get("exchange")!=exchange or not exact_isin(row.get("isin")):
                continue
            try:
                age=(today-date.fromisoformat(row["as_of"])).days
                if 1<=age<=4:
                    ids[i]=(row["isin"],row["as_of"])
            except (ValueError,KeyError,TypeError):
                continue
        return ids
    return {}


def _ready_observations(snapshot,exchange,registry,today):
    return {i:as_of for i,(isin,as_of) in _ready_hints(snapshot,exchange,today).items()
            if i in registry and registry[i]["isin"]==isin}


def _registry_identity(row,exchange):
    return (isinstance(row,dict) and type(row.get("id")) is int and row["id"]>0
        and row.get("active") is True and row.get("listing_status")=="ACTIVE"
        and row.get("series")=="EQ" and row.get("exchange")==exchange
        and row.get("instrument_type") in ("EQUITY","EQ","STOCK") and exact_isin(row.get("isin")))


def _supplement_ready_registry(snapshot,exchange,registry,today,instant,loader,attempted=None,*,preferred=()):
    """Resolve broad-scan hints omitted by the legacy turnover-ranked 200 rows.
    Read only local keyset pages, retain exact active identities, and never
    expand the general rotation pool with unrelated rows. Bound each job.
    """
    from urllib.parse import urlencode
    hints=_ready_hints(snapshot,exchange,today)
    missing=set(hints)-set(registry)
    attempted=attempted or {}
    preferred=set(preferred)
    for _ in range(10):
        if not missing:break
        # Starting at the smallest ID every job permanently hid later ready
        # listings once ten pages were exhausted. Reuse the durable audit
        # attempt timestamps: never-audited and oldest work goes first.
        cursor=min(missing,key=lambda i:(i not in preferred,attempted.get(i,""),i))-1
        try:
            page=loader("/api/v1/market-data/discovery-universe-page?"+urlencode({
                "exchange":exchange,"afterId":cursor,"cutoff":instant.isoformat()}))
        except Exception:
            break
        if not isinstance(page,list) or not page or len(page)>200:break
        ids=[r.get("id") if isinstance(r,dict) else None for r in page]
        if any(type(i) is not int or i<=cursor for i in ids) or ids!=sorted(set(ids)):break
        for row in page:
            i=row["id"]
            if i in missing and _registry_identity(row,exchange) and row["isin"]==hints[i][0]:
                registry[i]=row
        missing={i for i in missing if not cursor<i<=ids[-1]}


def _ready_ids(snapshot,exchange,registry,today):
    return set(_ready_observations(snapshot,exchange,registry,today))


def _payload(row):
    try:
        value=json.loads(row["payload"] or "{}")
        return value if isinstance(value,dict) else {}
    except (ValueError,TypeError,KeyError):
        return {}


def _holdout_recovery_ids(existing,hints,listing_capture,instant,today):
    """One-time scheduling hints; all current evidence is revalidated on refresh."""
    items=listing_capture.get("items") or {}
    result=set()
    for i,(isin,_) in hints.items():
        row=existing.get(i)
        if row is None or row["status"]!="HISTORICAL_REPLAY_ONLY" or row["methodology"]!=CACHE_VERSION:
            continue
        p=_payload(row)
        context=p.get("official_listing_context")
        if (p.get("holdout_review_version")==HOLDOUT_REVIEW_VERSION or p.get("price_model_holdouts")
            or p.get("calendar_basis") not in (None,"DAILY_OFFICIAL_SPECIAL_SESSIONS")
            or p.get("isin")!=isin or not isinstance(context,dict)
            or context.get("isin")!=isin or context.get("symbol")!=row["symbol"]):
            continue
        known=items.get(isin)
        if not isinstance(known,dict) or known.get("symbol")!=row["symbol"] or known.get("listed_on")!=context.get("listed_on"):continue
        try:
            stamp=datetime.fromisoformat(row["attempted_at"])
            as_of=date.fromisoformat(p["as_of"])
            if not instant-timedelta(hours=48)<=stamp<=instant-timedelta(minutes=30) or not 1<=(today-as_of).days<=5:continue
            result.add(i)
        except (ValueError,TypeError,KeyError):continue
    return result


def refresh(snapshot,connect,loader=backend_json,instant=None,*,local_passes=1):
    """One ordinary rotation plus bounded additional adjusted-history audits.
    All extra requests are to the local backend, never an external provider.
    """
    from time import monotonic
    if not snapshot["enabled"]:
        return False
    if type(local_passes) is not int or not 1<=local_passes<=4:
        raise ValueError("INVALID_LOCAL_REPLAY_BATCH")
    instant=instant or datetime.now(timezone.utc)
    today=instant.astimezone(IST).date()
    # At most one permission-gated official CSV request per day; cached failure cooldown survives restarts.
    if any(s.get("section")=="NSE" and replay_section_usable(s) for s in snapshot["sections"]):
        nse_listing_dates.refresh(connect,instant)
    listing_capture=nse_listing_dates.read(connect,instant)
    # Reuse the same completed-session calendar and benchmark within this job.
    # Do not cache failures or individual mutable candle/registry payloads.
    cached={}
    def local_load(path):
        if path.startswith("/api/v1/market-data/strategy-calendar?") or path=="/api/v1/market-data/strategy-benchmark":
            if path not in cached:
                value=loader(path)
                if isinstance(value,dict):cached[path]=value
                return value
            return cached[path]
        return loader(path)
    start=monotonic();observed=False
    for index in range(local_passes):
        if index and monotonic()-start>=75:break
        found,attempted=_refresh_pass(snapshot,connect,local_load,instant,today,listing_capture,ready_only=index>0,prefer_recovery=index==1)
        observed=observed or found
        if not attempted:break
    return observed


def _refresh_pass(snapshot,connect,loader,instant,today,listing_capture,*,ready_only=False,prefer_recovery=False):
    observed=False;attempted=False
    for exchange in ("NSE","BSE"):
        if not any(s["section"]==exchange and replay_section_usable(s) for s in snapshot["sections"]):
            continue
        if ready_only and not _ready_hints(snapshot,exchange,today):
            continue
        try:
            instruments=loader(f"/api/v1/market-data/discovery-universe?exchange={exchange}")
            registry={r["id"]:r for r in instruments if _registry_identity(r,exchange)}
        except Exception:
            continue
        with closing(connect()) as db,db:
            _table(db)
            cached={r["instrument_id"]:r for r in db.execute(
                "SELECT * FROM strategy_validation WHERE exchange=?",(exchange,))}
        attempted_at={i:r["attempted_at"] for i,r in cached.items()}
        recover=_holdout_recovery_ids(cached,_ready_hints(snapshot,exchange,today),listing_capture,instant,today) if exchange=="NSE" else set()
        _supplement_ready_registry(snapshot,exchange,registry,today,instant,loader,attempted_at,
                                   preferred=recover if prefer_recovery else ())
        if not registry:
            continue
        stamp=instant.isoformat()
        with closing(connect()) as db,db:
            _table(db)
            db.execute("BEGIN IMMEDIATE")
            existing={r["instrument_id"]:r for r in db.execute("SELECT * FROM strategy_validation WHERE exchange=?",(exchange,))}
            ready=_ready_observations(snapshot,exchange,registry,today)
            recover=_holdout_recovery_ids(existing,_ready_hints(snapshot,exchange,today),listing_capture,instant,today) & set(ready) if exchange=="NSE" else set()
            def due_now(i):
                previous=existing.get(i)
                if previous is None or previous["methodology"]!=CACHE_VERSION or previous["attempted_at"]<=(instant-timedelta(hours=24)).isoformat():
                    return True
                # A newly observed completed adjusted session invalidates a
                # yesterday replay match; permit one earlier local re-audit.
                # Only advance the target after an attempted refresh, even on
                # failure, and never retry on a same-session hash fluctuation.
                if i not in ready or previous["attempted_at"]>(instant-timedelta(minutes=30)).isoformat():
                    return False
                payload=_payload(previous)
                if payload.get("isin")!=registry[i]["isin"]:
                    return False
                if i in recover and previous["symbol"]==registry[i]["symbol"]:
                    return True
                # Calendar recovery can resolve an existing candidate without
                # a new trading day. Re-audit locally at most every two hours.
                if (previous["status"] in ("HISTORICAL_SESSION_MISMATCH","HISTORICAL_CALENDAR_INCOMPLETE","HISTORICAL_CALENDAR_UNAVAILABLE")
                    or payload.get("calendar_basis")=="FIXED_RECENT_316_DESCRIPTIVE") and previous["attempted_at"]<=(instant-timedelta(hours=2)).isoformat():
                    return True
                # A general rotation may have run before adjusted history
                # became eligible. Promote it once when the exact current
                # validated-history hint first arrives, even on the same day.
                # Persisting selection_observed_date prevents repeated promotion.
                if not payload.get("selection_observed_date") and previous["status"]!="HISTORICAL_REPLAY_ONLY":
                    return True
                attempted=payload.get("selection_observed_date") or payload.get("as_of")
                try:
                    return date.fromisoformat(attempted)<date.fromisoformat(ready[i])
                except (ValueError,TypeError):return False
            due=[r for i,r in registry.items() if due_now(i)]
            if not due:
                continue
            eligible=[r for r in due if r["id"] in ready]
            general=[r for r in due if r["id"] not in ready]
            if ready_only and not eligible:continue
            rotation=db.execute("SELECT selection_basis FROM strategy_replay_rotation WHERE exchange=?",(exchange,)).fetchone()
            last_basis=rotation["selection_basis"] if rotation else None
            # Alternate when both queues are due; never eliminate registry rotation.
            # When the broad ranking was invalidated, prioritize the exact
            # independently rechecked hints over raw general samples. Resume
            # ordinary alternating rotation as soon as the section recovers.
            action_stale=any(s.get("section")==exchange and s.get("status")=="STALE" for s in snapshot["sections"])
            prefer_ready=bool(eligible) and (ready_only or action_stale or not general or last_basis!="VALIDATED_RECENT_HISTORY_HINT")
            pool=eligible if prefer_ready else general
            basis="VALIDATED_RECENT_HISTORY_HINT" if prefer_ready else "GENERAL_REGISTRY_ROTATION"
            preferred=[r for r in pool if r["id"] in recover and existing[r["id"]]["symbol"]==r["symbol"]] if prefer_recovery and prefer_ready else []
            selected=min(preferred or pool,key=lambda r:(existing[r["id"]]["attempted_at"] if r["id"] in existing else "",r["id"]))
            i=selected["id"]
            previous_payload=_payload(existing[i]) if i in existing else {}
            prior_manifest=previous_payload.get("_history_manifest") if previous_payload.get("isin")==selected["isin"] else None
            db.execute("""INSERT INTO strategy_validation VALUES(?,?,?,?,?,'RUNNING',NULL)
                ON CONFLICT(exchange,instrument_id) DO UPDATE SET symbol=excluded.symbol,methodology=excluded.methodology,
                attempted_at=excluded.attempted_at,status='RUNNING',payload=NULL""",(exchange,i,selected["symbol"],CACHE_VERSION,stamp))
            db.execute("""INSERT INTO strategy_replay_rotation(exchange,selection_basis) VALUES(?,?)
                ON CONFLICT(exchange) DO UPDATE SET selection_basis=excluded.selection_basis""",(exchange,basis))
        attempted=True
        manifest=None
        try:
            payload=loader(f"/api/v1/market-data/instruments/{i}/candles?limit=500")
            identity=payload["instrument"]
            if (identity["id"]!=i or identity["symbol"]!=selected["symbol"] or identity["exchange"]!=exchange
                    or identity.get("isin")!=selected["isin"]):
                raise ValueError("IDENTITY_MISMATCH")
            positions={}
            result=replay(payload,today,positions=positions)
            if result["status"]=="HISTORICAL_REPLAY_ONLY":
                manifest=full_manifest(payload["candles"],today)
                if manifest is None:
                    result={"status":"FULL_HISTORY_EVIDENCE_GAP","horizons":{}}
                else:
                    discovered_action=corporate_action_status(selected,manifest,today=today)
                    action=corporate_action_status(identity,manifest,require_scope=True,today=today)
                    if discovered_action=="RECORDED_ACTION_RECONCILIATION_REQUIRED":
                        action=discovered_action
                    elif discovered_action!="NO_RECORDED_CROSSING_ACTION" and action=="NO_RECORDED_CROSSING_ACTION":
                        action="ACTION_CONTEXT_UNAVAILABLE"
                    # Same exact-ISIN authorized cache as discovery, no provider call.
                    cached=cached_action_reports(connect,[selected["isin"]],instant)
                    crossings=reported_crossings(cached.get(selected["isin"]),selected["isin"],
                        date.fromisoformat(manifest["first_date"]),date.fromisoformat(manifest["last_date"]),instant)
                    events=cached_action_events(connect,[selected["isin"]],instant)
                    crossings=archived_crossings([*crossings,*events.get(selected["isin"],[])],
                        date.fromisoformat(manifest["first_date"]),date.fromisoformat(manifest["last_date"]))
                    if crossings and action=="NO_RECORDED_CROSSING_ACTION":
                        action="REPORTED_ACTION_RECONCILIATION_REQUIRED"
                    audit=revision_audit(manifest,prior_manifest)
                    audit["corporate_action_status"]=action
                    audit["notice"]="Full bounded replay input fingerprint, compared with the previous local capture only. No recorded crossing action does not verify adjustment completeness or point-in-time availability."
                    listing=listing_audit(selected,identity,manifest,today)
                    listing=nse_listing_dates.corroborate(listing,selected,identity,manifest,today,listing_capture)
                    audit["listing_evidence"]=listing
                    if listing["status"] in ("LISTING_CONTEXT_CHANGED","LISTING_CONTEXT_CONTRADICTION"):
                        result={"status":listing["status"],"horizons":{},"listing_evidence":listing}
                    elif action!="NO_RECORDED_CROSSING_ACTION":
                        result={"status":action,"horizons":{}}
                        if crossings:
                            result["reported_crossing_actions"]=crossings
                    else:
                        try:
                            calendar=loader(f"/api/v1/market-data/strategy-calendar?exchange={exchange}")
                        except Exception:
                            calendar=None
                        continuity=session_audit(manifest,calendar,exchange,today,official_special=True)
                        full_continuity=continuity
                        regular_only=continuity["status"]=="STORED_SESSIONS_MATCHED"
                        bounded=False
                        if not regular_only and continuity["status"]!=DAILY_SPECIAL_MATCH:
                            # Only calendar-blocked full inputs may enter the separately
                            # declared shorter experiment. Full action/listing checks
                            # above still apply; never remove interior observations.
                            recent=recent_calendar_window(payload,calendar,exchange,today)
                            if recent is not None and audit["status"] in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE") and listing["status"] in ("RECORDED_LISTING_DATES_CONSISTENT","OFFICIAL_NSE_LISTING_DATE_CONSISTENT"):
                                recent_payload,_,recent_continuity=recent
                                recent_positions={}
                                recent_result=replay(recent_payload,today,positions=recent_positions)
                                bounded=recent_result["status"]=="HISTORICAL_REPLAY_ONLY"
                                if bounded:
                                    payload,continuity,positions,result=recent_payload,recent_continuity,recent_positions,recent_result
                        if not regular_only and not bounded and continuity["status"]!=DAILY_SPECIAL_MATCH:
                            result={"status":full_continuity["status"],"horizons":{},"calendar_continuity":full_continuity}
                        else:
                            try:
                                benchmark=loader("/api/v1/market-data/strategy-benchmark")
                            except Exception:
                                benchmark=None
                            attach_market_benchmark(result,payload,benchmark,today,positions=positions)
                            if bounded:
                                result["calendar_basis"]="FIXED_RECENT_316_DESCRIPTIVE"
                                result["full_calendar_continuity"]=full_continuity
                                result["notice"]="Fixed latest 316-session descriptive experiment; full-history calendar remains blocked. No strict matched replay or investment qualification."
                            elif not regular_only:
                                result["calendar_basis"]="DAILY_OFFICIAL_SPECIAL_SESSIONS"
                                result["notice"]="Descriptive daily replay includes separately verified live special sessions; duration, volume and execution proxies may differ. Not eligible for strict regular-session matched replay."
                            if not bounded and (regular_only or continuity["status"]==DAILY_SPECIAL_MATCH) and audit["status"] in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE") and listing["status"] in ("RECORDED_LISTING_DATES_CONSISTENT","OFFICIAL_NSE_LISTING_DATE_CONSISTENT"):
                                # Close-only descriptive holdouts may include verified live special dates.
                                # Keep this cohort separate from strict regular-session replay.
                                # Official exact listing recovery is descriptive only;
                                # its current permission and identity are revalidated
                                # by read() before publishing the aggregate holdouts.
                                from . import stock_price_experiment
                                try:
                                    result["price_model_holdouts"]=stock_price_experiment.holdout_diagnostics([float(row["close"]) for row in payload["candles"]])
                                    result["price_model_calendar_basis"]="REGULAR_SESSIONS" if regular_only else "DAILY_OFFICIAL_SPECIAL_SESSIONS"
                                except (ValueError,TypeError,KeyError,ArithmeticError):pass
                            if regular_only and audit["status"] in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE") and listing["status"]=="RECORDED_LISTING_DATES_CONSISTENT":
                                from . import bracket_research
                                bracket=bracket_research.replay(payload,today,positions)
                                for h,report in bracket.items():
                                    if h in result["horizons"]:result["horizons"][h]["bracket_replay"]=report
                            if regular_only and audit["status"] in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE") and listing["status"]=="RECORDED_LISTING_DATES_CONSISTENT":
                                from . import fip_research
                                fip=fip_research.replay(payload["candles"],today)
                                if fip is not None:result["fip_replay"]=fip
                            # Official listing recovery only enables descriptive price replay;
                            # the strict matched bracket/FIP and candidate gates above remain unchanged.
                            if audit["status"] in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE") and listing["status"] in ("RECORDED_LISTING_DATES_CONSISTENT","OFFICIAL_NSE_LISTING_DATE_CONSISTENT"):
                                if listing["status"]=="OFFICIAL_NSE_LISTING_DATE_CONSISTENT":
                                    result["official_listing_context"]={"isin":identity["isin"],"symbol":identity["symbol"],**listing}
                                from . import multi_strategy_replay
                                result["multi_strategy_replay"]=multi_strategy_replay.replay(payload,benchmark,today)
                                if result["multi_strategy_replay"].get("status")=="DESCRIPTIVE_REPLAY_ONLY":
                                    if bounded:
                                        result["multi_strategy_replay"]["calendar_basis"]="FIXED_RECENT_316_DESCRIPTIVE"
                                        result["multi_strategy_replay"]["notice"]+=" Full-history calendar remains blocked; fixed recent-window experiment only."
                                    elif not regular_only:
                                        result["multi_strategy_replay"]["calendar_basis"]="DAILY_OFFICIAL_SPECIAL_SESSIONS"
                                        result["multi_strategy_replay"]["notice"]+=" Includes verified live special days; execution and volume are not comparable to normal sessions."
                                    from . import portfolio_channel_replay, strategy_validation
                                    result["_portfolio_channel_history"]=portfolio_channel_replay.pack(strategy_validation._history(payload,today))
                                    trace=result["multi_strategy_replay"].pop("_portfolio_signal_trace",None)
                                    if trace is not None:result["_portfolio_fixed_signal_trace"]=trace
                            for horizon in result["horizons"].values():
                                horizon["history_provenance"]={**audit,"calendar_continuity":full_continuity if bounded else continuity}
                                if bounded:
                                    horizon["descriptive_window_continuity"]=continuity
                                    horizon["calendar_basis"]="FIXED_RECENT_316_DESCRIPTIVE"
            result["isin"]=identity["isin"]
            result["replay_evidence_hash"]=fingerprint(payload["candles"],today)
        except Exception:
            result={"status":"UNAVAILABLE","horizons":{}}
        # Keep the last successful manifest through transient failures; raw
        # per-date digests stay in this local cache, not in research responses.
        result["isin"]=selected["isin"]
        result["holdout_review_version"]=HOLDOUT_REVIEW_VERSION
        result["selection_basis"]=basis
        if i in ready:result["selection_observed_date"]=ready[i]
        if manifest is not None or prior_manifest is not None:
            result["_history_manifest"]=manifest if manifest is not None else prior_manifest
        with closing(connect()) as db,db:
            db.execute("""UPDATE strategy_validation SET status=?,payload=? WHERE exchange=? AND instrument_id=?
                AND attempted_at=?""",(result["status"],json.dumps(result,allow_nan=False),exchange,i,stamp))
            db.execute("DELETE FROM strategy_validation WHERE attempted_at<?",((instant-timedelta(days=7)).isoformat(),))
            observed=observed or (result["status"]=="HISTORICAL_REPLAY_ONLY" and bool(result.get("horizons")))
    return observed,attempted

def daily_history_sample(payload,row,today,hints):
    """Current matched descriptive daily input, not a strict bracket or adjustment certificate.

    Called only after current archive-crossing and listing-consent filtering.
    The current scan must independently bind exact venue/id/ISIN/session.
    """
    import re
    try:
        as_of=payload["as_of"];identity=payload["isin"]
        if (row["status"]!="HISTORICAL_REPLAY_ONLY" or not exact_isin(identity)
                or hints.get(row["instrument_id"])!=(identity,as_of)
                or not 1<=(today-date.fromisoformat(as_of)).days<=5
                or payload.get("calendar_basis")=="FIXED_RECENT_316_DESCRIPTIVE"):return None
        m=payload["_history_manifest"];observations=m["observations"];h=m["digest"]
        if (m["version"]!="FULL-REPLAY-1" or not isinstance(observations,dict)
                or not 253<=len(observations)<=500 or max(observations)!=as_of
                or min(observations)!=m["first_date"] or m["last_date"]!=as_of
                or not re.fullmatch(r"[a-f0-9]{64}",h)):return None
        horizons=payload["horizons"]
        if not isinstance(horizons,dict) or not horizons:return None
        # Require at least one actual replay outcome with matching full-input audit.
        for v in horizons.values():
            a=v.get("history_provenance",{});listing=a.get("listing_evidence",{});cal=a.get("calendar_continuity",{})
            if (v.get("status")=="REPLAY_OBSERVED" and a.get("history_fingerprint")==h
                    and a.get("history_observations")==len(observations)
                    and a.get("status") in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE")
                    and a.get("corporate_action_status")=="NO_RECORDED_CROSSING_ACTION"
                    and listing.get("status") in ("RECORDED_LISTING_DATES_CONSISTENT","OFFICIAL_NSE_LISTING_DATE_CONSISTENT")
                    and (listing.get("status")!="OFFICIAL_NSE_LISTING_DATE_CONSISTENT" or isinstance(payload.get("official_listing_context"),dict))
                    and cal.get("status") in ("STORED_SESSIONS_MATCHED",DAILY_SPECIAL_MATCH)
                    and all(cal.get(k)==0 for k in ("missing_sessions","unexpected_observations","unknown_days","special_days"))
                    and not cal.get("mock_observation_dates")):
                return "OFFICIAL_SPECIAL" if cal["status"]==DAILY_SPECIAL_MATCH else "REGULAR"
    except (ValueError,TypeError,KeyError,AttributeError):pass
    return None


def read(connect,instant=None,*,snapshot=None):
    instant=instant or datetime.now(timezone.utc)
    today=instant.astimezone(IST).date()
    with closing(connect()) as db:
        _table(db)
        rows=db.execute("""SELECT * FROM strategy_validation WHERE methodology=? AND attempted_at BETWEEN ? AND ?
            ORDER BY exchange,instrument_id""",(CACHE_VERSION,(instant-timedelta(hours=48)).isoformat(),instant.isoformat())).fetchall()
    # New positive corporate-action evidence can arrive after an independent
    # replay was cached. Withhold all its derived outputs until re-audited;
    # this is independent of whether the broad market snapshot is READY.
    manifests=[(_payload(row),row) for row in rows]
    action_events=cached_action_events(connect,{p.get("isin") for p,_ in manifests if exact_isin(p.get("isin"))},instant)
    retained=[]
    withheld=0
    for p,row in manifests:
        manifest=p.get("_history_manifest")
        try:
            crossing=isinstance(manifest,dict) and archived_crossings(action_events.get(p.get("isin")),
                date.fromisoformat(manifest["first_date"]),date.fromisoformat(manifest["last_date"]))
        except (ValueError,TypeError,KeyError):
            crossing=False
        if crossing and row["status"]=="HISTORICAL_REPLAY_ONLY":
            withheld+=1
            continue
        retained.append((p,row))
    rows=retained
    if snapshot is not None and snapshot.get("enabled"):
        # Match the cached replay by registry ID, venue, symbol and observation
        # date, not by ticker alone or membership in the public top-ten sample.
        indexed={(r["exchange"],r["instrument_id"]):(payload,r) for payload,r in rows}
        for section in snapshot.get("sections",[]):
            if section.get("status")!="READY" or section.get("section") not in ("NSE","BSE"):
                continue
            for horizon in WINDOWS:
                for item in (section.get("result") or {}).get("horizons",{}).get(horizon,{}).get("candidates",[]):
                    item.pop("matched_strategy_replay",None)
                    match=indexed.get((section["section"],item.get("id")))
                    if match is None:continue
                    payload,row=match
                    if row["symbol"]!=item.get("symbol") or item.get("exchange")!=section["section"]:
                        continue
                    replay_result=payload.get("horizons",{}).get(horizon,{})
                    if (exact_isin(item.get("isin")) and item["isin"]==payload.get("isin")
                            and item.get("replay_evidence_hash") is not None
                            and item["replay_evidence_hash"]==payload.get("replay_evidence_hash")
                            and item.get("adjustment_status")=="ADJUSTED"
                            and payload.get("calendar_basis")!="FIXED_RECENT_316_DESCRIPTIVE"
                            and payload.get("as_of")==item.get("as_of") and replay_result.get("status")=="REPLAY_OBSERVED"
                            and replay_result.get("history_provenance",{}).get("status") in ("OVERLAP_UNCHANGED","NO_COMPARABLE_PRIOR_CAPTURE")
                            and replay_result.get("history_provenance",{}).get("corporate_action_status")=="NO_RECORDED_CROSSING_ACTION"
                            and replay_result.get("history_provenance",{}).get("calendar_continuity",{}).get("status")=="STORED_SESSIONS_MATCHED"
                            and replay_result.get("history_provenance",{}).get("listing_evidence",{}).get("status")=="RECORDED_LISTING_DATES_CONSISTENT"
                            and 1<=(today-date.fromisoformat(payload["as_of"])).days<=5):
                        item["matched_strategy_replay"]={"as_of":payload["as_of"],"attempted_at":row["attempted_at"],
                            **replay_result,"notice":"Exact ISIN and shared recent adjusted history match the cached replay. Full history was audited at replay time, not revalidated by this snapshot; later revisions and missing corporate actions remain possible. Not a forward performance estimate."}
    fip_items=[]
    for payload,row in rows:
        fip=payload.get("fip_replay")
        if isinstance(fip,dict) and fip.get("status")=="DESCRIPTIVE_FIXED_RULE_REPLAY":
            try:
                if 1<=(today-date.fromisoformat(fip["as_of"])).days<=5:
                    fip_items.append({"exchange":row["exchange"],"id":row["instrument_id"],"symbol":row["symbol"],"isin":payload.get("isin"),
                        "replay_evidence_hash":payload.get("replay_evidence_hash"),**fip})
            except (ValueError,TypeError,KeyError):pass
    if snapshot is not None:
        snapshot["fip_replay_sample"]={"sample_count":len(fip_items),"items":fip_items}
    selection_counts={}
    for payload,_ in rows:
        basis=payload.get("selection_basis","UNKNOWN")
        if basis not in ("VALIDATED_RECENT_HISTORY_HINT","GENERAL_REGISTRY_ROTATION"):
            basis="UNKNOWN"
        selection_counts[basis]=selection_counts.get(basis,0)+1
    horizons={}
    for horizon in WINDOWS:
        items=[]
        recent_items=[]
        counts={}
        calendar_withheld=[]
        listing_withheld=[]
        for payload,row in rows:
            result=payload.get("horizons",{}).get(horizon)
            status=result["status"] if result else row["status"]
            if result:
                try:
                    age=(today-datetime.fromisoformat(payload["as_of"]).date()).days
                    if not 1<=age<=5:
                        status="STALE"
                except (ValueError,TypeError,KeyError):
                    status="STALE"
            # A recent-window experiment cannot count as a full-history result.
            bounded=payload.get("calendar_basis")=="FIXED_RECENT_316_DESCRIPTIVE"
            if bounded and status=="REPLAY_OBSERVED":
                recent_items.append({"exchange":row["exchange"],"symbol":row["symbol"],"as_of":payload["as_of"],**result,
                    "calendar_basis":"FIXED_RECENT_316_DESCRIPTIVE","qualified":False})
            if bounded:
                status=(payload.get("full_calendar_continuity") or {}).get("status","HISTORICAL_CALENDAR_INCOMPLETE")
            counts[status]=counts.get(status,0)+1
            if payload.get("listing_evidence") and len(listing_withheld)<10:
                listing_withheld.append({"exchange":row["exchange"],"symbol":row["symbol"],**payload["listing_evidence"]})
            withheld_calendar=payload.get("full_calendar_continuity") or payload.get("calendar_continuity")
            if withheld_calendar and len(calendar_withheld)<10:
                calendar_withheld.append({"exchange":row["exchange"],"symbol":row["symbol"],**withheld_calendar})
            if result and status=="REPLAY_OBSERVED" and not bounded:
                items.append({"exchange":row["exchange"],"symbol":row["symbol"],"as_of":payload["as_of"],**result,
                    **({"calendar_basis":payload["calendar_basis"]} if payload.get("calendar_basis") else {})})
        horizons[horizon]={"counts":counts,"observed_instruments":len(items),"items":items[:10],"calendar_withheld":calendar_withheld,"listing_withheld":listing_withheld,
            "recent_descriptive":{"observed_instruments":len(recent_items),"items":recent_items[:10],"qualified":False}}
    from . import multi_strategy_replay
    # Do not publish recovered official listing replays after source consent is revoked
    # or when the current exact listing evidence no longer corroborates the cached record.
    listing_capture=nse_listing_dates.read(connect,instant)
    replay_payloads=[]
    daily={v:{"regular":0,"official_special":0} for v in ("NSE","BSE")}
    daily_samples=[]
    # Stale sections may schedule rechecks, but cannot contribute current observations.
    current_hints={}
    if isinstance(snapshot,dict) and snapshot.get("enabled") is True:
        ready_sections=[x for x in snapshot.get("sections",[]) if isinstance(x,dict) and x.get("status")=="READY"]
        current_hints={v:_ready_hints({"sections":ready_sections},v,today) for v in daily}
    for p,row in rows:
        context=p.get("official_listing_context")
        if context is not None:
            if not isinstance(context,dict) or row["exchange"]!="NSE" or context.get("isin")!=p.get("isin") or context.get("symbol")!=row["symbol"]:continue
            expected=(listing_capture.get("items") or {}).get(p.get("isin"))
            if not isinstance(expected,dict) or expected.get("symbol")!=row["symbol"] or expected.get("listed_on")!=context.get("listed_on"):continue
        replay_payloads.append(p)
        venue=row["exchange"]
        if venue in daily:
            basis=daily_history_sample(p,row,today,current_hints.get(venue,{}))
            if basis:
                daily[venue]["regular" if basis=="REGULAR" else "official_special"]+=1
                if len(daily_samples)<100:
                    from .qsa_functional import daily_metrics
                    sample=daily_metrics(p,row,today,basis)
                    if sample:daily_samples.append(sample)
    bounded_payloads=[p for p in replay_payloads if p.get("calendar_basis")=="FIXED_RECENT_316_DESCRIPTIVE"]
    full_payloads=[p for p in replay_payloads if p.get("calendar_basis")!="FIXED_RECENT_316_DESCRIPTIVE"]
    multi=multi_strategy_replay.summarize(full_payloads,today)
    from . import portfolio_channel_replay
    # Limit only after filtering for actual eligible histories. Unavailable early
    # registry IDs must not crowd every usable history out of shared-capital replay.
    eligible=[p for p in full_payloads if isinstance(p.get("_portfolio_channel_history"),list)]
    multi["shared_cash_channel_replay"]=portfolio_channel_replay.from_cache(eligible[:48],today)
    from . import portfolio_fixed_replay
    multi["shared_cash_fixed_lane_replay"]=portfolio_fixed_replay.from_cache(full_payloads,today)
    special_count=sum(p.get("calendar_basis")=="DAILY_OFFICIAL_SPECIAL_SESSIONS" for p in eligible[:48])
    recent=multi_strategy_replay.summarize(bounded_payloads,today)
    recent["calendar_basis"]="FIXED_RECENT_316_DESCRIPTIVE"
    recent["notice"]="Fixed recent-window descriptive experiments; full-history qualification is not established."
    recent["shared_cash_channel_replay"]=portfolio_channel_replay.from_cache(bounded_payloads[:48],today)
    recent["shared_cash_fixed_lane_replay"]=portfolio_fixed_replay.from_cache(bounded_payloads,today)
    if isinstance(recent["shared_cash_channel_replay"],dict):
        recent["shared_cash_channel_replay"]["calendar_basis"]="DESCRIPTIVE_FIXED_RECENT_WINDOW"
        recent["shared_cash_channel_replay"]["notice"]="Fixed recent-window inputs; full-history qualification is not established."
    multi["recent_descriptive"]=recent
    if special_count and isinstance(multi["shared_cash_channel_replay"],dict):
        multi["shared_cash_channel_replay"]["special_session_input_count"]=special_count
        multi["shared_cash_channel_replay"]["calendar_basis"]="DESCRIPTIVE_DAILY_WITH_OFFICIAL_SPECIAL_SESSIONS"
        multi["shared_cash_channel_replay"]["notice"]="Daily execution proxies include verified live special sessions of differing duration; no execution or investment qualification."
    from .stock_price_experiment import HORIZONS
    diagnostics={h:{k:0 for k in ("LOGNORMAL","JUMP_DIFFUSION")} for h in HORIZONS}
    observed_listings=0
    special_holdout_listings=0
    special_diagnostics={h:{k:0 for k in ("LOGNORMAL","JUMP_DIFFUSION")} for h in HORIZONS}
    for payload in full_payloads:
        try:
            if not 1<=(today-date.fromisoformat(payload["as_of"])).days<=5:continue
            models=payload.get("price_model_holdouts",{});observed=False
            special=payload.get("price_model_calendar_basis")=="DAILY_OFFICIAL_SPECIAL_SESSIONS"
            if payload.get("calendar_basis")=="DAILY_OFFICIAL_SPECIAL_SESSIONS" and not special:continue
            for h,totals in (special_diagnostics if special else diagnostics).items():
                for model in totals:
                    sample=models.get(h,{}).get(model,{})
                    n=sample.get("windows")
                    if sample.get("qualified") is False and sample.get("status") in ("DESCRIPTIVE_SMALL_SAMPLE","DESCRIPTIVE_HOLDOUT") and type(n) is int and 0<n<=500:
                        totals[model]+=1;observed=True
            observed_listings+=int(observed)
            special_holdout_listings+=int(observed and special)
        except (TypeError,ValueError,KeyError,AttributeError):continue
    return {"methodology":VERSION,"evidence_version":EVIDENCE_VERSION,"sample_count":len(rows),"horizons":horizons,"multi_strategy":multi,
        "price_model_diagnostics":{"observed_listings":observed_listings,"listings_with_holdouts_by_horizon":diagnostics,"regular_session_observed_listings":observed_listings-special_holdout_listings,"official_special_observed_listings":special_holdout_listings,"official_special_holdouts_by_horizon":special_diagnostics,"qualified":False,"status":"DESCRIPTIVE_HOLDOUT_SAMPLES" if observed_listings else "AWAITING_HOLDOUT_EVIDENCE"},
        "daily_adjusted_history":{"methodology":"QSA-DAILY-ADJUSTED-OBSERVATIONS-1","venues":daily,"samples":daily_samples,"qualified":False,
            "notice":"Current matched full daily replay inputs, split by regular and official special sessions. Not a strict bracket, independent adjustment verification or qualification."},
        "universe_basis":"CURRENT_ACTIVE_REGISTRY_SAMPLE","historical_universe_verified":False,"selection_counts":selection_counts,
        "new_action_withheld_count":withheld,
        "notice":"Bounded rotating current-registry sample alternating recent validated adjusted-history hints with general registry entries, not selected by current watch score. History availability selection bias remains. Delisted/suspended historical membership is not established; survivorship and selection bias remain. Individual replay results are not independent; separate bounded shared-capital samples are descriptive, not point-in-time portfolio validation. Nifty 50 price-index comparison and signal-date trend cohorts require matching observed dates; Repeated fixed-rule test windows are descriptive; no prospective validation. No recommendation gate is lifted."}
