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
export default function OwnerFinanceInbox({ledger,paused,saved,onRecipient,onImport}:{ledger:Ledger;paused:boolean;saved:boolean;onRecipient:(key:InboxKey)=>void;onImport:(clear:string,publicSpki:string)=>boolean}){
 const key=ledger.operations.inboxKey;
 const [consent,setConsent]=useState(false),[status,setStatus]=useState("Not connected"),[busy,setBusy]=useState(false),[inbox,setInbox]=useState<Inbox|null>(null);
 const latest=useRef({ledger,key,paused,saved,onRecipient,onImport,consent});latest.current={ledger,key,paused,saved,onRecipient,onImport,consent};
 const generation=useRef(0),lastImported=useRef<{envelope:string;ledger:Ledger}|null>(null),running=useRef(false);
 const [publisher,setPublisher]=useState<{token:string;expiresAt:string}|null>(null);
 useEffect(()=>{if(paused||!consent)setPublisher(null);},[paused,consent]);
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
    if(!p.envelope){setStatus("Connected · awaiting an approved encrypted source");return;}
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
  void tick();const timer=window.setInterval(()=>void tick(),30000);
  return()=>{alive=false;controller.abort();window.clearInterval(timer);};
 },[consent,paused,key?.publicSpki]);
 async function generate(){
  if(!consent||paused||busy||key)return;const token=generation.current;setBusy(true);
  try{const k=await createInboxKey();if(token===generation.current&&latest.current.consent&&!latest.current.paused&&!latest.current.key){latest.current.onRecipient(k);setStatus("Recipient created. Save before connecting.");}}catch{setStatus("Could not create recipient");}finally{setBusy(false);}
 }
 async function register(){
  if(!consent||paused||busy||!key||!saved)return;setBusy(true);
  try{const p=await request();if(latest.current.paused||!latest.current.consent||latest.current.key?.publicSpki!==key.publicSpki)return;if(p.recipient&&p.publicSpki!==key.publicSpki)throw Error("Revoke first");const next=await request("/recipient","PUT",{revision:p.revision,publicSpki:key.publicSpki});if(next.recipient!==await inboxRecipient(key))throw Error("Wrong recipient");setInbox(next);setStatus("Recipient registered. Awaiting authorized encrypted payments.");}catch{setStatus("Registration rejected; existing recipient retained");}finally{setBusy(false);}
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
  try{const p=await request();if(latest.current.paused||!latest.current.consent)return;if(p.recipient){const next=await request("/recipient?revision="+p.revision,"DELETE");setInbox(next);}generation.current++;lastImported.current=null;setPublisher(null);setConsent(false);setStatus("Inbox revoked; imported records retained");}catch{setStatus("Revocation rejected; reopen inbox to check");}finally{setBusy(false);}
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
 return <section className="pf-panel"><h2>Connected payment inbox</h2><small>ATLAS stores only encrypted, already-sanitized snapshots for this owner. The private recipient key remains in your encrypted ledger. The source must keep its original approved records until reconciliation. Gmail and Outlook test collectors and the Android SMS companion can share the same encrypted archive. Device pairing, permissions and live-source acceptance remain separate.</small>
 <label className="pf-inline"><input type="checkbox" checked={consent} disabled={paused} onChange={e=>{generation.current++;setConsent(e.target.checked);setStatus(e.target.checked?"Checking connection…":"Import paused");if(!e.target.checked)setInbox(null);}}/> Enable authorized encrypted test-source import</label>
 {!key?<button type="button" disabled={!consent||paused||busy} onClick={()=>void generate()}>Create inbox recipient</button>:<><button type="button" disabled={!consent||paused||busy||!saved||inbox?.publicSpki===key.publicSpki} onClick={()=>void register()}>Register recipient with ATLAS</button>
 {inbox?.publicSpki===key.publicSpki&&<><button type="button" disabled={paused} onClick={()=>{const url=URL.createObjectURL(new Blob([key.publicSpki+"\n"],{type:"text/plain"})),a=document.createElement("a");a.href=url;a.download="atlas-inbox-recipient.txt";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}}>Export public recipient key</button><label>Upload encrypted cumulative payment snapshot<input type="file" accept=".json,application/json" disabled={!consent||paused||busy||!saved} onChange={e=>{const f=e.target.files?.[0];e.target.value="";if(f)void publish(f);}}/></label></>}</>}
 {inbox?.publicSpki===key?.publicSpki&&key&&<details><summary>Connect email or Android SMS sources</summary><p>Android: pair the owner-operated SMS preview with your desktop TLS receiver, grant restricted SMS permission where permitted, and enable scheduled collection. Use the same encrypted archive as email. SMS observations are pending until reviewed. iPhone supports selected-message automations only; no full inbox access. See the repository's native/android-sms/README.md for test-device setup.</p><p>For a trusted collector of already-sanitized test payment notices. Its credential can only read the public inbox recipient and publish encrypted cumulative records. It cannot access your portfolio or financial history.</p><button type="button" disabled={!consent||paused||busy||!saved} onClick={()=>void publisherAction(true)}>Create or rotate publisher credential</button><button type="button" disabled={!consent||paused||busy||!saved} onClick={()=>void publisherAction(false)}>Revoke publisher credential</button>{publisher&&!paused&&consent&&<section className="pf-panel"><label>Publisher credential (one-time display)<input readOnly type="password" autoComplete="off" value={publisher.token}/></label><small>Expires {publisher.expiresAt}. Save it in the trusted collector's secret store, never in source code.</small><button type="button" onClick={()=>{void navigator.clipboard.writeText(publisher.token).then(()=>setStatus("Credential copied"),()=>setStatus("Copy unavailable; select the credential instead"));}}>Copy credential</button><button type="button" onClick={()=>setPublisher(null)}>Hide credential</button></section>}</details>}
 {inbox?.recipient&&<button type="button" disabled={!consent||paused||busy} onClick={()=>void revoke()}>Revoke payment inbox</button>}
 <small role="status">{status}</small><small>Imports while unlocked and enabled. No raw emails, OTPs, identifiers or external AI. Encryption does not authenticate the source or prove payment completion.</small></section>;
}
