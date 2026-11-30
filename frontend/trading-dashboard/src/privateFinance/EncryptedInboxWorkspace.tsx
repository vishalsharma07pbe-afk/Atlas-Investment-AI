import {useEffect,useRef,useState} from "react";
import {type Ledger} from "./ledger";
import {createInboxKey,decryptInbox,setInboxKey} from "./encryptedInbox";
import {MAX_SOURCE_BYTES,sourcePicker,mergeSource,type SourceHandle} from "./sourceRefresh";
export default function EncryptedInboxWorkspace({ledger,paused,onChange}:{ledger:Ledger;paused:boolean;onChange:(l:Ledger)=>void}){
 const latest=useRef(ledger);latest.current=ledger;const pause=useRef(paused);pause.current=paused;const change=useRef(onChange);change.current=onChange;
 const [handle,setHandle]=useState<SourceHandle|null>(null),[state,setState]=useState("Not connected"),[busy,setBusy]=useState(false),[consent,setConsent]=useState(false),generation=useRef(0);
 const key=ledger.operations.inboxKey,picker=sourcePicker();
 useEffect(()=>()=>{generation.current++;},[]);
 async function generate(){const token=++generation.current;setBusy(true);try{if(paused||!consent||key)return;const k=await createInboxKey();if(generation.current===token&&!pause.current&&!latest.current.operations.inboxKey){change.current(setInboxKey(latest.current,k));setState("Recipient created; save an encrypted backup before using it.");}}catch{if(generation.current===token)setState("Could not create recipient");}finally{if(generation.current===token)setBusy(false);}}
 function downloadPublic(){if(!key||paused)return;const a=document.createElement("a"),url=URL.createObjectURL(new Blob([key.publicSpki+"\n"],{type:"text/plain"}));a.href=url;a.download="atlas-inbox-recipient.txt";a.click();URL.revokeObjectURL(url);}
 async function connect(){if(!key||!picker||!consent||paused)return;const token=++generation.current;try{const files=await picker();if(generation.current===token&&!pause.current&&files.length===1){setHandle(files[0]);setState("Checking encrypted inbox");}}catch{if(generation.current===token)setState("Connection not established");}}
 async function applyFile(file:File,token:number){if(file.size>MAX_SOURCE_BYTES*2)throw Error("Inbox too large");const k=latest.current.operations.inboxKey;if(!k)throw Error("Missing recipient");const raw=await file.text(),clear=await decryptInbox(raw,k);
 if(generation.current!==token||pause.current||latest.current.operations.inboxKey?.publicSpki!==k.publicSpki)return false;
 const next=mergeSource(latest.current,clear,"json");if(next.changed)change.current(next.ledger);return true;}
 useEffect(()=>{
 if(!handle)return;let alive=true,running=false,previous="",failures=0,nextCheck=0;const token=generation.current;
 const tick=async()=>{if(!alive||running||pause.current||document.visibilityState==="hidden"||Date.now()<nextCheck)return;running=true;
 try{const file=await handle.getFile();if(!alive||generation.current!==token||pause.current)return;const stamp=file.lastModified+":"+file.size;if(stamp!==previous){if(!await applyFile(file,token))return;previous=stamp;}if(alive){setState("Encrypted snapshot checked");failures=0;nextCheck=0;}}
 catch(e){if(alive&&generation.current===token){setState("Encrypted inbox unavailable or rejected; existing records retained");if(e instanceof DOMException&&["NotAllowedError","SecurityError"].includes(e.name))setHandle(null);else{failures++;nextCheck=Date.now()+Math.min(300000,30000*2**Math.min(4,failures-1));}}}
 finally{running=false;}};
 void tick();const timer=window.setInterval(()=>void tick(),30000);return()=>{alive=false;window.clearInterval(timer);};
 },[handle]);
 return <section className="pf-panel"><h2>Encrypted background inbox</h2><small>Separate from the vault. The native collector receives only this profile's public recipient key; private decryption material remains inside the encrypted vault. Encryption alone does not prove transaction origin. Keep approved input files until imported.</small><label className="pf-inline"><input type="checkbox" checked={consent} onChange={e=>{setConsent(e.target.checked);if(!e.target.checked){generation.current++;setHandle(null);setBusy(false);}}}/> I approve already-sanitized local files only.</label>
 {!key?<button type="button" disabled={paused||busy||!consent} onClick={()=>void generate()}>Create private inbox recipient</button>:<><button type="button" disabled={paused} onClick={downloadPublic}>Export public recipient key</button><small>Save an encrypted vault backup before using this recipient. Never export a private key.</small>{picker&&(handle?<button type="button" onClick={()=>{generation.current++;setHandle(null);setState("Disconnected");}}>Disconnect inbox</button>:<button type="button" disabled={paused||!consent||busy} onClick={()=>void connect()}>Connect encrypted snapshot</button>)}<label>Import encrypted snapshot manually<input type="file" accept=".json,application/json" disabled={paused||!consent||busy||!!handle} onChange={async e=>{const file=e.target.files?.[0];e.target.value="";if(!file)return;const token=++generation.current;setBusy(true);try{if(await applyFile(file,token))setState("Encrypted snapshot imported");}catch{if(generation.current===token)setState("Encrypted snapshot rejected; existing records retained");}finally{if(generation.current===token)setBusy(false);}}}/></label></>}
 <small role="status">{state}</small><small>Automatic import runs only while this vault is unlocked and visible. Source permission is not retained after locking. No network, bank credentials or original statements.</small></section>;
}
