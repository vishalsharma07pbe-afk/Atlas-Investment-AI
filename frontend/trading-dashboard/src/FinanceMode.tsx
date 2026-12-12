import {ReportDialog} from "./WorkspaceUI";
import {useEffect,useLayoutEffect,useRef,useState,lazy,Suspense,type ReactNode} from "react";
import AtlasThemePicker from "./AtlasThemePicker";
import {financeFrameOrigin,frameEvent,type FinanceTheme} from "./financeOverlayProtocol";
import "./finance-mode.css";
import AtlasAssistantMark from "./AtlasAssistantMark";
import {referenceFor} from "./atlasThemes";
import type {PortfolioContext,Source} from "./financialContext";
const IntegratedFinanceWorkspace=lazy(()=>import("./IntegratedFinanceWorkspace"));
export default function FinanceMode({theme,connections,portfolio,onThemeChange}:{theme:FinanceTheme;connections:ReactNode;portfolio?:Source<PortfolioContext>;onThemeChange?:(t:FinanceTheme)=>void}){
 const [open,setOpen]=useState(false),[started,setStarted]=useState(false),[ready,setReady]=useState(false),[slow,setSlow]=useState(false),[attempt,setAttempt]=useState(0);
 const [legacy,setLegacy]=useState(false);
 const [navigation,setNavigation]=useState<{id:string;sequence:number}>({id:"home",sequence:0});
 const [appearance,setAppearance]=useState(false);
 const openConnections=()=>{setLegacy(false);setNavigation(n=>({id:"pf-capture",sequence:n.sequence+1}));};
 const [recordsStarted,setRecordsStarted]=useState(false);
 const dialog=useRef<HTMLDialogElement>(null),frame=useRef<HTMLIFrameElement>(null),trigger=useRef<HTMLButtonElement>(null);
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
 useLayoutEffect(()=>{
  const node=dialog.current;if(!node)return;
  if(open&&!node.open)node.showModal();
  if(!open&&node.open)node.close();
 },[open]);
 // A modal makes the research controls inert, but Safari can still scroll
 // the document behind it. Lock the document only for the open lifetime.
 useLayoutEffect(()=>{
  if(!open)return;
  const root=document.documentElement, x=window.scrollX,y=window.scrollY;
  root.classList.add("atlas-finance-scroll-lock");
  return()=>{root.classList.remove("atlas-finance-scroll-lock");if(window.scrollX!==x||window.scrollY!==y)window.scrollTo({left:x,top:y,behavior:"instant"});};
 },[open]);
 const close=()=>{setAppearance(false);setOpen(false);requestAnimationFrame(()=>trigger.current?.focus({preventScroll:true}));};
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
 <AtlasAssistantMark/><span>Personal AI</span></button>
 <dialog id="atlas-personal-ai" ref={dialog} className="atlas-finance-dialog atlas-finance-overlay" data-reference-layout={referenceFor(theme).layout} aria-labelledby="atlas-finance-title" onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===dialog.current)close();}}>
 <div className="atlas-finance-shell">
 <header className="atlas-finance-header"><div className="atlas-finance-brand"><AtlasAssistantMark/><div><small>ATLAS</small><h2 id="atlas-finance-title">Personal AI</h2></div><span className="atlas-finance-private" title="Encrypted test workspace · real-source acceptance pending"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="6" y="10" width="12" height="11" rx="2"/><path d="M9 10V6a3 3 0 0 1 6 0v4"/></svg>Private preview</span></div><div className="atlas-finance-controls">
 {portfolio&&<button type="button" className="atlas-finance-link" aria-label="Connections" title="Connections" onClick={openConnections}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M10 7l3-3a5 5 0 0 1 7 7l-3 3M14 17l-3 3a5 5 0 0 1-7-7l3-3M8 16l8-8"/></svg><span>Connections</span></button>}
 {onThemeChange&&<div className="atlas-finance-appearance"><button className="atlas-finance-minimize" type="button" aria-expanded={appearance} aria-label="Personal AI appearance" onClick={()=>setAppearance(v=>!v)}>⚙</button>{appearance&&<section className="atlas-finance-palette" aria-label="Shared appearance"><strong>ATLAS appearance</strong><AtlasThemePicker value={theme} onChange={onThemeChange}/><small>Applies to the entire application.</small></section>}</div>}
 <ReportDialog title="Advanced" className="atlas-finance-connections" retainContent><div>{connections}<button type="button" className="secondary" onClick={()=>{setLegacy(true);setStarted(true);}}>Open previous isolated test workspace</button></div></ReportDialog>
 <button type="button" className="atlas-finance-minimize" aria-label="Minimize Personal AI panel" onClick={close}>−</button><button type="button" className="atlas-finance-minimize" aria-label="Close Personal AI panel" onClick={close}>×</button></div></header>
 <div className="atlas-finance-body">
 {portfolio&&recordsStarted&&<div hidden={legacy} className="atlas-integrated-layer"><Suspense fallback={<p role="status">Opening financial records…</p>}><IntegratedFinanceWorkspace portfolio={portfolio} theme={theme} active={open&&!legacy} navigation={navigation}/></Suspense></div>}
 {!portfolio&&!legacy&&<div className="atlas-finance-loading"><strong>Sign in to use Personal AI</strong><p>Financial records are available in the authenticated ATLAS workspace. The separate isolated test compartment is optional.</p><button type="button" onClick={()=>{setLegacy(true);setStarted(true);}}>Open isolated test workspace</button></div>}
 {legacy&&<button className="atlas-context-return atlas-legacy-return" type="button" onClick={()=>setLegacy(false)}>← Personal AI</button>}
 <div hidden={!legacy} className="atlas-legacy-layer">{!origin?<div className="atlas-finance-loading"><strong>Open ATLAS on its standard local port</strong><p>The financial agent supports localhost or 127.0.0.1 on ports 5173 and 8088.</p></div>:started&&<><iframe key={attempt} ref={frame} title="Private financial workspace" className="atlas-finance-frame" src={origin+"/private-finance.html"} sandbox="allow-scripts allow-same-origin allow-downloads allow-modals allow-forms" referrerPolicy="no-referrer" onLoad={send} style={{visibility:ready?"visible":"hidden"}}/>{!ready&&<div className="atlas-finance-loading" role="status"><span className="atlas-finance-mark">✦</span><strong>{slow?"Financial agent unavailable":"Opening your financial agent"}</strong><p>{slow?"Start the isolated private-finance Docker services, then retry. Your research screen stays open.":"Connecting locally. No financial data is sent to the research dashboard."}</p>{slow&&<button type="button" onClick={()=>{setSlow(false);setReady(false);setAttempt(a=>a+1);}}>Retry connection</button>}</div>}</> }</div>
 </div></div>
 </dialog></>;
}
