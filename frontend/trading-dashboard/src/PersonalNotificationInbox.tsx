import {useEffect,useRef,useState} from "react";
import {visiblePolling} from "./visiblePolling";
import {requestStock} from "./stockLink";
const AUTOMATION="/api/v1/portfolio/held-stock-automation";
const SOURCE="ATLAS_HELD_STOCK_AUTOMATION";
type Prefs={immediate_enabled:boolean;daily_briefing_enabled:boolean;weekly_summary_enabled:boolean};
/** jsonb may arrive as an object, a JSON string, or a {value} wrapper; anything else is simply no actions. */
function detailsOf(raw:unknown):{event_ids:number[];symbols:string[]}{
 let d:any=raw;
 try{if(d&&typeof d==="object"&&typeof d.value==="string")d=d.value;if(typeof d==="string")d=JSON.parse(d);}catch{d=null;}
 const ids=Array.isArray(d?.event_ids)?d.event_ids.filter((x:unknown)=>Number.isInteger(x)&&(x as number)>0):[];
 const symbols=Array.isArray(d?.symbols)?d.symbols.filter((x:unknown)=>typeof x==="string"&&x):[];
 return {event_ids:ids,symbols:symbols.slice(0,10)};
}
const BASE="/api/v1/research-workspace/notifications";
type Notice={id:string;title:string;message:string;event_type:string;occurred_at:string;read_at:string|null;source_code?:string;details?:unknown};
export default function PersonalNotificationInbox({onRead,onNavigate}:{onRead:()=>void;onNavigate?:()=>void}){
 const [items,setItems]=useState<Notice[]|null>(null),[error,setError]=useState(false),[busy,setBusy]=useState<string|null>(null);
 const confirmed=useRef(new Map<string,string>());
 const active=useRef(false);
 const [prefs,setPrefs]=useState<Prefs|null>(null),[prefError,setPrefError]=useState(false);
 useEffect(()=>{
  const control=new AbortController();
  fetch(AUTOMATION,{cache:"no-store",signal:control.signal}).then(r=>r.ok?r.json():Promise.reject()).then(body=>{
   const p=body?.preferences;
   if(p&&typeof p.immediate_enabled==="boolean"&&typeof p.daily_briefing_enabled==="boolean"&&typeof p.weekly_summary_enabled==="boolean")setPrefs(p);
  }).catch(()=>{});
  return()=>control.abort();
 },[]);
 async function savePrefs(next:Prefs){
  const before=prefs;setPrefs(next);setPrefError(false);
  try{
   const r=await fetch(AUTOMATION+"/preferences",{method:"PUT",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({immediateEnabled:next.immediate_enabled,dailyBriefingEnabled:next.daily_briefing_enabled,weeklySummaryEnabled:next.weekly_summary_enabled})});
   if(!r.ok)throw Error();
  }catch{if(active.current){setPrefs(before);setPrefError(true);}}
 }
 async function acknowledge(row:Notice){
  const ids=detailsOf(row.details).event_ids;
  setBusy(row.id);setError(false);
  try{
   for(const id of ids){const r=await fetch(AUTOMATION+"/events/"+id+"/acknowledge",{method:"POST"});if(!r.ok&&r.status!==404)throw Error();}
   await markRead(row.id);
  }catch{if(active.current){setError(true);setBusy(null);}}
 }
 useEffect(()=>{
  active.current=true;
  const stop=visiblePolling(async signal=>{
   try{
    const r=await fetch(BASE,{cache:"no-store",signal});
    if(!r.ok)throw Error();
    const rows:Notice[]=await r.json();
    if(!Array.isArray(rows)||rows.some(row=>!row||typeof row.id!=="string"))throw Error();
    if(signal.aborted)return;
    setItems(rows.map(row=>({...row,read_at:row.read_at??confirmed.current.get(row.id)??null})));
    for(const row of rows)if(row.read_at)confirmed.current.delete(row.id);
    setError(false);
   }catch{if(!signal.aborted)setError(true);}
  },60000);
  return()=>{active.current=false;stop();};
 },[]);
 async function markRead(id:string){
  setBusy(id);setError(false);
  try{
   const response=await fetch(BASE+"/"+encodeURIComponent(id)+"/read",{method:"PATCH"});
   if(!response.ok)throw Error();
   if(!active.current)return;
   const stamp=new Date().toISOString();
   confirmed.current.set(id,stamp);
   setItems(rows=>rows?.map(row=>row.id===id?{...row,read_at:stamp}:row)||[]);
   onRead();
  }catch{if(active.current)setError(true);}finally{if(active.current)setBusy(null);}
 }
 return <section className="personal-notification-inbox" aria-label="My investment alerts">
  <h3>My investment alerts</h3><p className="muted tiny">Automatic portfolio review and saved price/NAV alerts. Read state is stored in your account.</p>
  {error&&<p role="alert">Personal alerts could not be updated. Retrying while open.</p>}
  {!items&&!error&&<p role="status">Loading investment alerts…</p>}
  {items?.length===0&&<p>No personal alerts recorded yet.</p>}
  {!error&&items?.map(row=><article key={row.id} className="atlas-notification-item"><small>{row.event_type.replace(/_/g," ")}</small><strong>{row.title}</strong><p>{row.message}</p><small>{new Date(row.occurred_at).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})} IST</small>{row.source_code===SOURCE&&detailsOf(row.details).symbols.map(symbol=><button key={symbol} type="button" className="secondary" onClick={()=>{requestStock(symbol);onNavigate?.();}}>Open {symbol}</button>)}{row.source_code===SOURCE&&detailsOf(row.details).event_ids.length>0&&!row.read_at&&<button type="button" className="secondary" disabled={busy!==null} onClick={()=>void acknowledge(row)}>Acknowledge</button>}{row.read_at?<small>Read</small>:<button type="button" className="secondary" disabled={busy!==null} onClick={()=>void markRead(row.id)}>Mark read</button>}</article>)}
  {prefs&&<fieldset className="atlas-notification-preferences"><legend>Held-stock notifications</legend>
   <label><input type="checkbox" checked={prefs.immediate_enabled} onChange={e=>void savePrefs({...prefs,immediate_enabled:e.target.checked})}/> Timely alerts for validated urgent events</label>
   <label><input type="checkbox" checked={prefs.daily_briefing_enabled} onChange={e=>void savePrefs({...prefs,daily_briefing_enabled:e.target.checked})}/> Daily briefing, only on days with developments</label>
   <label><input type="checkbox" checked={prefs.weekly_summary_enabled} onChange={e=>void savePrefs({...prefs,weekly_summary_enabled:e.target.checked})}/> Weekly summary</label>
   {prefError&&<p role="alert">Preference could not be saved.</p>}
  </fieldset>}
 </section>;
}
