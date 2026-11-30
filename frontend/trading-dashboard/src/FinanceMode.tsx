import {useEffect,useRef,useState,lazy,Suspense,type ReactNode} from "react";
import {financeFrameOrigin,frameEvent,type FinanceTheme} from "./financeOverlayProtocol";
import "./finance-mode.css";
import FinancialContextAgent from "./FinancialContextAgent";
import type {PortfolioContext,Source} from "./financialContext";
const IntegratedFinanceWorkspace=lazy(()=>import("./IntegratedFinanceWorkspace"));
export default function FinanceMode({theme,connections,portfolio}:{theme:FinanceTheme;connections:ReactNode;portfolio?:Source<PortfolioContext>}){
 const [open,setOpen]=useState(false),[started,setStarted]=useState(false),[ready,setReady]=useState(false),[slow,setSlow]=useState(false),[attempt,setAttempt]=useState(0);
 const [legacy,setLegacy]=useState(false),[records,setRecords]=useState(false),[recordsStarted,setRecordsStarted]=useState(false);
 const dialog=useRef<HTMLDialogElement>(null),frame=useRef<HTMLIFrameElement>(null),trigger=useRef<HTMLButtonElement>(null);
 const origin=financeFrameOrigin(window.location.origin);
 const send=()=>{if(origin)frame.current?.contentWindow?.postMessage({type:"atlas:finance:display",visible:open&&(!portfolio||legacy),theme},origin);};
 const current=useRef({open:open&&(!portfolio||legacy),theme});current.current={open:open&&(!portfolio||legacy),theme};
 useEffect(()=>{
  const receive=(e:MessageEvent)=>{
   if(!origin||e.origin!==origin||e.source!==frame.current?.contentWindow)return;
   const event=frameEvent(e.data);
   if(event==="ready"){setReady(true);setSlow(false);}
   if(event==="minimize")setOpen(false);
  };
  window.addEventListener("message",receive);return()=>window.removeEventListener("message",receive);
 },[origin]);
 useEffect(()=>{
  const d=dialog.current;if(!d)return;
  if(open){if(!d.open)d.showModal();}else if(d.open){d.close();trigger.current?.focus({preventScroll:true});}
  if(!open)return;
  const old=document.body.style.overflow;document.body.style.overflow="hidden";
  return()=>{document.body.style.overflow=old;};
 },[open]);
 useEffect(()=>{
  if(!started||!origin)return;
  // The wire format is deliberately exact; retry only before the handshake.
  const tick=()=>frame.current?.contentWindow?.postMessage({type:"atlas:finance:display",visible:current.current.open,theme:current.current.theme},origin);
  tick();if(ready)return;
  const interval=window.setInterval(tick,500),timeout=window.setTimeout(()=>setSlow(true),6500);
  return()=>{window.clearInterval(interval);window.clearTimeout(timeout);};
 },[started,origin,attempt,ready,open,theme,legacy,portfolio!==undefined]);
 return <>
 <button ref={trigger} type="button" className="atlas-finance-launch" aria-haspopup="dialog" aria-expanded={open} aria-label="Open financial agent" onClick={()=>{window.dispatchEvent(new Event("atlas:close-appearance"));window.dispatchEvent(new Event("atlas:close-notifications"));if(!portfolio)setStarted(true);setOpen(true);}}>
 <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 18V7a2 2 0 0 1 2-2h11a3 3 0 0 1 3 3v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z"/><path d="M20 11h-5a2 2 0 0 0 0 4h5M8 9h3"/><path d="M18 2v4M16 4h4"/></svg><span>Financial agent</span></button>
 <dialog ref={dialog} className="atlas-finance-dialog" aria-labelledby="atlas-finance-title" onCancel={e=>{e.preventDefault();setOpen(false);}} onClose={()=>setOpen(false)} onClick={e=>{if(e.target===dialog.current){const b=dialog.current.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)setOpen(false);}}}>
 <div className="atlas-finance-shell">
 <header className="atlas-finance-header"><div className="atlas-finance-brand"><span className="atlas-finance-mark" aria-hidden="true">✦</span><div><small>ATLAS</small><h2 id="atlas-finance-title">Financial agent</h2></div></div><div className="atlas-finance-controls"><span className="atlas-finance-private"><i/> {portfolio&&!legacy?"Integrated preview":"Local preview"}</span><details className="atlas-finance-connections"><summary>Connections</summary><div>{connections}{portfolio&&<button type="button" className="secondary" onClick={()=>{setLegacy(true);setStarted(true);}}>Open previous isolated test workspace</button>}</div></details><button type="button" className="atlas-finance-minimize" aria-label="Minimize financial agent" onClick={()=>setOpen(false)} autoFocus><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 12h12"/></svg></button></div></header>
 <div className="atlas-finance-body">
 {portfolio&&!legacy&&!records&&open&&<FinancialContextAgent portfolio={portfolio} active={open} onLegacy={()=>{setRecords(true);setRecordsStarted(true);}}/>}
 {portfolio&&recordsStarted&&<div hidden={legacy||!records} className="atlas-legacy-layer"><Suspense fallback={<p role="status">Opening financial records…</p>}><IntegratedFinanceWorkspace portfolio={portfolio} theme={theme} active={open&&!legacy&&records}/></Suspense></div>}
 {portfolio&&records&&!legacy&&<button type="button" className="atlas-context-return" onClick={()=>setRecords(false)}>← Portfolio assistant</button>}
 {portfolio&&legacy&&<button className="atlas-context-return" type="button" onClick={()=>setLegacy(false)}>← Integrated assistant</button>}
 <div hidden={!!portfolio&&!legacy} className="atlas-legacy-layer">{!origin?<div className="atlas-finance-loading"><strong>Open ATLAS on its standard local port</strong><p>The financial agent supports localhost or 127.0.0.1 on ports 5173 and 8088.</p></div>:started&&<><iframe key={attempt} ref={frame} title="Private financial workspace" className="atlas-finance-frame" src={origin+"/private-finance.html"} sandbox="allow-scripts allow-same-origin allow-downloads allow-modals" referrerPolicy="no-referrer" onLoad={send} style={{visibility:ready?"visible":"hidden"}}/>{!ready&&<div className="atlas-finance-loading" role="status"><span className="atlas-finance-mark">✦</span><strong>{slow?"Financial agent unavailable":"Opening your financial agent"}</strong><p>{slow?"Start the isolated private-finance Docker services, then retry. Your research screen stays open.":"Connecting locally. No financial data is sent to the research dashboard."}</p>{slow&&<button type="button" onClick={()=>{setSlow(false);setReady(false);setAttempt(a=>a+1);}}>Retry connection</button>}</div>}</> }</div>
 </div></div>
 </dialog></>;
}
