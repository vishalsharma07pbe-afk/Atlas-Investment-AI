import {useEffect,useRef,useState,lazy,Suspense,type ReactNode} from "react";
import {financeFrameOrigin,frameEvent,type FinanceTheme} from "./financeOverlayProtocol";
import "./finance-mode.css";
import AtlasAssistantMark from "./AtlasAssistantMark";
import type {PortfolioContext,Source} from "./financialContext";
const IntegratedFinanceWorkspace=lazy(()=>import("./IntegratedFinanceWorkspace"));
export default function FinanceMode({theme,connections,portfolio}:{theme:FinanceTheme;connections:ReactNode;portfolio?:Source<PortfolioContext>}){
 const [open,setOpen]=useState(false),[started,setStarted]=useState(false),[ready,setReady]=useState(false),[slow,setSlow]=useState(false),[attempt,setAttempt]=useState(0);
 const [legacy,setLegacy]=useState(false),[width,setWidth]=useState(440);
 const [recordsStarted,setRecordsStarted]=useState(false);
 const dialog=useRef<HTMLElement>(null),frame=useRef<HTMLIFrameElement>(null),trigger=useRef<HTMLButtonElement>(null);
 // The isolated test document enforces form-action none in both its CSP header and HTML.
 // allow-forms permits local React submit events; native form navigation remains forbidden.
 const origin=financeFrameOrigin(window.location.origin);
 const send=()=>{if(origin)frame.current?.contentWindow?.postMessage({type:"atlas:finance:display",visible:open&&legacy,theme},origin);};
 const current=useRef({open:open&&legacy,theme});current.current={open:open&&legacy,theme};
 useEffect(()=>{
  const receive=(e:MessageEvent)=>{
   if(!origin||e.origin!==origin||e.source!==frame.current?.contentWindow)return;
   const event=frameEvent(e.data);
   if(event==="ready"){setReady(true);setSlow(false);}
   if(event==="minimize"){setOpen(false);requestAnimationFrame(()=>trigger.current?.focus({preventScroll:true}));}
  };
  window.addEventListener("message",receive);return()=>window.removeEventListener("message",receive);
 },[origin]);
 useEffect(()=>{
  const root=dialog.current?.closest<HTMLElement>(".dashboard");
  if(!root)return;
  root.style.setProperty("--atlas-finance-width",width+"px");
  return()=>{root.style.removeProperty("--atlas-finance-width");};
 },[width]);
 useEffect(()=>{
  if(!open)return;
  const key=(e:KeyboardEvent)=>{if(e.key==="Escape"&&!e.defaultPrevented&&dialog.current?.contains(document.activeElement)){e.preventDefault();setOpen(false);requestAnimationFrame(()=>trigger.current?.focus({preventScroll:true}));}};
  document.addEventListener("keydown",key);
  return()=>document.removeEventListener("keydown",key);
 },[open]);
 const close=()=>{setOpen(false);requestAnimationFrame(()=>trigger.current?.focus({preventScroll:true}));};
 useEffect(()=>{
  if(!started||!origin)return;
  // The wire format is deliberately exact; retry only before the handshake.
  const tick=()=>frame.current?.contentWindow?.postMessage({type:"atlas:finance:display",visible:current.current.open,theme:current.current.theme},origin);
  tick();if(ready)return;
  const interval=window.setInterval(tick,500),timeout=window.setTimeout(()=>setSlow(true),6500);
  return()=>{window.clearInterval(interval);window.clearTimeout(timeout);};
 },[started,origin,attempt,ready,open,theme,legacy,portfolio!==undefined]);
 return <>
 <button ref={trigger} type="button" className="atlas-finance-launch" aria-controls="atlas-personal-ai" aria-expanded={open} aria-label={open?"Minimize Personal AI":"Open Personal AI"} onClick={()=>{window.dispatchEvent(new Event("atlas:close-appearance"));window.dispatchEvent(new Event("atlas:close-notifications"));if(open){close();return;}if(portfolio)setRecordsStarted(true);setOpen(true);}}>
 <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 18V7a2 2 0 0 1 2-2h11a3 3 0 0 1 3 3v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z"/><path d="M20 11h-5a2 2 0 0 0 0 4h5M8 9h3"/><path d="M18 2v4M16 4h4"/></svg><span>Personal AI</span></button>
 <aside id="atlas-personal-ai" ref={dialog} hidden={!open} className="atlas-finance-dialog atlas-finance-dock" aria-labelledby="atlas-finance-title" style={{width:"min("+width+"px, 100vw)"}}>
 <div className="atlas-finance-shell">
 <header className="atlas-finance-header"><div className="atlas-finance-brand"><AtlasAssistantMark/><div><small>ATLAS</small><h2 id="atlas-finance-title">Personal AI</h2></div></div><div className="atlas-finance-controls"><span className="atlas-finance-private"><i/> {legacy?"Isolated test":"Test preview"}</span><details className="atlas-finance-connections"><summary>Connections</summary><div>{connections}<button type="button" className="secondary" onClick={()=>{setLegacy(true);setStarted(true);}}>Open previous isolated test workspace</button></div></details><button type="button" className="atlas-finance-minimize" aria-label="Minimize Personal AI panel" onClick={close}><svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 12h12"/></svg></button></div></header>
 <div className="atlas-finance-body">
 <label className="atlas-finance-resize">Panel width <input type="range" min={380} max={620} step={20} value={width} onChange={e=>setWidth(Number(e.target.value))}/></label>
 {portfolio&&recordsStarted&&<div hidden={legacy} className="atlas-integrated-layer"><Suspense fallback={<p role="status">Opening financial records…</p>}><IntegratedFinanceWorkspace portfolio={portfolio} theme={theme} active={open&&!legacy}/></Suspense></div>}
 {!portfolio&&!legacy&&<div className="atlas-finance-loading"><strong>Sign in to use Personal AI</strong><p>Financial records are available in the authenticated ATLAS workspace. The separate isolated test compartment is optional.</p><button type="button" onClick={()=>{setLegacy(true);setStarted(true);}}>Open isolated test workspace</button></div>}
 {legacy&&<button className="atlas-context-return atlas-legacy-return" type="button" onClick={()=>setLegacy(false)}>← Personal AI</button>}
 <div hidden={!legacy} className="atlas-legacy-layer">{!origin?<div className="atlas-finance-loading"><strong>Open ATLAS on its standard local port</strong><p>The financial agent supports localhost or 127.0.0.1 on ports 5173 and 8088.</p></div>:started&&<><iframe key={attempt} ref={frame} title="Private financial workspace" className="atlas-finance-frame" src={origin+"/private-finance.html"} sandbox="allow-scripts allow-same-origin allow-downloads allow-modals allow-forms" referrerPolicy="no-referrer" onLoad={send} style={{visibility:ready?"visible":"hidden"}}/>{!ready&&<div className="atlas-finance-loading" role="status"><span className="atlas-finance-mark">✦</span><strong>{slow?"Financial agent unavailable":"Opening your financial agent"}</strong><p>{slow?"Start the isolated private-finance Docker services, then retry. Your research screen stays open.":"Connecting locally. No financial data is sent to the research dashboard."}</p>{slow&&<button type="button" onClick={()=>{setSlow(false);setReady(false);setAttempt(a=>a+1);}}>Retry connection</button>}</div>}</> }</div>
 </div></div>
 </aside></>;
}
