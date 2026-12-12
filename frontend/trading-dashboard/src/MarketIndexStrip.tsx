import {financialTone} from "./WorkspaceUI";
import {useCallback,useEffect,useRef,useState} from "react";
import {recoveringPolling} from "./visiblePolling";

type DailyClose={date:string;price:number;change:number;change_percent:number};
type IndexQuote={daily_close?:DailyClose|null;label:string;price:number;change:number;change_percent:number;as_of:string;freshness:"LIVE"|"DELAYED"};
type IndexResponse={status:"AVAILABLE"|"UNAVAILABLE";source:string;reason?:string;items:IndexQuote[];notice:string};

type Session={phase:string;session_date:string;latest_completed_date:string|null;latest_completed_close_at:string|null};
type Calendar={NSE:Session;BSE:Session};
const istDate=(stamp:string)=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date(stamp));
export function mergeIndexQuotes(previous:IndexResponse|null,next:IndexResponse):IndexResponse{
 const incoming=next.items.filter(q=>Number.isFinite(q.price)&&q.price>0&&Number.isFinite(q.change)&&Number.isFinite(q.change_percent)&&Number.isFinite(Date.parse(q.as_of))&&Date.parse(q.as_of)<=Date.now()+5000);
 if(next.status!=="AVAILABLE"||!incoming.length)return previous?.items.length?previous:{...next,status:"UNAVAILABLE",items:[]};
 const byLabel=new Map(previous?.items.map(q=>[q.label,q])??[]);
 for(const item of incoming){const old=byLabel.get(item.label);if(!old||Date.parse(item.as_of)>=Date.parse(old.as_of))byLabel.set(item.label,{...item,daily_close:item.daily_close??old?.daily_close});else if(item.daily_close&&(!old.daily_close||item.daily_close.date>=old.daily_close.date))byLabel.set(item.label,{...old,daily_close:item.daily_close});}
 return {...next,items:[...byLabel.values()]};
}
export function quoteFreshness(item:IndexQuote,session:Session|undefined,live:boolean,degraded:boolean,now=Date.now()){
 const observed=Date.parse(item.as_of);if(!Number.isFinite(observed))return "INVALID TIMESTAMP";
 if(!session)return "CALENDAR UNVERIFIED";
 const day=istDate(item.as_of);
 const expected=session.phase==="MARKET_HOURS"?session.session_date:session.latest_completed_date;
 if(!expected)return "SESSION UNVERIFIED";
 if(day<expected)return "STALE · "+day;
 if(session.phase==="MARKET_HOURS")return live&&!degraded&&item.freshness==="LIVE"&&now-observed>=0&&now-observed<=300000?"LIVE":"LAST OBSERVED";
 if(day===expected)return "SESSION OBSERVATION";
 return "LAST OBSERVED";
}
/** Do not relabel a quote as an exchange close solely because of its date.
 * Only a dated provider OHLC value matching a completed session may replace LTP.
 * Wait 30 minutes after the stored session end for end-of-day publication;
 * this is a provider-reported close, not independent exchange certification.
 */
export function displayedIndexQuote(item:IndexQuote,session:Session|undefined,now=Date.now()){
 const daily=item.daily_close,closeAt=Date.parse(session?.latest_completed_close_at??"");
 if(!daily||!session||!["CLOSED","POST_MARKET","PRE_MARKET","BEFORE_PRE_MARKET"].includes(session.phase)||
    daily.date!==session.latest_completed_date||!Number.isFinite(closeAt)||now<closeAt+1800000||
    !Number.isFinite(daily.price)||daily.price<=0||!Number.isFinite(daily.change)||!Number.isFinite(daily.change_percent))
  return {item,confirmed:false};
 return {item:{...item,price:daily.price,change:daily.change,change_percent:daily.change_percent,as_of:session.latest_completed_close_at!,freshness:"DELAYED" as const},confirmed:true};
}
const number=new Intl.NumberFormat("en-IN",{maximumFractionDigits:2,minimumFractionDigits:2});
const reasonText=(reason?:string)=>reason==="PROVIDER_ACCESS_REJECTED"?"Upstox authorization expired":reason==="PROVIDER_RATE_LIMITED"?"Provider rate limit reached":reason==="PROVIDER_NOT_CONFIGURED"?"Index provider not configured":"Index quotes unavailable";

export default function MarketIndexStrip(){
 const [data,setData]=useState<IndexResponse|null>(null);
 const [loading,setLoading]=useState(true);
 const [calendar,setCalendar]=useState<Calendar|null>(null);
 const [clock,setClock]=useState(Date.now());
 useEffect(()=>{const timer=window.setInterval(()=>setClock(Date.now()),15000);return()=>window.clearInterval(timer);},[]);
 useEffect(()=>recoveringPolling(async()=>{try{const r=await fetch("/api/v1/market-data/session-status",{cache:"no-store"});if(!r.ok)throw Error();const v=await r.json();if(!v.NSE?.phase||!v.BSE?.phase)throw Error();setCalendar(v);return true;}catch{setCalendar(null);return false;}},60000,15000),[]);
 const [streamState,setStreamState]=useState<"CONNECTING"|"LIVE"|"RECONNECTING"|"UNAVAILABLE">("CONNECTING");
 const request=useRef<AbortController|null>(null);const rail=useRef<HTMLDivElement|null>(null);
 const slide=(direction:number)=>{const el=rail.current;if(!el)return;const first=el.querySelector("article");el.scrollBy({left:direction*((first?.getBoundingClientRect().width??el.clientWidth)+8),behavior:"smooth"});};
 const streamRevision=useRef(0);
 const lastPush=useRef<number|null>(null);
 const [degraded,setDegraded]=useState(false);
 const load=useCallback(async():Promise<boolean>=>{
  if(request.current)return false;
  const controller=new AbortController();request.current=controller;
  const revision=streamRevision.current;
  setLoading(true);
  try{
   const response=await fetch("/intelligence/api/v1/intelligence/market/indices",{signal:controller.signal});
   if(!response.ok)throw Error("Index service unavailable");
   const next:IndexResponse=await response.json();
   if(!Array.isArray(next.items))throw Error("Invalid index response");
   if(controller.signal.aborted)return false;
   if(revision!==streamRevision.current)return true;
   const available=next.status==="AVAILABLE"&&next.items.length>0;
   setDegraded(!available);
   setData(previous=>mergeIndexQuotes(previous,next));
   return available||["PROVIDER_ACCESS_REJECTED","PROVIDER_NOT_CONFIGURED","PROVIDER_RATE_LIMITED"].includes(next.reason??"");
  }catch{
   if(!controller.signal.aborted&&revision===streamRevision.current){setDegraded(true);setData(previous=>previous?.items.length?previous:{status:"UNAVAILABLE",source:"UPSTOX",reason:"REQUEST_FAILED",items:[],notice:"Index service unavailable."});}
   return false;
  }finally{if(request.current===controller){request.current=null;if(!controller.signal.aborted)setLoading(false);}}
 },[]);
 useEffect(()=>{
  // Prefer push data. If the stream is silent or unavailable, automatically
  // recover via bounded HTTP reads; no repeated upstream request on each event.
  const stop=recoveringPolling(async()=>{
   if(lastPush.current!==null&&Date.now()-lastPush.current<60_000)return true;
   if(lastPush.current!==null){lastPush.current=null;setStreamState("RECONNECTING");}
   return load();
  },60_000,15_000);
  const dispose=()=>{stop();request.current?.abort();request.current=null;};
  if(typeof EventSource==="undefined"){setStreamState("UNAVAILABLE");return dispose;}
  const source=new EventSource("/api/v1/live/market-indices");
  const receive=(event:Event)=>{try{
   const next=JSON.parse((event as MessageEvent<string>).data) as IndexResponse;
   if(!Array.isArray(next.items))throw Error("Invalid index stream");
   if(next.status==="AVAILABLE"&&next.items.length){streamRevision.current++;lastPush.current=Date.now();setDegraded(false);setData(previous=>mergeIndexQuotes(previous,next));setStreamState("LIVE");}
   else{lastPush.current=null;setDegraded(true);setData(previous=>previous?.items.length?previous:next);setStreamState("RECONNECTING");}
   setLoading(false);
  }catch{lastPush.current=null;setDegraded(true);setStreamState("RECONNECTING");}};

  source.addEventListener("quote",receive);
  source.onopen=()=>{lastPush.current=null;setStreamState("CONNECTING");};
  source.onerror=()=>{lastPush.current=null;setDegraded(true);setStreamState("RECONNECTING");};
  return()=>{dispose();source.removeEventListener("quote",receive);source.close();};
 },[load]);
 const streamedLive=streamState==="LIVE"&&data?.source==="UPSTOX_V3_STREAM"&&data.status==="AVAILABLE";
 const phase=calendar?.NSE.phase;
 const sessionLabel=phase==="MARKET_HOURS"?"Market open":phase==="CLOSED"?"Market holiday or weekend":phase==="POST_MARKET"||phase==="PRE_MARKET"||phase==="BEFORE_PRE_MARKET"?"Outside trading hours":"Market calendar unverified";
 const dot=phase==="MARKET_HOURS"?"atlas-session-open":phase==="CLOSED"?"atlas-session-holiday":phase==="POST_MARKET"||phase==="PRE_MARKET"||phase==="BEFORE_PRE_MARKET"?"atlas-session-closed":"atlas-session-unknown";
 const displayFreshness=(item:IndexQuote)=>quoteFreshness(item,calendar?.[item.label==="SENSEX"?"BSE":"NSE"],streamedLive,degraded,clock);
 return <section className={`market-strip glass${data?.status==="UNAVAILABLE"?" unavailable":""}`} aria-label="Market indices">
  <div className="market-strip-label atlas-session-indicator" role="status" aria-label={sessionLabel} title={sessionLabel}><span className={"atlas-session-dot "+dot}/></div>
  {data?.items.length?<><button className="market-slide" type="button" aria-label="Previous market index" onClick={()=>slide(-1)}>‹</button><div ref={rail} className="market-strip-quotes" tabIndex={0} aria-label="Scrollable market indices">{data.items.map(raw=>{const selected=displayedIndexQuote(raw,calendar?.[raw.label==="SENSEX"?"BSE":"NSE"],clock);const item=selected.item;const freshness=selected.confirmed?"PROVIDER CLOSE":displayFreshness(item);return <article key={item.label} title={`${freshness} · ${new Date(item.as_of).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"})} IST`}><span>{item.label}</span><strong>{number.format(item.price)}</strong><small className={financialTone(item.change)}>{item.change>=0?"+":""}{number.format(item.change)} ({item.change_percent>=0?"+":""}{item.change_percent.toFixed(2)}%)</small><i>{freshness} · {istDate(item.as_of)}</i></article>})}</div><button className="market-slide" type="button" aria-label="Next market index" onClick={()=>slide(1)}>›</button></>:<div className="market-strip-empty"><strong>{loading?"Retrieving verified index snapshots…":reasonText(data?.reason)}</strong><span>{data?.reason==="PROVIDER_ACCESS_REJECTED"?"Check the configured Analytics Token and market-data permissions in Settings.":"ATLAS will never substitute fabricated index values."}</span></div>}
  <button type="button" onClick={()=>void load()} disabled={loading} aria-label="Refresh market indices">↻</button>
 </section>;
}
