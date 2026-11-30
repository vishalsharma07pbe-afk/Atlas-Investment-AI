import {useEffect,useRef,useState} from "react";
import ExpenseSplitWorkspace from "./ExpenseSplitWorkspace";
import {activeEntries,addEntries,correct,categories,incomeCategories,classifyIncome,confirmMovementNature,isCreditMethod,isUnclassified,importSanitized,day,emptyLedger,kinds,methods,rupees,summarize,toPaise,validate,type Category,type IncomeCategory,type Kind,type Method,type Ledger} from "./ledger";
import WealthPlan from "./WealthPlan";
import ProtectionWorkspace from "./ProtectionWorkspace";
import {DebtDecisions} from "./DecisionScenarios";
import MoneyIntelligence from "./MoneyIntelligence";
import WalletWorkspace from "./WalletWorkspace";
import BudgetWorkspace from "./BudgetWorkspace";
import GuidanceWorkspace from "./GuidanceWorkspace";
import DecisionWorkspace from "./DecisionWorkspace";
import CaptureReview from "./CaptureReview";
import MoneyCommandCenter from "./MoneyCommandCenter";
import FinancialOverview from "./FinancialOverview";
import FinancialInsights from "./FinancialInsights";
import PrivateAnswers from "./PrivateAnswers";
import AutomationInbox from "./AutomationInbox";
import Notifications from "./Notifications";
import {unreadAlerts} from "./notifications";
import {categorize} from "./automation";
import {transferCandidates} from "./operations";
import AutoSource from "./AutoSource";
import {mergeSource} from "./sourceRefresh";
import {parseSanitizedCsv} from "./ingestion";
import {openVault,seal} from "./vault";
import {browserStore,startAutoSave,resumeAutoSave,type AutoSession} from "./localVault";
import {idleAction,PRIVATE_IDLE_MS} from "./idlePolicy";
import {isWorkspace,workspaceTitles,type Workspace} from "./workspace";
import {recordWealth} from "./wealthHistory";
import PublicValuations from "./PublicValuations";
import PortfolioAutoSource from "./PortfolioAutoSource";
import {applyPortfolioObservation} from "./portfolioImport";
import {applyMetalQuotes} from "./publicPack";
import "./private.css";

export default function PrivateFinance(){
 const [ledger,setLedger]=useState<Ledger|null>(null),[pass,setPass]=useState(""),[notice,setNotice]=useState(""),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false);
 const [autoSession,setAutoSession]=useState<AutoSession|null>(null),[autoState,setAutoState]=useState<"off"|"saving"|"saved"|"error">("off"),[hasLocal,setHasLocal]=useState(false);
 const [workspace,setWorkspace]=useState<Workspace>("home");
 const heading=useRef<HTMLHeadingElement>(null);
 const openWorkspace=(id:string)=>{if(isWorkspace(id))setWorkspace(id);};
 useEffect(()=>{if(workspace!=="home"){heading.current?.focus();heading.current?.scrollIntoView?.({block:"start"});}},[workspace]);
 const [incomeCategory,setIncomeCategory]=useState<IncomeCategory>("Unclassified income");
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
 function lock(){setWorkspace("home");currentLedger.current=null;setLedger(null);setAutoSession(null);setAutoState("off");setPass("");setAmount("");setBudgetAmount("");setNotice("");setDirty(false);setImportConfirmed(false);setRemember(false);setHidden(false);setKind("Expense");setIncomeCategory("Unclassified income");setMethod("Cash");setCategory("Review");setDate(day());setBudgetCategory("Food");setMonth(day().slice(0,7));}
 const lockRef=useRef(lock);lockRef.current=lock;
 useEffect(()=>{if(!ledger)return;activity.current=Date.now();const touch=()=>{activity.current=Date.now();};const tick=()=>{const action=idleAction(idleState.current,Date.now()-activity.current);if(action==="lock")lockRef.current();else if(action==="mask")setHidden(true);};
 window.addEventListener("pointerdown",touch);window.addEventListener("keydown",touch);window.addEventListener("focus",tick);const timer=window.setInterval(tick,Math.min(15000,PRIVATE_IDLE_MS));return()=>{window.removeEventListener("pointerdown",touch);window.removeEventListener("keydown",touch);window.removeEventListener("focus",tick);window.clearInterval(timer);};},[!!ledger]);
 async function eraseLocal(){if(!autoSession||busy||autoState==="saving")return;if(!confirm("Delete this saved browser vault? Exported backups are not deleted. This cannot be undone."))return;setBusy(true);try{await autoSession.erase();lock();setHasLocal(false);setNotice("Saved browser vault deleted.");}catch{setNotice("Could not delete safely. Another session may have changed the vault.");setAutoState("error");}finally{setBusy(false);}}
 const show=(n:number)=>hidden?"••••":rupees(n);
 const commit=(next:Ledger)=>{const observed=recordWealth(next);currentLedger.current=observed;setLedger(observed);setDirty(true);setNotice("");};
 async function load(file:File){
  setBusy(true);try{if(file.size>8000000)throw Error();setLedger(await openVault(await file.text(),pass));setDirty(false);setNotice("Vault opened");}catch{setNotice("Could not open vault. Check the file and passphrase.");}finally{setPass("");setBusy(false);}
 }
 async function save(){
  if(!ledger)return;
  setBusy(true);try{
   const blob=new Blob([await seal(ledger,pass)],{type:"application/json"});
   const url=URL.createObjectURL(blob),a=document.createElement("a");
   a.href=url;a.download="atlas-private-finance.atlas";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
   if(currentLedger.current===ledger)setDirty(false);setNotice("Encrypted vault exported. Keep it somewhere safe.");
  }catch{setNotice("Could not export. Use a passphrase of at least 12 characters.");}finally{setPass("");setBusy(false);}
 }
 if(!local)return <main><h1>Private money</h1><p>Available only on a secure local ATLAS installation.</p><a href="/">Back to ATLAS</a></main>;
 return <main className="private-finance">
 <header><a href={isolated?"http://127.0.0.1:5173/":"/"} rel="noreferrer" onClick={e=>{if(dirty&&!confirm("Leave without exporting your changes?"))e.preventDefault();}}>ATLAS / Home</a><div>{ledger&&!hidden&&<button type="button" aria-label="Notifications" onClick={()=>openWorkspace("pf-notifications")}>Notifications · {unreadAlerts(ledger,day()).length}</button>}<button onClick={()=>setHidden(!hidden)}>{hidden?"Show amounts":"Hide amounts"}</button>{ledger&&<button disabled={busy||autoState==="saving"} onClick={()=>{if(!dirty||confirm("Lock without saving your changes?"))lock();}}>Lock</button>}</div></header>
 <h1 ref={heading} tabIndex={-1}>{ledger?workspaceTitles[workspace]:"Your money"}</h1><p className="pf-muted">{isolated?"Isolated local preview":"Local engineering preview"} · use synthetic records until security review</p>
 {hidden&&<section className="pf-panel" role="status"><h2>Private details hidden</h2><small>Show amounts to resume your workspace.</small></section>}
 <fieldset disabled={busy} hidden={hidden} className="pf-fieldset">
 {!previewConfirmed?<section className="pf-panel"><h2>Preview with test data</h2><p>Private finance is not yet security-certified. Do not enter real financial information, credentials or original statements.</p><button type="button" onClick={()=>setPreviewConfirmed(true)}>Open test workspace</button></section>:!ledger?<section className="pf-panel"><h2>Open your private vault</h2><label>Passphrase<input type="password" autoComplete="off" value={pass} onChange={e=>setPass(e.target.value)}/></label>{hasLocal&&<button disabled={busy||pass.length<12} onClick={()=>void unlockAuto()}>Unlock saved vault</button>}<label>Open encrypted file<input type="file" accept=".atlas,application/json" disabled={busy} onChange={e=>{const f=e.target.files?.[0];if(f)void load(f);e.target.value="";}}/></label><button disabled={busy} onClick={()=>{setLedger(emptyLedger());setPass("");setDirty(true);setNotice("");}}>Start a new vault</button></section>:<>
 {workspace!=="home"&&<button type="button" className="pf-back" onClick={()=>openWorkspace("home")}>← Financial home</button>}
 {workspace==="home"&&<><MoneyCommandCenter ledger={ledger} show={show} onOpen={openWorkspace}/>
 <div className="pf-local-status" role="status">{autoState==="saved"?"Encrypted locally · saved":autoState==="saving"?"Saving encrypted changes…":autoState==="error"?"Saving stopped · export a backup":"Automatic saving is off"}{autoState==="off"&&<button type="button" onClick={()=>openWorkspace("pf-vault")}>Set up saving</button>}</div>
 <AutomationInbox ledger={ledger} show={show} onChange={next=>commit(validate(next))} onOpen={openWorkspace}/>
 <FinancialOverview ledger={ledger} show={show} onChange={next=>commit(validate(next))} onOpen={openWorkspace}/>
 </>}
 <Notifications ledger={ledger} visible={workspace==="pf-notifications"} paused={busy||hidden} onChange={next=>commit(validate(next))} onOpen={openWorkspace}/>
 {workspace==="pf-calendar"&&<FinancialInsights ledger={ledger} show={show} onChange={next=>commit(validate(next))} onOpen={openWorkspace}/>}
 {workspace==="pf-ask"&&<PrivateAnswers ledger={ledger} show={show} onOpen={openWorkspace} paused={hidden||busy}/>}
 {workspace==="pf-money"&&<section id="pf-money" className="pf-context"><h2 tabIndex={-1}>Money activity</h2><WalletWorkspace ledger={ledger} show={show} onChange={next=>commit(validate(next))}/><BudgetWorkspace ledger={ledger} show={show} onChange={next=>commit(validate(next))}/>
 {(()=>{const s=summarize(ledger,month),active=activeEntries(ledger);return <>
 <label className="pf-month">Month<input type="month" value={month} onChange={e=>setMonth(e.target.value)}/></label>
 <div className="pf-grid">{[["Money received",s.income],["Money spent",s.expenses],["New investments",s.invested],["Cash flow this month",s.cashFlow],["Recorded cash",s.balances.cash],["Recorded online money",s.balances.online],["Recorded card debt",-s.balances.card]].map(([n,v])=><section className="pf-panel" key={n}><small>{n}</small><strong>{show(Number(v))}</strong></section>)}</div>
 <div className="pf-columns"><section className="pf-panel"><h2>Where money went</h2>{s.unclassifiedCount>0&&<small>Provisional totals · {s.unclassifiedCount} movements need classification. This month: {show(s.unclassifiedDebit)} debited and {show(s.unclassifiedCredit)} credited, excluded from income and expenses.</small>}{transferCandidates(ledger,1).length>0&&<small>Provisional: possible self-transfers may inflate recorded income and spending. Review under Money intelligence.</small>}{categories.filter(c=>s.spending[c]!==0).map(c=><div className="pf-bar-row" key={c}><span>{c}</span><strong>{show(s.spending[c])}</strong><div className="pf-track"><i style={{width:Math.min(100,Math.abs(s.spending[c])/Math.max(1,...Object.values(s.spending).map(Math.abs))*100)+"%"}}/></div></div>)}{!s.expenses&&<small>No net recorded spending for this month.</small>}<h2>Where money came from</h2>{incomeCategories.filter(c=>s.incomeBreakdown[c]>0).map(c=><div className="pf-review" key={c}><span>{c}</span><strong>{show(s.incomeBreakdown[c])}</strong></div>)}{!s.income&&<small>No recorded income for this month.</small>}</section>
 <section className="pf-panel"><h2>Spending limits</h2>{s.budgets.map(b=><div className="pf-bar-row" key={b.category}><span>{b.category} · {b.status}</span><strong>{show(b.spent)} / {show(b.paise)}</strong><div className="pf-track"><i className={b.status==="Over limit"?"pf-over":""} style={{width:Math.max(0,Math.min(100,b.spent/b.paise*100))+"%"}}/></div></div>)}<form onSubmit={e=>{e.preventDefault();try{commit(validate({...ledger,budgets:[...ledger.budgets.filter(b=>b.month!==month||b.category!==budgetCategory),{month,category:budgetCategory,paise:toPaise(budgetAmount)}]}));setBudgetAmount("");}catch{setNotice("Check the budget amount and month.");}}}><label>Category<select value={budgetCategory} onChange={e=>setBudgetCategory(e.target.value as Category)}>{categories.filter(c=>c!=="Review").map(c=><option key={c}>{c}</option>)}</select></label><label>Monthly limit (₹)<input inputMode="decimal" value={budgetAmount} onChange={e=>setBudgetAmount(e.target.value)} required/></label><button>Set limit</button></form></section></div>
 <div className="pf-columns"><section className="pf-panel"><h2>Add money activity</h2><form onSubmit={e=>{e.preventDefault();try{commit(addEntries(ledger,[{id:crypto.randomUUID(),date,paise:toPaise(amount),kind,method:kind==="Opening card debt"?"Credit card":["Cash withdrawal","Cash deposit","Opening cash","Opening online"].includes(kind)?"Cash":method,category:["Expense","Refund"].includes(kind)?category:"Review",...(kind==="Income"?{incomeCategory}:{})}]));setAmount("");}catch{setNotice("Check the amount, date or opening balance.");}}}><label>What happened?<select value={kind} onChange={e=>setKind(e.target.value as Kind)}>{kinds.filter(k=>k!=="Wallet transfer").map(k=><option key={k}>{k}</option>)}</select></label><label>Amount (₹)<input inputMode="decimal" value={amount} onChange={e=>setAmount(e.target.value)} required/></label><details><summary>{date===day()?"Today":"Date: "+date}</summary><label>Date<input type="date" max={day()} value={date} onChange={e=>setDate(e.target.value)} required/></label></details>{!["Cash withdrawal","Cash deposit","Opening cash","Opening online","Opening card debt"].includes(kind)&&<label>Payment method<select value={method} onChange={e=>setMethod(e.target.value as Method)}>{methods.map(m=><option key={m}>{m}</option>)}</select></label>}{["Expense","Refund"].includes(kind)&&<label>Category<select value={category} onChange={e=>setCategory(e.target.value as Category)}>{categories.map(c=><option key={c}>{c}</option>)}</select></label>}{kind==="Income"&&<label>Income type<select value={incomeCategory} onChange={e=>setIncomeCategory(e.target.value as IncomeCategory)}>{incomeCategories.map(c=><option key={c}>{c}</option>)}</select></label>}<button>Save activity</button></form></section>
 <section className="pf-panel"><h2>Payments to review · {s.review}</h2>{active.filter(e=>isUnclassified(e.kind)).slice(0,100).map(e=><div className="pf-review" key={e.id}><span>{e.kind} · {e.date} · {show(e.paise)}</span><button type="button" onClick={()=>{if(confirm("Confirm this is "+(e.kind==="Unclassified debit"?"an actual expense":isCreditMethod(e.method)?"a card refund":"actual income")+"?"))try{commit(confirmMovementNature(ledger,e.id));}catch{setNotice("Resolve linked activity first.");}}}>{e.kind==="Unclassified debit"?"Expense":isCreditMethod(e.method)?"Card refund":"Income"}</button><button type="button" onClick={()=>setWorkspace("pf-intelligence")}>Review transfer</button></div>)}{s.review>0&&<label className="pf-inline"><input type="checkbox" checked={remember} onChange={e=>setRemember(e.target.checked)}/> Remember matching expense amount and method</label>}{active.filter(e=>e.date.startsWith(month+"-")&&["Expense","Refund"].includes(e.kind)&&e.category==="Review"&&!e.expenseSplit).map(e=><div className="pf-review" key={e.id}><span>{e.date} · {e.method} · {show(e.paise)}</span><select aria-label="Confirm category" value="Review" onChange={event=>{try{commit(categorize(ledger,e,event.target.value as Category,remember));}catch{setNotice("Could not categorize with this rule. Uncheck remember or review existing rules.");}}}>{categories.map(c=><option key={c}>{c}</option>)}</select></div>)}{!s.review&&<small>No payments waiting for a category.</small>}<details><summary>Review income classifications</summary>{active.filter(e=>e.kind==="Income"&&e.date.startsWith(month+"-")).slice(0,100).map(e=><div className="pf-review" key={e.id}><span>{e.date} · {show(e.paise)}</span><select aria-label="Income classification" value={e.incomeCategory??"Unclassified income"} onChange={event=>{try{commit(classifyIncome(ledger,e.id,event.target.value as IncomeCategory));}catch{setNotice("Could not classify income.");}}}>{incomeCategories.map(c=><option key={c}>{c}</option>)}</select></div>)}</details><ExpenseSplitWorkspace ledger={ledger} show={show} onChange={commit}/><h2>Recent activity</h2>{[...active].sort((a,b)=>b.date.localeCompare(a.date)).slice(0,20).map(e=><div className="pf-review" key={e.id}><span>{e.kind} · {e.method}<small>{e.date} · {e.kind==="Income"?e.incomeCategory??"Unclassified income":e.expenseSplit?"Split expense":e.category}</small></span><strong>{show(e.paise)}</strong><button type="button" onClick={()=>{if(confirm("Remove this activity from totals? Its correction history stays in your vault."))try{commit(correct(ledger,{id:crypto.randomUUID(),entryId:e.id,date:day(),action:"Void",category:null}));}catch{setNotice("This payment has a reconciliation link; resolve the linked activity before changing it.");}}}>Correct</button></div>)}</section></div></>;})()}
 </section>}
 <section className="pf-workspace" id="pf-capture" hidden={workspace!=="pf-capture"}><AutoSource paused={busy||hidden} onApply={(raw,format)=>{const l=currentLedger.current;if(!l)throw Error("Vault locked");const next=mergeSource(l,raw,format);if(next.changed)commit(next.ledger);}}/>{workspace==="pf-capture"&&<CaptureReview ledger={ledger} show={show} onChange={next=>commit(validate(next))}/>}</section>
 {workspace==="pf-intelligence"&&<section className="pf-workspace pf-open-workspace" id="pf-intelligence"><MoneyIntelligence ledger={ledger} month={month} show={show} onChange={next=>commit(validate(next))}/></section>}
 <section hidden={workspace!=="pf-wealth"}><PortfolioAutoSource paused={busy||hidden} onApply={p=>{const l=currentLedger.current;if(!l)throw Error("Vault locked");const next=applyPortfolioObservation(l,p);if(next.ledger!==l)commit(next.ledger);return next.status;}}/><PublicValuations paused={busy||hidden} onApply={pack=>{const l=currentLedger.current;if(!l)throw Error("Vault locked");const next=applyMetalQuotes(l,pack);if(next.changed)commit(next.ledger);return next.changed;}}/></section>
 {workspace==="pf-wealth"&&<section className="pf-workspace pf-open-workspace" id="pf-wealth"><WealthPlan ledger={ledger} balances={summarize(ledger,month).balances} show={show} onChange={next=>commit(validate(next))}/></section>}
 {workspace==="pf-protection"&&<section className="pf-workspace pf-open-workspace" id="pf-protection"><ProtectionWorkspace ledger={ledger} show={show} onChange={next=>commit(validate(next))}/><DebtDecisions ledger={ledger} show={show}/></section>}
 {workspace==="pf-invest"&&<DecisionWorkspace ledger={ledger} show={show}/>}
 {workspace==="pf-guidance"&&<section className="pf-workspace pf-open-workspace" id="pf-guidance"><GuidanceWorkspace ledger={ledger} show={show} onChange={next=>commit(validate(next))}/></section>}
 {workspace==="pf-vault"&&<section className="pf-workspace pf-open-workspace" id="pf-vault"><section className="pf-panel"><h2>Your private file</h2><label><span><input type="checkbox" checked={importConfirmed} onChange={e=>setImportConfirmed(e.target.checked)}/> My file contains only approved payment fields, no original statements or identities.</span></label><label>Import sanitized payments (approved JSON or CSV only)<input disabled={!importConfirmed||busy} type="file" accept=".json,.csv,application/json,text/csv" onChange={async e=>{const f=e.target.files?.[0];e.target.value="";if(!f)return;setBusy(true);try{if(f.size>1000000)throw Error();const raw=await f.text(),data=f.name.toLowerCase().endsWith(".csv")?parseSanitizedCsv(raw):JSON.parse(raw);const latest=currentLedger.current;if(!latest)throw Error("Vault locked");commit(importSanitized(latest,data));}catch{setNotice("Import rejected. Use only the approved sanitized payment format.");}finally{setBusy(false);setImportConfirmed(false);}}}/></label><label>Vault passphrase<input type="password" autoComplete="off" value={pass} onChange={e=>setPass(e.target.value)}/></label>{!autoSession&&typeof indexedDB!=="undefined"&&<button disabled={busy||pass.length<12} onClick={()=>{if(confirm("Save encrypted test records automatically in this browser? Clearing site data can remove them. Keep a separate encrypted backup."))void enableAuto();}}>Enable automatic saving</button>}<button disabled={busy||pass.length<12||autoState==="saving"} onClick={()=>void save()}>Export encrypted vault</button><small>{dirty?"Changes not exported yet.":"No pending changes."} Keep your encrypted file and passphrase; there is no recovery server.</small>{autoSession&&<button type="button" disabled={busy||autoState==="saving"} onClick={()=>void eraseLocal()}>Delete saved browser vault</button>}<small>After five minutes of inactivity, saved sessions lock. Unsaved or file-only work is hidden rather than discarded. Browser deletion cannot remove exports or guarantee physical erasure.</small></section></section>}
 </>}
 </fieldset>
 {notice&&<p role="status">{notice}</p>}
 <footer>Recorded activity only. Card repayments are not new spending. No bank connection, email access, or market valuation. Not a complete balance statement.</footer>
 </main>;
}
