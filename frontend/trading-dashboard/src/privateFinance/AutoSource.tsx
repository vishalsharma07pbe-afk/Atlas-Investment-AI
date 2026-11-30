import {useEffect,useRef,useState} from "react";
import {readSource,sourcePicker,type SourceHandle} from "./sourceRefresh";
import {pinExporterKey,verifySignedPayments,type ExporterKey} from "./signedPayments";
export default function AutoSource({onApply,paused}:{onApply:(raw:string,format:"json"|"csv",signer?:string)=>void;paused:boolean}){
 const [handle,setHandle]=useState<SourceHandle|null>(null),[consent,setConsent]=useState(false),[state,setState]=useState("Not connected"),[last,setLast]=useState<string|null>(null);
 const [signed,setSigned]=useState(false),[publicKey,setPublicKey]=useState(""),[pinned,setPinned]=useState<ExporterKey|null>(null);
 const apply=useRef(onApply);apply.current=onApply;
 const pause=useRef(paused);pause.current=paused;
 const generation=useRef(0);
 const picker=sourcePicker();
 async function connect(){
  if(!consent||!picker)return;
  const token=++generation.current;
  try{const files=await picker();if(generation.current!==token)return;if(files.length!==1)throw Error();const key=signed?await pinExporterKey(publicKey):null;if(generation.current!==token)return;setPinned(key);setPublicKey("");setHandle(files[0]);setLast(null);setState("Checking source…");}
  catch{if(generation.current===token)setState("Source not connected");}
 }
 function disconnect(){generation.current++;setHandle(null);setPinned(null);setPublicKey("");setConsent(false);setLast(null);setState("Not connected");}
 useEffect(()=>{
  if(!handle)return;
  let alive=true,running=false,previous:string|null=null,failures=0,nextCheck=0;
  const token=generation.current;
  const tick=async()=>{
   if(!alive||running||pause.current||document.visibilityState==="hidden"||Date.now()<nextCheck)return;running=true;
   try{
    const data=await readSource(handle);if(!alive||generation.current!==token||pause.current)return;
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(data.raw)))).join(",");
    if(!alive||generation.current!==token||pause.current)return;
    if(digest!==previous){const verified=pinned?await verifySignedPayments(data.raw,pinned):null;if(!alive||generation.current!==token||pause.current)return;apply.current(verified?.raw??data.raw,verified?"json":data.format,verified?.signer);previous=digest;}
    failures=0;nextCheck=0;
    setLast(new Date().toLocaleTimeString());setState("Source checked");
   }catch(error){if(alive&&generation.current===token){if(error instanceof DOMException&&["NotAllowedError","SecurityError"].includes(error.name)){setState("Permission revoked · reconnect");setHandle(null);setPinned(null);}else{failures++;nextCheck=Date.now()+Math.min(300000,30000*2**Math.min(4,failures-1));setState("Source unavailable or rejected · previous records retained · retry scheduled");}}}
   finally{running=false;}
  };
  void tick();const timer=window.setInterval(()=>void tick(),30000);
  return()=>{alive=false;window.clearInterval(timer);};
 },[handle,pinned]);
 return <section className="pf-panel"><h2>Automatic payment updates</h2><div className="pf-review"><span>Approved local source</span><strong>{state}</strong></div>{last&&<small>Last successful check: {last}</small>}{pinned&&<small>Signature verification enabled · key {pinned.signer.slice(0,12)}</small>}
 {picker?<>{handle?<button type="button" onClick={disconnect}>Disconnect source</button>:<><label className="pf-inline"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> This file is already sanitized and will remain so.</label><label className="pf-inline"><input type="checkbox" checked={signed} onChange={e=>setSigned(e.target.checked)}/> Require a signed exporter packet</label>{signed&&<label>Approved exporter public key (base64 DER SPKI, not a private key)<input value={publicKey} maxLength={1024} autoComplete="off" onChange={e=>setPublicKey(e.target.value)}/></label>}<button type="button" disabled={!consent||signed&&!publicKey.trim()} onClick={()=>void connect()}>Connect sanitized file</button></>}</>:<small>Automatic file refresh is not supported in this browser. Manual sanitized import remains available.</small>}
 <small>Checks while this workspace is open and visible. Only the selected file, no email, statements, or bank access. Reconnect after locking or closing.</small><details><summary>Set up a payment connection</summary><div className="pf-review"><span>Authorized sanitized exporter</span><strong>Local file interface ready</strong></div><div className="pf-review"><span>Email and phone sources</span><strong>Disabled in strict mode</strong></div><small>Use an authorized external exporter that creates only the approved payment fields. The optional local adapter combines those files while ATLAS is closed; connect its output above. No bank or email credentials should be entered into ATLAS. The adapter output is a user-controlled sanitized file, not an encrypted vault.</small></details></section>;
}
