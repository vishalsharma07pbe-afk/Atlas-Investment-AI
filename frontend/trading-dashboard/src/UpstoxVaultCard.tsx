import {ReportDialog} from "./WorkspaceUI";
import {useEffect,useState} from "react";

function defaultExpiry(){return "";}


export default function UpstoxVaultCard({onConnected}:{onConnected?:()=>void|Promise<void>}){
 const [token,setToken]=useState(""),[expiresAt,setExpiresAt]=useState(defaultExpiry),[busy,setBusy]=useState(false),[notice,setNotice]=useState(""),[credentialRevision,setCredentialRevision]=useState(0);
 const [capability,setCapability]=useState<"LOADING"|"AVAILABLE"|"UNAVAILABLE_MASTER_KEY"|"UNAVAILABLE">("LOADING");
 useEffect(()=>{
  const controller=new AbortController();
  void fetch("/api/v1/broker/upstox/vault-capability",{signal:controller.signal}).then(async response=>{
   const value:unknown=await response.json();
   if(!response.ok||!value||typeof value!=="object")throw Error();
   const status=(value as Record<string,unknown>).credential_storage;
   if(status!=="AVAILABLE"&&status!=="UNAVAILABLE_MASTER_KEY")throw Error();
   if(!controller.signal.aborted)setCapability(status);
  }).catch(()=>{if(!controller.signal.aborted)setCapability("UNAVAILABLE");});
  return ()=>controller.abort();
 },[]);
 async function save(event:React.FormEvent){event.preventDefault();setBusy(true);setNotice("");try{const expiry=new Date(expiresAt);if(!Number.isFinite(expiry.getTime())||expiry<=new Date())throw Error("Choose the real future expiry shown for this token.");const response=await fetch("/api/v1/broker/upstox/token",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({accessToken:token,expiresAt:expiry.toISOString()})});if(!response.ok)throw Error((await response.json().catch(()=>null))?.message||"The token could not be stored.");setToken("");setCredentialRevision(value=>value+1);setNotice("Token stored securely. Provider access is verified only when a request succeeds.");await onConnected?.();}catch(error){setNotice(error instanceof Error?error.message:"Connection failed");}finally{setBusy(false);}}
 return <section className="panel glass provider-connect-card" aria-label="Market data and optional broker integration">
  <div><small className="section-kicker">MANUAL PORTFOLIO MODE</small><h2>Market data and saved holdings</h2><p>Your configured Analytics Token supplies market research and pricing. Manually entered holdings work without connecting a brokerage account.</p></div>
  {capability==="LOADING"&&<p role="status">Checking optional broker credential storage…</p>}
  {capability==="UNAVAILABLE_MASTER_KEY"&&<p role="status">Broker credential storage is unavailable because the ATLAS vault master key is not configured. Manually entered holdings and market-data research continue normally.</p>}
  {capability==="UNAVAILABLE"&&<p role="alert">Broker credential-storage status is unavailable. Manually entered holdings and market-data research continue normally.</p>}
  {capability==="AVAILABLE"&&<ReportDialog title="Optional broker account integration" className="terminal-broker-credentials" retainContent>
  <p className="muted tiny">Open this only if you choose to connect an account later. Account imports require separate authorized portfolio access.</p>
  <ReportDialog title="Manage optional account credential" className="terminal-broker-credentials" retainContent><form onSubmit={save}><label><span>Access token</span><input aria-label="Upstox access token" type="password" autoComplete="off" value={token} onChange={event=>setToken(event.target.value)} placeholder="Paste locally—not in chat" required/></label><label><span>Token expiry</span><input aria-label="Upstox token expiry" type="datetime-local" value={expiresAt} onChange={event=>setExpiresAt(event.target.value)} required/></label><button className="primary" disabled={busy||!token}>{busy?"Connecting…":"Save and connect"}</button></form></ReportDialog>
  {notice&&<p className="holding-notice" role="status">{notice}</p>}
  <AutomaticHoldingsSync key={`holdings-${credentialRevision}`}/>
  <EquityFillComparison/>
  <AutomaticExecutionSync key={`executions-${credentialRevision}`}/>
  <BrokerAccountEvidence/>
  <small className="muted">Enter the actual expiry shown by Upstox. This credential is encrypted and is only necessary for account-specific access; market pricing uses the configured read-only market-data connection.</small>
  </ReportDialog>}
 </section>;
}

function EquityFillComparison(){
 const [day,setDay]=useState(""),[busy,setBusy]=useState(false),[message,setMessage]=useState("");
 async function compare(kind:"fills"|"charges"|"executions"|"realised"){
   setBusy(true);setMessage("");
   try{
     const response=await fetch("/api/v1/portfolio/reconcile/upstox/equity-"+kind+"?day="+encodeURIComponent(day),{method:"POST"});
     if(!response.ok)throw Error();
     const result=await response.json();
     if(kind==="realised"){
       const comparisons:Record<string,string>={
         EXECUTION_EVIDENCE_REQUIRED:"Same-day broker sales evidence is unavailable",
         GROSS_EXECUTION_SALES_MATCH:"Gross sales match the saved broker executions",
         GROSS_EXECUTION_SALES_DIFFER:"Gross sales differ from the saved broker executions",
       };
       if(!["BROKER_REALISED_EQUITY_REPORTED","BROKER_REALISED_EQUITY_EMPTY"].includes(result.status)||
          result.report_date!==day||result.currency!=="INR"||result.tax_basis_verified!==false||result.settlement_verified!==false||
          !Number.isFinite(result.reported_gross_gain)||!Object.prototype.hasOwnProperty.call(comparisons,result.execution_comparison))throw Error();
       const gain=new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"}).format(result.reported_gross_gain);
       setMessage(`Reported realised equity gain or loss for ${day} is ${gain} before charges and taxes. ${comparisons[result.execution_comparison]}.`);
       return;
     }
     if(kind==="executions"){
       if(result.trade_date!==day||result.settlement_verified!==false||!Number.isSafeInteger(result.execution_count)||result.execution_count<0)throw Error();
       const notices:Record<string,string>={
         BROKER_EXECUTIONS_IMPORTED:`Saved ${result.execution_count} gross executions for ${day}.`,
         BROKER_EXECUTIONS_CURRENT:`The ${result.execution_count} stored gross executions for ${day} match the broker report.`,
         BROKER_ACCOUNT_MISMATCH:"The connected account differs from the one on the saved broker records.",
         BROKER_STATEMENT_CONFLICT:"The broker report changed. Gross execution matching for this date is suspended pending reconciliation.",
       };
       if(!Object.prototype.hasOwnProperty.call(notices,result.status))throw Error();
       setMessage(notices[result.status]);
       return;
     }
     if(kind==="charges"){
       if(result.status!=="BROKER_EQ_CHARGES_REPORTED"||result.report_date!==day||result.currency!=="INR"||result.settlement_verified!==false||
         typeof result.total!=="number"||!Number.isFinite(result.total)||result.total<0)throw Error();
       setMessage(`Reported equity charges for ${day} total ${new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"}).format(result.total)}. Settlement requires separate evidence.`);
       return;
     }
     const labels:Record<string,string>={GROSS_TOTALS_MATCH:"Gross totals match",EMPTY_DAY:"No executions or recorded trades",RECONCILIATION_REQUIRED:"Review differences"};
     const counts=[result.execution_count,result.matched_groups,result.unmatched_groups,result.unresolved_journal_rows];
     if(!Object.prototype.hasOwnProperty.call(labels,result.status)||result.trade_date!==day||!counts.every(v=>Number.isSafeInteger(v)&&v>=0))throw Error();
     setMessage(`${labels[result.status]} for ${day}. ${counts[0]} broker fills, ${counts[1]} matched security and side groups, ${counts[2]} unmatched groups, ${counts[3]} unresolved journal rows.`);
   }catch{setMessage("Comparison unavailable. Check the trading date and account access.");}
   finally{setBusy(false);}
 }
 return <ReportDialog title="Compare equity executions with your journal" className="terminal-broker-credentials" retainContent>
   <p>Compare one day of completed equity fills with your journal, or save the broker’s gross executions to verify eligible journal links. Settlement and fees require separate evidence.</p>
   <form onSubmit={e=>{e.preventDefault();void compare("fills");}}><label>Completed trading date<input type="date" value={day} required disabled={busy} onChange={e=>{setDay(e.target.value);setMessage("");}}/></label>
     <button disabled={!day||busy}>Read and compare fills</button>
     <button type="button" disabled={!day||busy} onClick={()=>void compare("executions")}>Save gross broker executions</button>
     <button type="button" disabled={!day||busy} onClick={()=>void compare("charges")}>Read reported charges</button>
     <button type="button" disabled={!day||busy} onClick={()=>void compare("realised")}>Check realised equity gains</button></form>
   {message&&<p role="status">{message}</p>}
 </ReportDialog>;
}

function BrokerAccountEvidence(){
 const [busy,setBusy]=useState(false),[message,setMessage]=useState("");
 async function read(kind:"broker-cash"|"fund-folios"){
   setBusy(true);setMessage("");
   try{
     const response=await fetch(`/api/v1/portfolio/reconcile/upstox/${kind}`,{method:"POST"});
     if(!response.ok)throw Error();
     const row=await response.json();
     const observed=new Date(row.observed_at);
     if(!Number.isFinite(observed.getTime()))throw Error();
     if(kind==="broker-cash"){
       const {cash_available_to_trade:cash,stock_sale_credit:sale,withdrawable_amount:withdrawable}=row;
       if(row.status!=="BROKER_CASH_REPORTED"||row.currency!=="INR"||row.settlement_verified!==false||
         typeof cash!=="number"||!Number.isFinite(cash)||typeof sale!=="number"||!Number.isFinite(sale)||sale<0||
         (withdrawable!=null&&(typeof withdrawable!=="number"||!Number.isFinite(withdrawable)||withdrawable<0)))throw Error();
       const format=new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"});
       setMessage(`Broker trading cash ${format.format(cash)} · Stock sale credit ${format.format(sale)} · ${
         withdrawable==null?"Withdrawable amount unavailable":`Withdrawable ${format.format(withdrawable)}`}.
         Individual trade settlement requires separate evidence.`);
       return;
     }
     const status:Record<string,string>={
       NO_REPORTED_FOLIOS:"No reported fund folios",
       BROKER_HOLDINGS_CHANGED:"Broker holdings changed during comparison. Retry after they stabilize",
       BROKER_FOLIO_GROSS_COSTS_MATCH:"Fund units and gross NAV costs match",
       BROKER_FOLIO_UNITS_MATCH:"Fund units match",
       BROKER_FOLIOS_PARTIALLY_RECONCILED:"Some fund folios match",
       BROKER_FOLIOS_UNRECONCILED:"Fund folios could not be reconciled",
     };
     const {reported_folios:folios,quantity_matches:units,gross_cost_matches:costs,completed_orders:orders}=row;
     if(!Object.prototype.hasOwnProperty.call(status,row.status)||row.tax_lots_verified!==false||
       ![folios,units,costs,orders].every(v=>Number.isSafeInteger(v)&&v>=0)||costs>units||units>folios)throw Error();
     setMessage(`${status[row.status]}. ${folios} folios, ${units} unit matches, ${costs} gross cost matches, ${orders} completed orders. Tax lots require separate evidence.`);
   }catch{setMessage("Account evidence unavailable. Check broker account access and try again.");}
   finally{setBusy(false);}
 }
 return <ReportDialog title="Check cash and fund folios" className="terminal-broker-credentials" retainContent>
   <div className="form-actions">
     <button type="button" disabled={busy} onClick={()=>void read("broker-cash")}>Read broker cash</button>
     <button type="button" disabled={busy} onClick={()=>void read("fund-folios")}>Reconcile fund folios</button>
   </div>
   {message&&<p role="status">{message}</p>}
 </ReportDialog>;
}

const EXECUTION_SYNC_URL="/api/v1/broker/upstox/equity-execution-sync";
const executionStatuses:Record<string,string>={
 DISABLED:"Disabled",SCHEDULER_DISABLED:"Scheduler disabled",PENDING:"Waiting for the next background check",
 TOKEN_REQUIRED:"Account token required",TOKEN_EXPIRED:"Account token expired",
 PUBLISHER_COOLDOWN:"Waiting for the broker’s retry window",RUNNING:"Checking linked fills",
 REAUTH_REQUIRED:"Broker authorization required",ACCESS_REJECTED:"Broker access rejected",
 REVIEW_REQUIRED:"Broker account or statement needs review",RETRY:"Waiting to retry",
 NO_PENDING_LINKED_DATES:"No linked dates awaiting verification",
};

export function AutomaticExecutionSync(){
 const [expanded,setExpanded]=useState(false),[state,setState]=useState<SyncStatus|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState("");
 useEffect(()=>{
  if(!expanded)return;
  const controller=new AbortController();
  async function load(){
   try{
    const response=await fetch(EXECUTION_SYNC_URL,{signal:controller.signal});
    const value:unknown=await response.json();
    if(!response.ok||!validStatus(value))throw Error();
    if(!controller.signal.aborted){setState(value);setError("");}
   }catch{if(!controller.signal.aborted)setError("Execution verification status is unavailable.");}
  }
  void load();return ()=>controller.abort();
 },[expanded]);
 async function update(){
  if(!state)return;
  setBusy(true);setError("");
  try{
   const response=await fetch(EXECUTION_SYNC_URL,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled:!state.enabled})});
   const value:unknown=await response.json();
   if(!response.ok||!validStatus(value))throw Error();
   setState(value);
  }catch{setError("Could not update automatic execution verification.");}
  finally{setBusy(false);}
 }
 return <ReportDialog title="Automatic verification of linked equity fills" className="terminal-broker-credentials" onOpenChange={setExpanded} retainContent>

  <p>Allow read-only Upstox queries for completed dates in the last 30 days when you have linked an equity journal entry to a research decision. Results verify gross fills. Cash and settlement require separate evidence.</p>
  {state&&<><p role="status">{executionStatuses[state.status]??"Execution verification status unavailable"}</p>
   <button type="button" disabled={busy||(!state.enabled&&state.status==="SCHEDULER_DISABLED")} onClick={()=>void update()}>{state.enabled?"Disable automatic fill verification":"Enable automatic fill verification"}</button></>}
  {error&&<p role="alert">{error}</p>}
 </ReportDialog>;
}

type SyncStatus={enabled:boolean;status:string;token_expires_at:string|null;last_attempt_at:string|null;last_success_at:string|null;next_attempt_at:string|null;error_code:string|null};
const SYNC_URL="/api/v1/broker/upstox/holdings-sync";
function validStatus(value:unknown):value is SyncStatus{
 return !!value&&typeof value==="object"&&"enabled" in value&&typeof value.enabled==="boolean"&&"status" in value&&typeof value.status==="string";
}
export function AutomaticHoldingsSync(){
 const [state,setState]=useState<SyncStatus|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState("");
 useEffect(()=>{
  const controller=new AbortController();
  async function read(){
   try{const response=await fetch(SYNC_URL,{signal:controller.signal});if(!response.ok)throw Error();
    const value:unknown=await response.json();if(!validStatus(value))throw Error();
    if(!controller.signal.aborted)setState(value);
   }catch{if(!controller.signal.aborted)setError("Automatic sync status unavailable.");}
  }
  void read();return ()=>controller.abort();
 },[]);
 async function action(enabled?:boolean){
  setBusy(true);setError("");
  try{
   const response=await fetch(SYNC_URL,enabled===undefined?undefined:{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled})});
   if(!response.ok)throw Error();
   const value:unknown=await response.json();if(!validStatus(value))throw Error();
   setState(value);
  }catch{setError("Unable to update automatic sync. Check its status before retrying.");}finally{setBusy(false);}
 }
 const format=(value:string|null|undefined)=>value?new Date(value).toLocaleString("en-IN",{timeZone:"Asia/Kolkata"}):"—";
 const blocked=state&&["TOKEN_EXPIRED","TOKEN_REQUIRED","REAUTH_REQUIRED","ACCESS_REJECTED"].includes(state.status);
 return <div className="provider-connect-card" aria-label="Automatic holdings synchronization">
   <h3>Automatic holdings synchronization</h3>
   <p className="muted tiny">Optional: reconcile broker-synced equity positions every 30 minutes when an authorized token is available. A successful complete snapshot may remove broker positions no longer held. Manual holdings are protected. No orders are placed.</p>
   {state&&<><p role="status">Automatic sync: {state.status.replace(/_/g," ")}</p>
     <p className="muted tiny">Last successful sync (IST): {format(state.last_success_at)} · Next eligible attempt (IST): {format(state.next_attempt_at)}</p>
     {state.error_code&&<p className="muted tiny">Last issue: {state.error_code.replace(/_/g," ")}</p>}
     {blocked&&<p>Review broker access or save a newly authorized token. ATLAS cannot renew access on your behalf.</p>}
     {state.status==="SCHEDULER_DISABLED"&&<p>Automatic broker holdings sync is disabled for this installation. Manually entered holdings remain available.</p>}</>}
   <div className="form-actions">
     {state&&<button type="button" className="primary" disabled={busy||(!state.enabled&&state.status==="SCHEDULER_DISABLED")} onClick={()=>void action(!state.enabled)}>{state.enabled?"Disable automatic holdings sync":"Enable automatic holdings sync"}</button>}
     <button type="button" disabled={busy} onClick={()=>void action()}>Refresh sync status</button>
   </div>
   {error&&<p role="alert">{error}</p>}
 </div>;
}
