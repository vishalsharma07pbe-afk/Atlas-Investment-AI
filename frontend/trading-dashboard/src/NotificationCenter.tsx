import {ChoiceField,ChoiceOption} from "./WorkspaceUI";
import {useEffect,useRef,useState} from "react";
import {visiblePolling} from "./visiblePolling";
import {useOverlayFocus} from "./useOverlayFocus";
import NotificationSourceHealth from "./NotificationSourceHealth";
import PersonalNotificationInbox from "./PersonalNotificationInbox";
import {indiaDateToday,upcomingIpoEvents} from "./ipoCalendar";
type Alert={id:string;revision_key?:string;freshness?:"STALE"|"RECENT"|"NOT_APPLICABLE";category:string;title:string;description:string;event_date:string|null;published_at:string;source_name:string;source_url:string|null;publication_basis?:string;research_state?:string|null;subscription_total_x:string|null;subscription_as_of:string|null};
type Summary={ids:string[];revision_keys?:string[];total:number;live_feed_connected:boolean;research_history_status?:string};
const BASE="/intelligence/api/v1/intelligence/notifications";
const KEY="atlas:read-alert-ids";
function savedIds():string[]{try{const v=JSON.parse(localStorage.getItem(KEY)||"[]");return Array.isArray(v)?v.filter(x=>typeof x==="string"):[];}catch{return [];}}
export default function NotificationCenter({includePersonal=false}:{includePersonal?:boolean}={}){
  const [ids,setIds]=useState<string[]>([]);
  const [category,setCategory]=useState("ALL");
  const [view,setView]=useState<"ALL"|"IPO_CALENDAR">("ALL");
  const [seen,setSeen]=useState<string[]>(savedIds);
  const seenRef=useRef(seen);
  const detailRevision=useRef(0);
  const [open,setOpen]=useState(false);
  const {triggerRef,panelRef}=useOverlayFocus(open,()=>setOpen(false));
  const [alerts,setAlerts]=useState<Alert[]|null>(null);
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState("");
  const [summaryError,setSummaryError]=useState(false);
  const [historyUnavailable,setHistoryUnavailable]=useState(false);
  const [personalCount,setPersonalCount]=useState(0);
  const [personalError,setPersonalError]=useState(false);
  const [readRevision,setReadRevision]=useState(0);
  useEffect(()=>{
    let cancelled=false;
    let inFlight=false;
    const controller=new AbortController();
    async function refreshSummary(){
      if(cancelled||inFlight||document.visibilityState==="hidden")return;
      inFlight=true;
      const revision=detailRevision.current;
      try{
        const response=await fetch(BASE+"/summary",{signal:controller.signal,cache:"no-store"});
        if(!response.ok)throw Error("Notification summary unavailable");
        const value=await response.json() as Summary;
        const keys=value.revision_keys??value.ids;
        if(!Array.isArray(keys)||keys.some(k=>typeof k!=="string"))throw Error("Invalid notification metadata");
        if(!cancelled&&revision===detailRevision.current){setIds([...new Set(keys)]);setSummaryError(false);setHistoryUnavailable(value.research_history_status==="UNAVAILABLE");}
      }catch{
        if(!cancelled&&revision===detailRevision.current)setSummaryError(true);
      }finally{inFlight=false;}
    }
    void refreshSummary();
    const onFocus=()=>{void refreshSummary();};
    const onVisibility=()=>{if(document.visibilityState==="visible")void refreshSummary();};
    window.addEventListener("focus",onFocus);
    document.addEventListener("visibilitychange",onVisibility);
    const timer=window.setInterval(()=>{void refreshSummary();},5*60*1000);
    return ()=>{
      cancelled=true;controller.abort();window.clearInterval(timer);
      window.removeEventListener("focus",onFocus);
      document.removeEventListener("visibilitychange",onVisibility);
    };
  },[]);
  useEffect(()=>{const close=()=>setOpen(false);window.addEventListener("atlas:close-notifications",close);return()=>window.removeEventListener("atlas:close-notifications",close);},[]);
  useEffect(()=>{
    if(!includePersonal)return;
    let active=true,pending=false;const controller=new AbortController();
    async function poll(){
      if(pending||document.visibilityState==="hidden")return;pending=true;
      try{const r=await fetch("/api/v1/research-workspace/notifications/summary",{cache:"no-store",signal:controller.signal});if(!r.ok)throw Error();const value=await r.json();if(!Number.isInteger(value.unread_count)||value.unread_count<0)throw Error();if(active){setPersonalCount(value.unread_count);setPersonalError(false);}}
      catch{if(active)setPersonalError(true);}finally{pending=false;}
    }
    void poll();const timer=window.setInterval(poll,60000);window.addEventListener("focus",poll);
    return()=>{active=false;controller.abort();window.clearInterval(timer);window.removeEventListener("focus",poll);};
  },[includePersonal,readRevision]);
  const count=ids.filter(id=>!seen.includes(id)).length+(includePersonal?personalCount:0);
  const upcoming=alerts?upcomingIpoEvents(alerts,indiaDateToday()):[];
  useEffect(()=>{
    if(!open)return;
    let first=true;
    return visiblePolling(async signal=>{
      if(first){setLoading(true);first=false;}
      try{
        const response=await fetch(BASE,{cache:"no-store",signal});
        if(!response.ok)throw Error();
        const value:{alerts:Alert[];research_history_status?:string}=await response.json();
        if(!Array.isArray(value.alerts)||value.alerts.some(a=>!a||typeof a.id!=="string"||typeof a.title!=="string"))throw Error();
        if(signal.aborted)return;
        detailRevision.current++;
        setHistoryUnavailable(value.research_history_status==="UNAVAILABLE");
        setAlerts(value.alerts);setError("");setSummaryError(false);
        const current=[...new Set(value.alerts.map(a=>a.revision_key??a.id))];
        const updated=[...new Set([...seenRef.current,...current])].slice(-Math.max(500,current.length));
        seenRef.current=updated;
        setSeen(updated);setIds(current);
        try{localStorage.setItem(KEY,JSON.stringify(updated));}catch{/* In-memory read state remains usable. */}
      }catch{
        if(!signal.aborted)setError("Notification details unavailable. Retrying while open.");
      }finally{if(!signal.aborted)setLoading(false);}
    },60000);
  },[open]);
  function toggle(){
    if(open){setOpen(false);return;}
    window.dispatchEvent(new Event("atlas:close-appearance"));
    setLoading(true);setError("");setAlerts(null);setOpen(true);
  }
  return <div className="atlas-notifications">
    <button ref={triggerRef} className="atlas-bell" type="button" aria-haspopup="dialog" aria-label={`Notifications, ${count} unread`} aria-expanded={open} onClick={toggle}>
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></svg>
      {count>0&&<span className="atlas-notification-count">{count>99?"99+":count}</span>}
      {(summaryError||personalError||historyUnavailable)&&<span className="atlas-notification-warning" title="Alert count unavailable">!</span>}
    </button>
    {open&&<><button type="button" tabIndex={-1} className="atlas-notification-backdrop" aria-label="Close notifications" onClick={()=>setOpen(false)}/>
      <section ref={panelRef} tabIndex={-1} className="atlas-notification-panel glass" role="dialog" aria-modal="true" aria-label="Notification center">
        <div className="atlas-notification-heading"><div><strong>Notifications</strong><small>IPOs · subscription · market events</small></div><button type="button" aria-label="Close notifications" onClick={()=>setOpen(false)}>×</button></div>
        {includePersonal&&<PersonalNotificationInbox onRead={()=>setReadRevision(v=>v+1)} onNavigate={()=>setOpen(false)}/>}
        {!loading&&!error&&alerts&&<div className="atlas-notification-filters"><button type="button" aria-pressed={view==="ALL"} onClick={()=>setView("ALL")}>All alerts</button><button type="button" aria-pressed={view==="IPO_CALENDAR"} onClick={()=>setView("IPO_CALENDAR")}>IPO calendar (30 days)</button></div>}
        {!loading&&!error&&alerts&&view==="ALL"&&<div className="atlas-notification-filters"><ChoiceField label="Filter" id="notification-filter" value={category} onChange={choice=>setCategory(choice)}><ChoiceOption value="ALL">All notifications</ChoiceOption><ChoiceOption value="IPO_UPCOMING">Upcoming IPOs</ChoiceOption><ChoiceOption value="IPO_SUBSCRIPTION">IPO subscriptions</ChoiceOption><ChoiceOption value="IPO_ALLOTMENT">IPO allotments</ChoiceOption><ChoiceOption value="MARKET_EVENT">Market events</ChoiceOption><ChoiceOption value="CORPORATE_ACTION">Corporate actions</ChoiceOption><ChoiceOption value="RESEARCH_UPDATE">Research updates</ChoiceOption><ChoiceOption value="RISK_WARNING">Risk warnings</ChoiceOption></ChoiceField></div>}
        {loading&&<p role="status">Loading notifications…</p>}
        {error&&<p role="alert">{error} {alerts&&"Previously loaded alerts are hidden until a successful refresh."}</p>}
        {historyUnavailable&&<p role="status">Saved research alert history unavailable. Other available alerts are shown.</p>}
        {!loading&&!error&&alerts?.length===0&&<p className="muted tiny">No verified local alerts available. Live IPO and subscription feeds are not connected yet.</p>}
        {!loading&&!error&&view==="IPO_CALENDAR"&&upcoming.length===0&&<p className="muted tiny">No dated IPO events supplied for the next 30 days. This does not mean no IPOs are scheduled.</p>}
        {!loading&&!error&&(view==="IPO_CALENDAR"?upcoming:alerts?.filter(a=>category==="ALL"||a.category===category))?.map(a=><article className="atlas-notification-item" key={a.id}>
          <div className="atlas-notification-category">{a.category.replace(/_/g," ")}</div>
          <strong>{a.title}</strong>
          {a.research_state==="HISTORICAL_OBSERVATION"&&<small className="atlas-stale-label">Historical observation — not a current signal</small>}
          <p>{a.description}</p>
          {a.event_date&&<small>Event: {a.event_date}</small>}
          {a.subscription_total_x!==null&&<p>Subscription: {a.subscription_total_x}× · As of {a.subscription_as_of??"unknown"} {a.freshness==="STALE"&&<strong className="atlas-stale-label">STALE SNAPSHOT — do not treat as live</strong>}</p>}
          <small>{a.publication_basis==="RESEARCH_SNAPSHOT"?"Research snapshot":"Published"} {new Date(a.published_at).toLocaleString("en-IN")} · {a.source_name}</small>
          {a.source_url?<a href={a.source_url} target="_blank" rel="noopener noreferrer">Source</a>:<small>Local saved research · see Market Intelligence for evidence.</small>}
        </article>)}
        {!loading&&!error&&view==="ALL"&&alerts&&alerts.length>0&&alerts.every(a=>category!=="ALL"&&a.category!==category)&&<p className="muted tiny">No alerts in this category.</p>}
        <NotificationSourceHealth/>
        <p className="muted tiny">Full alerts refresh every minute while this panel is open and visible. Closed panels check only lightweight metadata; no background market scraping.</p>
      </section></>}
  </div>;
}
