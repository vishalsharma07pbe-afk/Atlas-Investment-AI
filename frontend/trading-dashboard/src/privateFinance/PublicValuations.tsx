import {useEffect,useRef,useState} from "react";
import {configuredPublicKey,verifyPublicPack,type VerifiedPack} from "./publicPack";
import {sourcePicker,readSource,type SourceHandle} from "./sourceRefresh";
export default function PublicValuations({paused,onApply}:{paused:boolean;onApply:(p:VerifiedPack)=>number}){
 const [approved,setApproved]=useState(false),[handle,setHandle]=useState<SourceHandle|null>(null),[status,setStatus]=useState("Not connected"),[busy,setBusy]=useState(false);
 const generation=useRef(0),apply=useRef(onApply),pause=useRef(paused);apply.current=onApply;pause.current=paused;
 const picker=sourcePicker();
 useEffect(()=>()=>{generation.current++;},[]);
 async function consume(raw:string,token:number){
  const p=await verifyPublicPack(raw);
  if(generation.current!==token||pause.current)return false;
  const n=apply.current(p);setStatus(n?n+" metal values updated · "+p.issuedOn:"Verified pack · no newer eligible values · "+p.issuedOn);return true;
 }
 function disconnect(){generation.current++;setHandle(null);setApproved(false);setBusy(false);setStatus("Not connected");}
 useEffect(()=>{
  if(!handle)return;
  let running=false,alive=true,previous:string|null=null;const token=generation.current;
  const tick=async()=>{if(running||!alive||pause.current||document.visibilityState==="hidden")return;running=true;
   try{const data=await readSource(handle);if(!alive||token!==generation.current||pause.current)return;if(data.format!=="json")throw Error();if(data.raw!==previous){if(await consume(data.raw,token))previous=data.raw;}else{await verifyPublicPack(data.raw);}}
   catch{if(alive&&token===generation.current){setStatus("Public update stopped · invalid, expired or inaccessible pack");setHandle(null);}}
   finally{running=false;}
  };
  void tick();const timer=window.setInterval(()=>void tick(),60000);return()=>{alive=false;window.clearInterval(timer);};
 },[handle]);
 if(!configuredPublicKey)return <section className="pf-panel"><h2>Automatic metal values</h2><small>Unavailable · trusted public signing key not configured in this build. Manual recorded values remain available.</small></section>;
 return <section className="pf-panel"><h2>Automatic metal values</h2><strong role="status">{status}</strong><small>Only newer signed public gold/silver reference prices update recorded metal resale estimates. Existing quantity, purity and purchase cost stay local.</small>
 {!handle&&<><label className="pf-inline"><input type="checkbox" checked={approved} onChange={e=>{setApproved(e.target.checked);generation.current++;}}/> Allow this public pack to update eligible recorded metal values</label>
 <label>Import signed public pack<input type="file" accept=".json,application/json" disabled={!approved||busy} onChange={async e=>{const f=e.target.files?.[0];e.target.value="";if(!f)return;const token=++generation.current;setBusy(true);try{if(f.size>20000)throw Error();await consume(await f.text(),token);}catch{if(token===generation.current)setStatus("Public pack rejected");}finally{setBusy(false);}}}/></label>
 {picker&&<button type="button" disabled={!approved||busy} onClick={async()=>{const token=++generation.current;try{const f=await picker();if(token===generation.current&&f.length===1){setHandle(f[0]);setStatus("Checking public source…");}}catch{if(token===generation.current)setStatus("Not connected");}}}>Connect automatic public file</button>}</>}
 {handle&&<button type="button" onClick={disconnect}>Disconnect public file</button>}
 <small>Checks while unlocked and visible. Signed publisher input does not certify quote accuracy, licensing or a market offer. No private network request.</small></section>;
}
