import {useEffect,useRef,useState} from "react";
import {activeEntries,addEntries,correct,categories,importSanitized,day,emptyLedger,kinds,methods,rupees,summarize,toPaise,validate,type Category,type Kind,type Method,type Ledger} from "./ledger";
import WealthPlan from "./WealthPlan";
import ProtectionWorkspace from "./ProtectionWorkspace";
import MoneyIntelligence from "./MoneyIntelligence";
import GuidanceWorkspace from "./GuidanceWorkspace";
import CaptureReview from "./CaptureReview";
import MoneyCommandCenter from "./MoneyCommandCenter";
import FinancialOverview from "./FinancialOverview";
import FinancialInsights from "./FinancialInsights";
import PrivateAnswers from "./PrivateAnswers";
import AutomationInbox from "./AutomationInbox";
import {categorize} from "./automation";
import AutoSource from "./AutoSource";
import {mergeSource} from "./sourceRefresh";
import {parseSanitizedCsv} from "./ingestion";
import {openVault,seal} from "./vault";
import {browserStore,startAutoSave,resumeAutoSave,type AutoSession} from "./localVault";
import {idleAction,PRIVATE_IDLE_MS} from "./idlePolicy";
import "./private.css";

export default function PrivateFinance(){
 const [ledger,setLedger]=useState<Ledger|null>(null),[pass,setPass]=useState(""),[notice,setNotice]=useState(""),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false);
 const [autoSession,setAutoSession]=useState<AutoSession|null>(null),[autoState,setAutoState]=useState<"off"|"saving"|"saved"|"error">("off"),[hasLocal,setHasLocal]=useState(false);
 const [kind,setKind]=useState<Kind>("Expense"),[method,setMethod]=useState<Method>("Cash"),[category,setCategory]=useState<Category>("Review"),[amount,setAmount]=useState(""),[date,setDate]=useState(day());
 const [remember,setRemember]=useState(false),[importConfirmed,setImportConfirmed]=useState(false),[previewConfirmed,setPreviewConfirmed]=useState(false);
 const [budgetCategory,setBudgetCategory]=useState<Category>("Food"),[budgetAmount,setBudgetAmount]=useState(""),[month,setMonth]=useState(day().slice(0,7)),[hidden,setHidden]=useState(false);
 useEffect(()=>{if(!dirty)return;const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue="";};window.addEventListener("beforeunload",warn);return()=>window.removeEventListener("beforeunload",warn);},[dirty]);
 const isolated=document.querySelector('meta[name="atlas-private-compartment"]')?.getAttribute("content")==="isolated";
 const local=["localhost","127.0.0.1","[::1]"].includes(location.hostname)&&window.isSecureContext;
 useEffect(()=>{if(!local||!previewConfirmed||ledger||typeof indexedDB==="undefined")return;let alive=true;void browserStore.read().then(v=>{if(alive)setHasLocal(v!==null);}).catch(()=>{});return()=>{alive=false;};},[local,previewConfirmed,ledger]);
 useEffect(()=>{if(!ledger||!autoSession||!dirty)return;let active=true;setAutoState("saving");
  void autoSession.save(ledger).then(()=>{if(active){setAutoState("saved");setDirty(false);setHasLocal(true);}}).catch(()=>{if(active){setAutoState("error");setNotice("Automatic save stopped. Export an encrypted backup before locking.");}});
  return()=>{active=false;};
 },[ledger,autoSession,dirty]);
 async function enableAuto(){if(!ledger||busy||autoSession)return;setBusy(true);try{const session=await startAutoSave(pass);setAutoSession(session);setDirty(true);setNotice("");}catch{setNotice("Could not enable local saving. An existing vault or unavailable browser storage may need attention.");}finally{setPass("");setBusy(false);}}
 async function unlockAuto(){setBusy(true);try{const opened=await resumeAutoSave(pass);setLedger(opened.ledger);setAutoSession(opened.session);setDirty(false);setAutoState("saved");setNotice("");}catch{setNotice("Could not unlock saved vault. Check the passphrase or use an encrypted backup.");}finally{setPass("");setBusy(false);}}
 const currentLedger=useRef(ledger);currentLedger.current=ledger;
 const activity=useRef(Date.now());
 const idleState=useRef({dirty,busy,saving:autoState==="saving",hasAutoSession:!!autoSession});idleState.current={dirty,busy,saving:autoState==="saving",hasAutoSession:!!autoSession};
 function lock(){currentLedger.current=null;setLedger(null);setAutoSession(null);setAutoState("off");setPass("");setAmount("");setBudgetAmount("");setNotice("");setDirty(false);setImportConfirmed(false);setRemember(false);setHidden(false);setKind("Expense");setMethod("Cash");setCategory("Review");setDate(day());setBudgetCategory("Food");setMonth(day().slice(0,7));}
 const lockRef=useRef(lock);lockRef.current=lock;
 useEffect(()=>{if(!ledger)return;activity.current=Date.now();const touch=()=>{activity.current=Date.now();};const tick=()=>{const action=idleAction(idleState.current,Date.now()-activity.current);if(action==="lock")lockRef.current();else if(action==="mask")setHidden(true);};
 window.addEventListener("pointerdown",touch);window.addEventListener("keydown",touch);window.addEventListener("focus",tick);const timer=window.setInterval(tick,Math.min(15000,PRIVATE_IDLE_MS));return()=>{window.removeEventListener("pointerdown",touch);window.removeEventListener("keydown",touch);window.removeEventListener("focus",tick);window.clearInterval(timer);};},[!!ledger]);
 async function eraseLocal(){if(!autoSession||busy||autoState==="saving")return;if(!confirm("Delete this saved browser vault? Exported backups are not deleted. This cannot be undone."))return;setBusy(true);try{await autoSession.erase();lock();setHasLocal(false);setNotice("Saved browser vault deleted.");}catch{setNotice("Could not delete safely. Another session may have changed the vault.");setAutoState("error");}finally{setBusy(false);}}
 const show=(n:number)=>hidden?"••••":rupees(n);
 const commit=(next:Ledger)=>{currentLedger.current=next;setLedger(next);setDirty(true);setNotice("");};
 async function load(file:File){
  setBusy(true);try{if(file.size>8000000)throw Error();setLedger(await openVault(await file.text(),pass));setDirty(false);setNotice("Vault opened");}catch{setNotice("Could not open vault. Check the file and passphrase.");}finally{setPass("");setBusy(false);}
 }
 async function save(){
  if(!ledger)return;
  setBusy(true);try{
   const blob=new Blob([await seal(ledger,pass)],{type:"application/json"});
   const url=URL.createObjectURL(blob),a=document.createElement("a");
   a.href=url;a.download="atlas-private-finance.atlas";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
   setDirty(false);setNotice("Encrypted vault exported. Keep it somewhere safe.");
  }catch{setNotice("Could not export. Use a passphrase of at least 12 characters.");}finally{setPass("");setBusy(false);}
 }
 if(!local)return <main><h1>Private money</h1><p>Available only on a secure local ATLAS installation.</p><a href="/">Back to ATLAS</a></main>;
 return <main className="private-finance">
 <header><a href={isolated?"http://127.0.0.1:5173/":"/"} rel="noreferrer" onClick={e=>{if(dirty&&!confirm("Leave without exporting your changes?"))e.preventDefault();}}>ATLAS / Home</a><div><button onClick={()=>setHidden(!hidden)}>{hidden?"Show amounts":"Hide amounts"}</button>{ledger&&<button disabled={busy||autoState==="saving"} onClick={()=>{if(!dirty||confirm("Lock without saving your changes?"))lock();}}>Lock</button>}</div></header>
 <h1>Your money</h1><p className="pf-muted">{isolated?"Isolated local preview":"Local engineering preview"} · use synthetic records until security review</p>
 {hidden&&<section className="pf-panel" role="status"><h2>Private details hidden</h2><small>Show amounts to resume your workspace.</small></section>}
 <fieldset disabled={busy} hidden={hidden} className="pf-fieldset">
 {!previewConfirmed?<section className="pf-panel"><h2>Preview with test data</h2><p>Private finance is not yet security-certified. Do not enter real financial information, credentials or original statements.</p><button type="button" onClick={()=>setPreviewConfirmed(true)}>Open test workspace</button></section>:!ledger?<section className="pf-panel"><h2>Open your private vault</h2><label>Passphrase<input type="password" autoComplete="off" value={pass} onChange={e=>setPass(e.target.value)}/></label>{hasLocal&&<button disabled={busy||pass.length<12} onClick={()=>void unlockAuto()}>Unlock saved vault</button>}<label>Open encrypted file<input type="file" accept=".atlas,application/json" disabled={busy} onChange={e=>{const f=e.target.files?.[0];if(f)void load(f);e.target.value="";}}/></label><button disabled={busy} onClick={()=>{setLedger(emptyLedger());setPass("");setDirty(true);setNotice("");}}>Start a new vault</button></section>:<>
 <MoneyCommandCenter ledger={ledger} show={show}/>
 <div className="pf-local-status" role="status">{autoState==="saved"?"Encrypted locally · saved":autoState==="saving"?"Saving encrypted changes…":autoState==="error"?"Saving stopped · export a backup":"Automatic saving is off"}{autoState==="off"&&<button type="button" onClick={()=>{const e=document.getElementById("pf-vault");if(e instanceof HTMLDetailsElement)e.open=true;e?.scrollIntoView?.({block:"start"});}}>Set up saving</button>}</div>
 <AutomationInbox ledger={ledger} show={show} onChange={next=>commit(validate(next))}/>
 <FinancialOverview ledger={ledger} show={show} onChange={next=>commit(validate(next))}/>
 <FinancialInsights ledger={ledger} show={show} onChange={next=>commit(validate(next))}/>
 <details className="pf-workspace"><summary>Ask ATLAS &amp; spending calendar</summary><PrivateAnswers ledger={ledger} show={show}/></details>
 <section id="pf-money" className="pf-context"><h2 tabIndex={-1}>Money activity</h2>
 {(()=>{const s=summarize(ledger,month),active=activeEntries(ledger);return <>
 <label className="pf-month">Month<input type="month" value={month} onChange={e=>setMonth(e.target.value)}/></label>
 <div className="pf-grid">{[["Money received",s.income],["Money spent",s.expenses],["New investments",s.invested],["Cash flow this month",s.cashFlow],["Recorded cash",s.balances.cash],["Recorded online money",s.balances.online],["Recorded card debt",-s.balances.card]].map(([n,v])=><section className="pf-panel" key={n}><small>{n}</small><strong>{show(Number(v))}</strong></section>)}</div>
 <div className="pf-columns"><section className="pf-panel"><h2>Where money went</h2>{categories.filter(c=>s.spending[c]!==0).map(c=><div className="pf-bar-row" key={c}><span>{c}</span><strong>{show(s.spending[c])}</strong><div className="pf-track"><i style={{width:Math.min(100,Math.abs(s.spending[c])/Math.max(1,...Object.values(s.spending).map(Math.abs))*100)+"%"}}/></div></div>)}{!s.expenses&&<small>No net recorded spending for this month.</small>}</section>
 <section className="pf-panel"><h2>Spending limits</h2>{s.budgets.map(b=><div className="pf-bar-row" key={b.category}><span>{b.category} · {b.status}</span><strong>{show(b.spent)} / {show(b.paise)}</strong><div className="pf-track"><i className={b.status==="Over limit"?"pf-over":""} style={{width:Math.max(0,Math.min(100,b.spent/b.paise*100))+"%"}}/></div></div>)}<form onSubmit={e=>{e.preventDefault();try{commit(validate({...ledger,budgets:[...ledger.budgets.filter(b=>b.month!==month||b.category!==budgetCategory),{month,category:budgetCategory,paise:toPaise(budgetAmount)}]}));setBudgetAmount("");}catch{setNotice("Check the budget amount and month.");}}}><label>Category<select value={budgetCategory} onChange={e=>setBudgetCategory(e.target.value as Category)}>{categories.filter(c=>c!=="Review").map(c=><option key={c}>{c}</option>)}</select></label><label>Monthly limit (₹)<input inputMode="decimal" value={budgetAmount} onChange={e=>setBudgetAmount(e.target.value)} required/></label><button>Set limit</button></form></section></div>
 <div className="pf-columns"><section className="pf-panel"><h2>Add money activity</h2><form onSubmit={e=>{e.preventDefault();try{commit(addEntries(ledger,[{id:crypto.randomUUID(),date,paise:toPaise(amount),kind,method:kind==="Opening card debt"?"Credit card":["Cash withdrawal","Cash deposit","Opening cash","Opening online"].includes(kind)?"Cash":method,category:["Expense","Refund"].includes(kind)?category:"Review"}]));setAmount("");}catch{setNotice("Check the amount, date or opening balance.");}}}><label>What happened?<select value={kind} onChange={e=>setKind(e.target.value as Kind)}>{kinds.map(k=><option key={k}>{k}</option>)}</select></label><label>Amount (₹)<input inputMode="decimal" value={amount} onChange={e=>setAmount(e.target.value)} required/></label><details><summary>{date===day()?"Today":"Date: "+date}</summary><label>Date<input type="date" max={day()} value={date} onChange={e=>setDate(e.target.value)} required/></label></details>{!["Cash withdrawal","Cash deposit","Opening cash","Opening online","Opening card debt"].includes(kind)&&<label>Payment method<select value={method} onChange={e=>setMethod(e.target.value as Method)}>{methods.map(m=><option key={m}>{m}</option>)}</select></label>}{["Expense","Refund"].includes(kind)&&<label>Category<select value={category} onChange={e=>setCategory(e.target.value as Category)}>{categories.map(c=><option key={c}>{c}</option>)}</select></label>}<button>Save activity</button></form></section>
 <section className="pf-panel"><h2>Payments to review · {s.review}</h2>{s.review>0&&<label className="pf-inline"><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/> Remember matching expense amount and method</label>}{active.filter(e=>e.date.startsWith(month+"-")&&["Expense","Refund"].includes(e.kind)&&e.category==="Review").map(e=><div className="pf-review" key={e.id}><span>{e.date} · {e.method} · {show(e.paise)}</span><select aria-label="Confirm category" value="Review" onChange={event=>{try{commit(categorize(ledger,e,event.target.value as Category,remember));}catch{setNotice("Could not categorize with this rule. Uncheck remember or review existing rules.");}}}>{categories.map(c=><option key={c}>{c}</option>)}</select></div>)}{!s.review&&<small>No payments waiting for a category.</small>}<h2>Recent activity</h2>{[...active].sort((a,b)=>b.date.localeCompare(a.date)).slice(0,20).map(e=><div className="pf-review" key={e.id}><span>{e.kind} · {e.method}<small>{e.date} · {e.category}</small></span><strong>{show(e.paise)}</strong><button type="button" onClick={()=>{if(confirm("Remove this activity from totals? Its correction history stays in your vault."))try{commit(correct(ledger,{id:crypto.randomUUID(),entryId:e.id,date:day(),action:"Void",category:null}));}catch{setNotice("This payment has a reconciliation link; resolve the linked activity before changing it.");}}}>Correct</button></div>)}</section></div></>;})()}
 </section>
 <details className="pf-workspace" id="pf-capture"><summary>Payment coverage <span aria-hidden="true">›</span></summary><AutoSource paused={busy||hidden} onApply={(raw,format)=>{const l=currentLedger.current;if(!l)throw Error("Vault locked");const next=mergeSource(l,raw,format);if(next.changed)commit(next.ledger);}}/><CaptureReview ledger={ledger} show={show} onChange={next=>commit(validate(next))}/></details>
 <details className="pf-workspace" id="pf-intelligence"><summary>What needs attention &amp; upcoming money <span aria-hidden="true">›</span></summary><MoneyIntelligence ledger={ledger} month={month} show={show} onChange={next=>commit(validate(next))}/></details>
 <details className="pf-workspace" id="pf-wealth"><summary>My wealth &amp; goals <span aria-hidden="true">›</span></summary><WealthPlan ledger={ledger} balances={summarize(ledger,month).balances} show={show} onChange={next=>commit(validate(next))}/></details>
 <details className="pf-workspace" id="pf-protection"><summary>Loans &amp; protection <span aria-hidden="true">›</span></summary><ProtectionWorkspace ledger={ledger} show={show} onChange={next=>commit(validate(next))}/></details>
 <details className="pf-workspace" id="pf-guidance"><summary>Plan, compare &amp; financial journeys <span aria-hidden="true">›</span></summary><GuidanceWorkspace ledger={ledger} show={show} onChange={next=>commit(validate(next))}/></details>
 <details className="pf-workspace" id="pf-vault"><summary>Import &amp; encrypted backup <span aria-hidden="true">›</span></summary><section className="pf-panel"><h2>Your private file</h2><label><span><input type="checkbox" checked={importConfirmed} onChange={e=>setImportConfirmed(e.target.checked)}/> My file contains only approved payment fields, no original statements or identities.</span></label><label>Import sanitized payments (approved JSON or CSV only)<input disabled={!importConfirmed||busy} type="file" accept=".json,.csv,application/json,text/csv" onChange={async e=>{const f=e.target.files?.[0];e.target.value="";if(!f)return;setBusy(true);try{if(f.size>1000000)throw Error();const raw=await f.text(),data=f.name.toLowerCase().endsWith(".csv")?parseSanitizedCsv(raw):JSON.parse(raw);commit(importSanitized(ledger,data));}catch{setNotice("Import rejected. Use only the approved sanitized payment format.");}finally{setBusy(false);setImportConfirmed(false);}}}/></label><label>Vault passphrase<input type="password" autoComplete="off" value={pass} onChange={e=>setPass(e.target.value)}/></label>{!autoSession&&typeof indexedDB!=="undefined"&&<button disabled={busy||pass.length<12} onClick={()=>{if(confirm("Save encrypted test records automatically in this browser? Clearing site data can remove them. Keep a separate encrypted backup."))void enableAuto();}}>Enable automatic saving</button>}<button disabled={busy||pass.length<12||autoState==="saving"} onClick={()=>void save()}>Export encrypted vault</button><small>{dirty?"Changes not exported yet.":"No pending changes."} Keep your encrypted file and passphrase; there is no recovery server.</small>{autoSession&&<button type="button" disabled={busy||autoState==="saving"} onClick={()=>void eraseLocal()}>Delete saved browser vault</button>}<small>After five minutes of inactivity, saved sessions lock. Unsaved or file-only work is hidden rather than discarded. Browser deletion cannot remove exports or guarantee physical erasure.</small></section></details>
 </>}
 </fieldset>
 {notice&&<p role="status">{notice}</p>}
 <footer>Recorded activity only. Card repayments are not new spending. No bank connection, email access, or market valuation. Not a complete balance statement.</footer>
 </main>;
}
