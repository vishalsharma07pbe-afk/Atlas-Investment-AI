import {useEffect,useRef,useState} from "react";
import {portfolioObservation,type PortfolioPacket} from "./portfolioSnapshot";
type Writer={write:(data:string)=>Promise<void>;close:()=>Promise<void>;abort:()=>Promise<void>};
type Handle={createWritable:()=>Promise<Writer>};
export default function PortfolioPublisher({packet}:{packet:PortfolioPacket|null}){
 const latest=useRef(packet);latest.current=packet;
 const [handle,setHandle]=useState<Handle|null>(null),[status,setStatus]=useState("Not connected");
 const generation=useRef(0);
 const pick=(window as unknown as {showSaveFilePicker?: (options:unknown)=>Promise<Handle>}).showSaveFilePicker;
 useEffect(()=>{if(!handle)return;let running=false,alive=true;const token=generation.current;
  const tick=async()=>{if(running||!alive||generation.current!==token||document.visibilityState==="hidden")return;running=true;let w:Writer|undefined;
   try{w=await handle.createWritable();const p=portfolioObservation(latest.current);await w.write(JSON.stringify(p));if(!alive||generation.current!==token){await w.abort();return;}await w.close();w=undefined;if(alive&&generation.current===token)setStatus(p.valuation?"Publishing recorded total":"Valuation unavailable · no total published");}
   catch{if(w)try{await w.abort();}catch{/* already closed */}if(alive&&generation.current===token){setHandle(null);setStatus("Publishing stopped · check file permission");}}
   finally{running=false;}
  };void tick();const timer=window.setInterval(()=>void tick(),60000);return()=>{alive=false;window.clearInterval(timer);};
 },[handle]);
 if(!pick)return <small>Automatic local portfolio publishing requires a compatible browser. Manual export remains available.</small>;
 return <div className="sectionhead"><small role="status">{status} · local file, while open</small>{handle?<button className="secondary" type="button" onClick={()=>{generation.current++;setHandle(null);setStatus("Disconnected · delete the file if no longer needed");}}>Stop publishing</button>:<button className="secondary" type="button" onClick={async()=>{if(!confirm("Publish only the aggregate portfolio value and dates to a local unencrypted file every minute while open? Use synthetic data until private release is approved."))return;const token=++generation.current;try{const f=await pick.call(window,{suggestedName:"atlas-portfolio-local.json",types:[{description:"ATLAS local portfolio",accept:{"application/json":[".json"]}}]});if(token===generation.current){setHandle(f);setStatus("Connecting…");}}catch{if(token===generation.current)setStatus("Not connected");}}}>Enable local portfolio sync</button>}</div>;
}
