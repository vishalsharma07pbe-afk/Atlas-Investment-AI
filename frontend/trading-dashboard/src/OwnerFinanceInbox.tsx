import {ReportDialog} from "./WorkspaceUI";
import {useEffect,useRef,useState} from "react";
import {createInboxKey,decryptInbox,inboxRecipient,type InboxKey} from "./privateFinance/encryptedInbox";
import type {Ledger} from "./privateFinance/ledger";
const ENDPOINT="/api/v1/finance/inbox";
type Inbox={revision:number;publicSpki:string|null;recipient:string|null;envelope:string|null};
function checked(raw:unknown):Inbox{
 if(!raw||typeof raw!=="object"||Object.keys(raw).sort().join(",")!=="envelope,publicSpki,recipient,revision")throw Error("Invalid inbox response");
 const p=raw as Inbox;
 if(!Number.isSafeInteger(p.revision)||p.revision<0||p.publicSpki!==null&&(typeof p.publicSpki!=="string"||p.publicSpki.length>1024)||p.recipient!==null&&(typeof p.recipient!=="string"||!/^[a-f0-9]{64}$/.test(p.recipient))||(p.publicSpki===null)!==(p.recipient===null)||p.envelope!==null&&(typeof p.envelope!=="string"||p.envelope.length>8000000||p.recipient===null))throw Error("Invalid inbox response");
 return p;
}
async function request(path="",method="GET",body?:unknown,signal?:AbortSignal){
 const res=await fetch(ENDPOINT+path,{method,credentials:"same-origin",cache:"no-store",redirect:"error",signal,...(body===undefined?{}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
 if(!res.ok)throw Error("Inbox request rejected");return checked(await res.json());
}
export default function OwnerFinanceInbox({ledger,paused,saved,onConsent,onImport}:{ledger:Ledger;paused:boolean;saved:boolean;onConsent:(enabled:boolean,key?:InboxKey)=>void;onImport:(clear:string,publicSpki:string)=>boolean}){
 const key=ledger.operations.inboxKey;
 const consent=ledger.operations.inboxImportEnabled===true;
 const [setupRequested,setSetupRequested]=useState(false);
 const [status,setStatus]=useState("Not connected"),[busy,setBusy]=useState(false),[inbox,setInbox]=useState<Inbox|null>(null);
 const latest=useRef({ledger,key,paused,saved,onConsent,onImport,consent});latest.current={ledger,key,paused,saved,onConsent,onImport,consent};
 const generation=useRef(0),lastImported=useRef<{envelope:string;ledger:Ledger}|null>(null),running=useRef(false);
 const [publisher,setPublisher]=useState<{token:string;expiresAt:string}|null>(null);
 const [copyStatus,setCopyStatus]=useState(""),[manualCopy,setManualCopy]=useState(false);
 const manualField=useRef<HTMLTextAreaElement>(null);
 useEffect(()=>{setManualCopy(false);setCopyStatus("");},[publisher,paused,consent]);
 useEffect(()=>{if(paused||!consent){setPublisher(null);if(paused)setSetupRequested(false);}},[paused,consent]);
 useEffect(()=>{return()=>{generation.current++;};},[]);
 useEffect(()=>{
  if(paused||!consent)return;
  let alive=true;const controller=new AbortController(),token=++generation.current;
  async function tick(){
   if(!alive||running.current||document.visibilityState==="hidden")return;
   running.current=true;
   try{
    const p=await request("", "GET",undefined,controller.signal);
    const current=latest.current;
    if(!alive||token!==generation.current||current.paused||!current.consent)return;
    setInbox(p);
    if(!current.key||p.publicSpki!==current.key.publicSpki){setStatus(p.recipient?"Different recipient registered; review before replacing":"No registered recipient");return;}
    if(!p.envelope){setStatus("Awaiting encrypted delivery · no payment snapshot received");return;}
    if(!current.saved){setStatus("Waiting for current changes to save");return;}
    if(lastImported.current?.envelope===p.envelope&&lastImported.current.ledger===current.ledger){setStatus("Encrypted snapshot verified against saved records");return;}
    const clear=await decryptInbox(p.envelope,current.key);
    if(!alive||token!==generation.current||latest.current.paused||!latest.current.consent||latest.current.key?.publicSpki!==current.key.publicSpki||!latest.current.saved)return;
    const before=latest.current.ledger;
    const changed=latest.current.onImport(clear,current.key.publicSpki);
    // Only an idempotent replay against a durably saved ledger is acknowledged.
    // A restored older backup (new ledger identity) must be checked again.
    if(changed){lastImported.current=null;setStatus("Encrypted payments applied; awaiting durable save");}
    else{lastImported.current={envelope:p.envelope,ledger:before};setStatus("Encrypted snapshot verified against saved records");}
   }catch{if(alive&&!controller.signal.aborted)setStatus("Inbox unavailable or rejected; existing records retained");}
   finally{running.current=false;}
  }
  const refresh=()=>{if(document.visibilityState!=="hidden")void tick();};
  refresh();const timer=window.setInterval(refresh,5000);
  document.addEventListener("visibilitychange",refresh);window.addEventListener("focus",refresh);
  return()=>{alive=false;controller.abort();window.clearInterval(timer);document.removeEventListener("visibilitychange",refresh);window.removeEventListener("focus",refresh);};
 },[consent,paused,key?.publicSpki]);
 async function enable(){
  if(paused||busy)return;
  if(!confirm("Enable automatic import of authorized sanitized test observations while this workspace is unlocked? No mailbox access is granted by this step."))return;
  const token=generation.current;setBusy(true);
  try{const k=key?undefined:await createInboxKey();if(token===generation.current&&!latest.current.paused){
   latest.current.onConsent(true,k);setSetupRequested(true);setStatus("Saving encrypted recipient…");
  }}catch{setStatus("Could not prepare recipient");}finally{setBusy(false);}
 }
 function pauseImport(){
  generation.current++;setSetupRequested(false);setPublisher(null);setInbox(null);onConsent(false);setStatus("Import paused");
 }
 useEffect(()=>{if(setupRequested&&saved&&key&&consent&&!paused&&!busy){setSetupRequested(false);void register();}},[setupRequested,saved,key,consent,paused,busy]);
 async function register(){
  if(!consent||paused||busy||!key||!saved)return;setBusy(true);
  try{const p=await request();if(latest.current.paused||!latest.current.consent||latest.current.key?.publicSpki!==key.publicSpki)return;if(p.recipient&&p.publicSpki!==key.publicSpki)throw Error("Revoke first");if(p.publicSpki===key.publicSpki){setInbox(p);setStatus("Encrypted inbox registered; awaiting authorized observations");return;}const next=await request("/recipient","PUT",{revision:p.revision,publicSpki:key.publicSpki});if(next.recipient!==await inboxRecipient(key))throw Error("Wrong recipient");setInbox(next);setStatus("Recipient registered. Awaiting authorized encrypted payments.");}catch{setStatus("Registration rejected; existing recipient retained");}finally{setBusy(false);}
 }
 async function publisherAction(create:boolean){
  if(!consent||paused||busy||!key||!saved||inbox?.publicSpki!==key.publicSpki)return;
  if(!confirm(create?"Create a 30-day inbox-only credential? Any previous publisher credential will stop working.":"Revoke the current inbox publisher? Existing payments remain."))return;
  const tokenGeneration=generation.current;setBusy(true);setPublisher(null);
  try{
   const res=await fetch(ENDPOINT+"/publisher",{method:create?"POST":"DELETE",credentials:"same-origin",cache:"no-store",redirect:"error"});
   if(!res.ok)throw Error("Publisher rejected");
   if(create){
    const p=await res.json();
    if(!p||Object.keys(p).sort().join(",")!=="expiresAt,token"||typeof p.token!=="string"||!/^[A-Za-z0-9_-]{43}$/.test(p.token)||typeof p.expiresAt!=="string"||!Number.isFinite(Date.parse(p.expiresAt))||Date.parse(p.expiresAt)<=Date.now())throw Error("Invalid credential");
    if(tokenGeneration===generation.current&&!latest.current.paused&&latest.current.consent){setPublisher(p);setStatus("Publisher created. Save its credential securely; it is displayed only now.");}
   }else setStatus("Publisher revoked");
  }catch{setStatus("Publisher request failed. Check connection or revoke before retrying.");}finally{setBusy(false);}
 }
 async function revoke(){
  if(!consent||paused||busy||!confirm("Revoke this inbox recipient and remove the pending encrypted source snapshot? Previously imported financial records remain."))return;setBusy(true);
  try{const p=await request();if(latest.current.paused||!latest.current.consent)return;if(p.recipient){const next=await request("/recipient?revision="+p.revision,"DELETE");setInbox(next);}generation.current++;lastImported.current=null;setPublisher(null);onConsent(false);setSetupRequested(false);setStatus("Inbox revoked; imported records retained");}catch{setStatus("Revocation rejected; reopen inbox to check");}finally{setBusy(false);}
 }
 async function publish(file:File){
  if(!key||!saved||!consent||paused||busy)return;setBusy(true);
  try{
   if(file.size>8000000)throw Error("Too large");const raw=await file.text();
   // Validate the recipient and approved payment schema before sending ciphertext.
   // The canonical ledger merge validates the packet again when importing.
   const clear=await decryptInbox(raw,key);
   const p=await request();
   if(latest.current.paused||!latest.current.consent||latest.current.key?.publicSpki!==key.publicSpki||!latest.current.saved||p.publicSpki!==key.publicSpki)throw Error("Recipient not active");
   const {mergeSource}=await import("./privateFinance/sourceRefresh");
   if(latest.current.paused||!latest.current.consent||latest.current.key?.publicSpki!==key.publicSpki||!latest.current.saved)throw Error("Recipient not active");
   mergeSource(ledger,clear,"json");
   const next=await request("/snapshot","PUT",{revision:p.revision,envelope:raw});setInbox(next);setStatus("Encrypted snapshot delivered; automatic import will check it.");
  }catch{setStatus("Encrypted snapshot rejected; previous source retained");}finally{setBusy(false);}
 }
 function pairingPacket(){
  if(!publisher||!inbox?.recipient||paused||!consent||Date.parse(publisher.expiresAt)<=Date.now())return null;
  const origin=window.location.origin;
  if(!["http://localhost:5173","http://127.0.0.1:5173","http://localhost:8088","http://127.0.0.1:8088"].includes(origin))return null;
  return JSON.stringify({version:1,origin,recipient:inbox.recipient,token:publisher.token,expiresAt:publisher.expiresAt});
 }
 function copyPairing(){
  const packet=pairingPacket();
  if(!packet){setCopyStatus("Setup package unavailable or expired. Create a new credential on the standard local ATLAS origin.");return;}
  // Safari requires clipboard writes to start in the original click gesture.
  // Do not open a blocking confirm dialog before invoking the clipboard API.
  try{
   if(!navigator.clipboard?.writeText)throw Error("Clipboard unavailable");
   void navigator.clipboard.writeText(packet).then(
    ()=>setCopyStatus("Setup package copied. Paste only into the local helper."),
    ()=>{setCopyStatus("Automatic copy failed. Use the manual copy option below.");setManualCopy(true);}
   );
  }catch{setCopyStatus("Automatic copy unavailable. Use the manual copy option below.");setManualCopy(true);}
 }
 function selectManual(){
  const field=manualField.current;
  if(field&&pairingPacket()){field.focus();field.select();setCopyStatus("Package selected. Press Command+C to copy, then paste into the local helper.");}
 }
 return <section className="pf-panel pf-connection-inbox"><div className="pf-section-heading"><h2>Secure payment inbox</h2><small>{consent?"Import enabled":"Import paused"}</small></div>
 <small>Approved test payments only. Raw messages and credentials stay outside ATLAS.</small><div className="pf-inbox-status" role="status">{status}</div>
 <div className="pf-inbox-actions">{!consent?<button type="button" disabled={paused||busy||!saved} onClick={()=>void enable()}>{key?"Resume authorized import":"Set up encrypted inbox"}</button>:<button type="button" className="pf-secondary" disabled={paused||busy} onClick={pauseImport}>Pause automatic import</button>}</div>
 {consent&&key&&inbox?.publicSpki!==key.publicSpki&&<button type="button" disabled={paused||busy||!saved||setupRequested} onClick={()=>void register()}>Register saved recipient</button>}
 {consent&&key&&inbox?.publicSpki===key.publicSpki&&<>
 <div className="pf-source-ready"><strong>Recipient registered</strong><small>Delivery requires a paired, authorized local collector.</small></div>
 <div className="pf-inbox-actions"><button type="button" disabled={paused||busy||!saved} onClick={()=>void publisherAction(true)}>Create local setup credential</button></div>
 {publisher&&!paused&&consent&&<section className="pf-panel"><small>One-time credential · expires {publisher.expiresAt}. Paste only into the local ATLAS helper. Do not share or save this package.</small><button type="button" onClick={copyPairing}>Copy local setup package</button><button type="button" className="pf-secondary" onClick={()=>setManualCopy(v=>!v)}>{manualCopy?"Hide manual package":"Manual copy instead"}</button>{manualCopy&&pairingPacket()&&<><label>Private setup package (local use only)<textarea ref={manualField} readOnly value={pairingPacket()??""} rows={4} autoComplete="off" spellCheck={false} autoCorrect="off" autoCapitalize="off"/></label><button type="button" onClick={selectManual}>Select package — then press Command+C</button></>}<small role="status" aria-live="polite">{copyStatus}</small><button type="button" className="pf-secondary" onClick={()=>setPublisher(null)}>Hide credential</button></section>}
 <ReportDialog title="Advanced inbox controls" retainContent><button type="button" disabled={paused} onClick={()=>{const url=URL.createObjectURL(new Blob([key.publicSpki+"\\n"],{type:"text/plain"})),a=document.createElement("a");a.href=url;a.download="atlas-inbox-recipient.txt";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}}>Export public recipient key</button><label>Upload encrypted cumulative payment snapshot<input type="file" accept=".json,application/json" disabled={paused||busy||!saved} onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)void publish(f);}}/></label><button type="button" disabled={paused||busy||!saved} onClick={()=>void publisherAction(false)}>Revoke publisher credential</button></ReportDialog>
 </>}
 {inbox?.recipient&&<ReportDialog title="Disconnect inbox" retainContent><small>Removes the registered recipient and pending snapshot, not previously imported records.</small><button type="button" disabled={!consent||paused||busy} onClick={()=>void revoke()}>Revoke payment inbox</button></ReportDialog>}
 <small>Import resumes after vault unlock. Confirm observations before counting them as completed payments.</small></section>;
}
