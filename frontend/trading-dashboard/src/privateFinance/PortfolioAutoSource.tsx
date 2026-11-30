import {useEffect,useRef,useState} from "react";
import {sourcePicker,readSource,type SourceHandle} from "./sourceRefresh";
import {validatePortfolioObservation,type PortfolioObservation} from "../portfolioSnapshot";
export default function PortfolioAutoSource({paused,onApply}:{paused:boolean;onApply:(p:PortfolioObservation)=>string}){
 const [handle,setHandle]=useState<SourceHandle|null>(null),[consent,setConsent]=useState(false),[status,setStatus]=useState("Not connected");
 const apply=useRef(onApply),pause=useRef(paused),generation=useRef(0);apply.current=onApply;pause.current=paused;
 const pick=sourcePicker();
 useEffect(()=>{if(!handle)return;let alive=true,running=false;const token=generation.current;
  const tick=async()=>{if(running||!alive||pause.current||document.visibilityState==="hidden")return;running=true;
   try{const data=await readSource(handle);if(!alive||generation.current!==token||pause.current)return;if(data.format!=="json"||data.raw.length>2000)throw Error();const p=validatePortfolioObservation(JSON.parse(data.raw));setStatus(apply.current(p));}
   catch{if(alive&&generation.current===token)setStatus("Unavailable · check source or permission; last value retained");}
   finally{running=false;}
  };void tick();const timer=window.setInterval(()=>void tick(),30000);return()=>{alive=false;window.clearInterval(timer);};
 },[handle]);
 return <section className="pf-panel"><h2>Automatic stocks &amp; funds value</h2><strong role="status">{status}</strong><small>Read the aggregate file created by ATLAS. No holdings, account IDs or connection from this vault to market services.</small>
 {handle?<button type="button" onClick={()=>{generation.current++;setHandle(null);setConsent(false);setStatus("Not connected");}}>Disconnect portfolio file</button>:pick?<><label className="pf-inline"><input type="checkbox" checked={consent} onChange={e=>{generation.current++;setConsent(e.target.checked);}}/> Approve this local synthetic portfolio file</label><button type="button" disabled={!consent} onClick={async()=>{const token=++generation.current;try{const f=await pick();if(token===generation.current&&f.length===1){setHandle(f[0]);setStatus("Checking…");}}catch{if(token===generation.current)setStatus("Not connected");}}}>Connect portfolio file</button></>:<small>Manual portfolio import is available below.</small>}
 <small>Refreshes while both workspaces are open and visible. Reconnect after locking or closing. The file is not encrypted; remove it when no longer needed.</small></section>;
}
