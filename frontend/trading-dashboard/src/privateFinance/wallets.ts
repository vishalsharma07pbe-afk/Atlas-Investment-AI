// Anonymous wallet allocation is a projection of the existing balanced ledger.
// Never collect names, account numbers, card suffixes, UPI IDs or balances from banks.
import {activeEntries,day,postings,entry,validate,resolveMatch,methods,type Ledger,type Entry,type Method} from "./ledger";
export const accounts=["cash","online","card"] as const;
export type Account=typeof accounts[number];
// Source type is optional for older anonymous wallets; no institution or identifier is stored.
export const sourceTypesByAccount={
 cash:["Physical cash"],
 online:["Unspecified online","Bank account","Digital wallet","Prepaid balance","Broker cash"],
 card:["Unspecified credit","Credit card","Credit line","Overdraft","Pay later"]
} as const;
export type WalletSourceType=typeof sourceTypesByAccount[Account][number];
export type Wallet={id:string;account:Account;sourceType?:WalletSourceType};
export function walletSourceLabel(wallet:Wallet):WalletSourceType{return wallet.sourceType??sourceTypesByAccount[wallet.account][0];}
function sourceTypeFor(a:Account,v:unknown):v is WalletSourceType{return typeof v==="string"&&(sourceTypesByAccount[a] as readonly string[]).includes(v);}
type Assignment={entryId:string;legs:(string|null)[]};
type Route={method:Method;account:Account;walletId:string};
type Check={walletId:string;date:string;paise:number};
// Older bindings remain readable but require explicit re-approval before new automatic allocations.
export type SourceBinding={sourceAlias:string;walletId:string;signer?:string|null};
export type CardStatement={walletId:string;asOf:string;dueOn:string;balancePaise:number;minimumPaise:number};
export type CardTerms={walletId:string;limitPaise:number;billingDay:number};
export type WalletHold={walletId:string;asOf:string;paise:number};
export type WalletState={wallets:Wallet[];assignments:Assignment[];routes:Route[];checks:Check[];sourceBindings?:SourceBinding[];cardTerms?:CardTerms[];cardStatements?:CardStatement[];holds?:WalletHold[]};
const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const validId=(v:unknown):v is string=>typeof v==="string"&&UUID.test(v);
function date(v:unknown):v is string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;const d=new Date(v+"T00:00:00Z");return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v&&v<=day();}
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected wallet fields");return v as Record<string,unknown>;}
function list(v:unknown,max:number){if(!Array.isArray(v)||v.length>max)throw Error("Wallet limit");return v;}
function unique<T>(rows:T[],key:(v:T)=>string){if(new Set(rows.map(key)).size!==rows.length)throw Error("Duplicate wallet record");return rows;}
function account(v:unknown):v is Account{return accounts.includes(v as Account);}
export const emptyWalletState=():WalletState=>({wallets:[],assignments:[],routes:[],checks:[]});
export function walletLegs(e:Entry):[Account,number][]{return postings(e).filter((p):p is [Account,number]=>account(p[0]));}
export function validateWalletState(raw:unknown,entries:Entry[],voided:Set<string>){
 const hasHolds=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"holds");
 const hasBindings=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"sourceBindings");
 const hasTerms=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"cardTerms"),hasStatements=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"cardStatements");
 const v=exact(raw,["wallets","assignments","routes","checks",...(hasBindings?["sourceBindings"]:[]),...(hasTerms?["cardTerms"]:[]),...(hasStatements?["cardStatements"]:[]),...(hasHolds?["holds"]:[])]);
 const wallets=unique(list(v.wallets,100).map((x):Wallet=>{
  const typed=!!x&&typeof x==="object"&&Object.prototype.hasOwnProperty.call(x,"sourceType");
  const a=exact(x,typed?["id","account","sourceType"]:["id","account"]);
  if(!validId(a.id)||!account(a.account))throw Error("Invalid wallet");
  if(typed){if(!sourceTypeFor(a.account,a.sourceType))throw Error("Invalid funding source type");return {id:a.id,account:a.account,sourceType:a.sourceType};}
  return {id:a.id,account:a.account};
 }),x=>x.id);
 const ids=new Map(wallets.map(w=>[w.id,w.account])),byId=new Map(entries.map(e=>[e.id,e]));
 const assignments=unique(list(v.assignments,10000).map(x=>{
  const a=exact(x,["entryId","legs"]);if(!validId(a.entryId)||!byId.has(a.entryId)||!Array.isArray(a.legs))throw Error("Invalid wallet assignment");
  const legs=walletLegs(byId.get(a.entryId)!);
  if(a.legs.length!==legs.length||a.legs.some((id,i)=>id!==null&&(!validId(id)||ids.get(id)!==legs[i][0])))throw Error("Wallet type mismatch");
  return {entryId:a.entryId,legs:a.legs as (string|null)[]};
 }),x=>x.entryId);
 const routes=unique(list(v.routes,100).map(x=>{
  const a=exact(x,["method","account","walletId"]);
  if(!methods.includes(a.method as Method)||!account(a.account)||!validId(a.walletId)||ids.get(a.walletId)!==a.account)throw Error("Invalid wallet routing");
  return {method:a.method as Method,account:a.account,walletId:a.walletId};
 }),x=>x.method+"/"+x.account);
 const checks=unique(list(v.checks,2000).map(x=>{
  const a=exact(x,["walletId","date","paise"]);
  if(!validId(a.walletId)||!ids.has(a.walletId)||!date(a.date)||typeof a.paise!=="number"||!Number.isSafeInteger(a.paise)||Math.abs(a.paise)>100000000000||ids.get(a.walletId)==="cash"&&a.paise<0)throw Error("Invalid wallet balance check");
  return {walletId:a.walletId,date:a.date,paise:a.paise};
 }),x=>x.walletId+"/"+x.date);
 const assigned=new Map(assignments.map(a=>[a.entryId,a.legs]));
 for(const e of entries.filter(e=>e.kind==="Wallet transfer")){
  const a=assigned.get(e.id);
  if(!a||a.length!==2||!a[0]||!a[1]||a[0]===a[1])throw Error("Transfer requires two different wallets");
 }
 // Never mix a pooled legacy opening with per-wallet openings. Assign the
 // old opening first; one active opening per distinct wallet is allowed.
 for(const kind of ["Opening cash","Opening online","Opening card debt"]){
  const opened=entries.filter(e=>e.kind===kind&&!voided.has(e.id)).map(e=>assigned.get(e.id)?.[0]??null);
  if(new Set(opened).size!==opened.length||opened.length>1&&opened.includes(null))throw Error("Resolve pooled opening before adding another wallet opening");
 }
 const sourceBindings=hasBindings?unique(list(v.sourceBindings,100).map(x=>{
  const pinned=!!x&&typeof x==="object"&&Object.prototype.hasOwnProperty.call(x,"signer");
  const b=exact(x,["sourceAlias","walletId",...(pinned?["signer"]:[])]);
  if(!validId(b.sourceAlias)||!validId(b.walletId)||!ids.has(b.walletId)||pinned&&b.signer!==null&&(typeof b.signer!=="string"||!/^[a-f0-9]{64}$/.test(b.signer)))throw Error("Invalid anonymous source binding");
  return {sourceAlias:b.sourceAlias,walletId:b.walletId,...(pinned?{signer:b.signer as string|null}:{})};
 }),b=>b.sourceAlias):[];
 // Different explicitly approved exporter aliases may describe the same wallet.
 // Each alias remains unique and all matching still requires explicit evidence.
 const isCard=(id:unknown):id is string=>validId(id)&&wallets.some(w=>w.id===id&&w.account==="card"&&(!w.sourceType||w.sourceType==="Credit card"||w.sourceType==="Unspecified credit"));
 const amount=(v:unknown,minimum=0):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=minimum&&v<=100000000000;
 const futureDate=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
 const cardTerms=hasTerms?unique(list(v.cardTerms,100).map((x):CardTerms=>{const r=exact(x,["walletId","limitPaise","billingDay"]);if(!isCard(r.walletId)||!amount(r.limitPaise,1)||!amount(r.billingDay,1)||r.billingDay>31)throw Error("Invalid card terms");return {walletId:r.walletId,limitPaise:r.limitPaise,billingDay:r.billingDay};}),x=>x.walletId):[];
 const cardStatements=hasStatements?unique(list(v.cardStatements,2000).map((x):CardStatement=>{const r=exact(x,["walletId","asOf","dueOn","balancePaise","minimumPaise"]);if(!isCard(r.walletId)||!date(r.asOf)||!futureDate(r.dueOn)||r.dueOn<=r.asOf||!amount(r.balancePaise)||!amount(r.minimumPaise)||r.minimumPaise>r.balancePaise)throw Error("Invalid card statement");return {walletId:r.walletId,asOf:r.asOf,dueOn:r.dueOn,balancePaise:r.balancePaise,minimumPaise:r.minimumPaise};}),x=>x.walletId+"/"+x.asOf):[];
 const holds=hasHolds?unique(list(v.holds,2000).map((x):WalletHold=>{const h=exact(x,["walletId","asOf","paise"]);if(!validId(h.walletId)||ids.get(h.walletId)!=="online"||!date(h.asOf)||!amount(h.paise))throw Error("Invalid recorded hold");return {walletId:h.walletId,asOf:h.asOf,paise:h.paise};}),h=>h.walletId+"/"+h.asOf):[];
 return {wallets,assignments,routes,checks,...(hasBindings?{sourceBindings}:{}),...(hasTerms?{cardTerms}:{}),...(hasStatements?{cardStatements}:{}),...(hasHolds?{holds}:{})};
}
export function routeEntry(state:WalletState,e:Entry):Assignment|null{
 const legs=walletLegs(e).map(([a])=>state.routes.find(r=>r.method===e.method&&r.account===a)?.walletId??null);
 return legs.some(Boolean)?{entryId:e.id,legs}:null;
}
export function walletBalances(l:Ledger,asOf=day()){
 const state=l.walletState,assigned=new Map(state.assignments.map(a=>[a.entryId,a.legs]));
 const totals=new Map(state.wallets.map(w=>[w.id,0])),unassigned:Record<Account,number>={cash:0,online:0,card:0};
 for(const e of activeEntries(l).filter(e=>e.date<=asOf)){
  const a=assigned.get(e.id);
  walletLegs(e).forEach(([account,paise],i)=>{const id=a?.[i];if(id)totals.set(id,(totals.get(id)??0)+paise);else unassigned[account]+=paise;});
 }
 return {wallets:state.wallets.map(w=>({...w,paise:totals.get(w.id)??0})),unassigned};
}
// A hold is a dated restriction on existing money, never an additional posting.
export function liquidAvailability(l:Ledger,now=day()){
 const b=walletBalances(l,now),latest=new Map<string,WalletHold>();
 for(const h of l.walletState.holds??[]){if(h.asOf<=now&&(!latest.has(h.walletId)||latest.get(h.walletId)!.asOf<h.asOf))latest.set(h.walletId,h);}
 const holds=[...latest.values()],restricted=holds.reduce((n,h)=>n+h.paise,0),gross=b.wallets.filter(w=>w.account!=="card").reduce((n,w)=>n+w.paise,0)+b.unassigned.cash+b.unassigned.online;
 const inconsistent=holds.some(h=>h.paise>0&&h.paise>(b.wallets.find(w=>w.id===h.walletId)?.paise??0));
 const stale=holds.some(h=>h.paise>0&&h.asOf!==now);
 return {gross,restricted,available:gross-restricted,holds,inconsistent,stale};
}
export function recordWalletHold(l:Ledger,walletId:string,asOf:string,paise:number){
 return validate({...l,walletState:{...l.walletState,holds:[...(l.walletState.holds??[]).filter(h=>h.walletId!==walletId||h.asOf!==asOf),{walletId,asOf,paise}]}});
}
export function assignWallet(l:Ledger,entryId:string,legs:(string|null)[]){
 if(!activeEntries(l).some(e=>e.id===entryId))throw Error("Choose active activity");
 return validate({...l,walletState:{...l.walletState,assignments:[...l.walletState.assignments.filter(a=>a.entryId!==entryId),{entryId,legs}]}});
}
export function walletOpening(l:Ledger,walletId:string,paise:number,date:string,id:string=crypto.randomUUID()){
 const w=l.walletState.wallets.find(a=>a.id===walletId);
 if(!w)throw Error("Unknown wallet");
 const e=entry({id,date,paise,kind:w.account==="cash"?"Opening cash":w.account==="online"?"Opening online":"Opening card debt",method:w.account==="card"?"Credit card":"Cash",category:"Review"});
 return validate({...l,entries:[...l.entries,e],walletState:{...l.walletState,assignments:[...l.walletState.assignments,{entryId:id,legs:[walletId]}]}});
}
export function walletTransfer(l:Ledger,from:string,to:string,paise:number,date:string,id:string=crypto.randomUUID()){
 const a=l.walletState.wallets.find(w=>w.id===from),b=l.walletState.wallets.find(w=>w.id===to);
 if(!a||!b||a.account==="card"||b.account==="card"||from===to)throw Error("Choose two different cash or online wallets");
 const kind=a.account===b.account?"Wallet transfer":a.account==="online"?"Cash withdrawal":"Cash deposit";
 const e=entry({id,date,paise,kind,method:kind==="Wallet transfer"&&a.account==="online"?"Bank":"Cash",category:"Review"});
 return validate({...l,entries:[...l.entries,e],walletState:{...l.walletState,assignments:[...l.walletState.assignments,{entryId:id,legs:[from,to]}]}});
}
// Historical reconciliation reprojects canonical postings, not independent
// saved balances. Every recorded check is compared after later corrections.
export function walletCheckHistory(l:Ledger,walletId:string,through=day()){
 const w=l.walletState.wallets.find(w=>w.id===walletId);
 if(!w)throw Error("Choose an existing anonymous wallet");
 const checks=l.walletState.checks.filter(c=>c.walletId===walletId&&c.date<=through).sort((a,b)=>a.date.localeCompare(b.date));
 const assignment=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs]));
 const movements=activeEntries(l).filter(e=>e.date<=through).flatMap(e=>walletLegs(e).flatMap(([account,paise],i)=>assignment.get(e.id)?.[i]===walletId&&account===w.account?[{date:e.date,paise}]:[])).sort((a,b)=>a.date.localeCompare(b.date));
 let recorded=0,index=0;
 return checks.map(c=>{
  while(index<movements.length&&movements[index].date<=c.date)recorded+=movements[index++].paise;
  const balance=w.account==="card"?-recorded:recorded;
  return {date:c.date,observed:c.paise,recorded:balance,difference:c.paise-balance};
 });
}
export function walletReview(l:Ledger){
 const balances=walletBalances(l);
 return balances.wallets.map(w=>{
  const check=l.walletState.checks.filter(c=>c.walletId===w.id).sort((a,b)=>b.date.localeCompare(a.date))[0];
  const history=walletCheckHistory(l,w.id),recorded=history.length?history[history.length-1].recorded:null;
  return {...w,check:check??null,difference:check&&recorded!==null?check.paise-(w.account==="card"?-recorded:recorded):null};
 });
}

/** Pair a bank debit with the matching card credit, or remove a duplicate card
 * credit when the original entry already posted both sides. User confirmation
 * and explicit card allocation are necessary; no account numbers. */
export function reconcileCardPayment(l:Ledger,debitId:string,creditId:string,walletId:string){
 const debit=activeEntries(l).find(e=>e.id===debitId),credit=activeEntries(l).find(e=>e.id===creditId),wallet=l.walletState.wallets.find(w=>w.id===walletId&&w.account==="card");
 if(!debit||!credit||!wallet||credit.kind!=="Unclassified credit")throw Error("Choose card payment records");
 const duplicate=debit.kind==="Credit card payment";
 const a=l.walletState.assignments.find(a=>a.entryId===debitId),b=l.walletState.assignments.find(a=>a.entryId===creditId);
 if(b?.legs[0]&&b.legs[0]!==walletId||duplicate&&a?.legs[1]&&a.legs[1]!==walletId)throw Error("Conflicting card allocation");
 const assignments=[...l.walletState.assignments.filter(a=>a.entryId!==creditId&&(!duplicate||a.entryId!==debitId)),{entryId:creditId,legs:[walletId]},...(duplicate?[{entryId:debitId,legs:[a?.legs[0]??null,walletId]}]:[])];
 const base=validate({...l,walletState:{...l.walletState,assignments}});
 return resolveMatch(base,{id:crypto.randomUUID(),leftId:debitId,rightId:creditId,kind:duplicate?"Card settlement duplicate":"Card settlement"});
}
export function cardOverview(l:Ledger,now=day()){
 const state=l.walletState,balances=walletBalances(l,now),assignments=new Map(state.assignments.map(a=>[a.entryId,a.legs]));
 const active=activeEntries(l).filter(e=>e.date<=now);
 return balances.wallets.filter(w=>w.account==="card").map(w=>{
  const terms=state.cardTerms?.find(t=>t.walletId===w.id)??null;
  const statement=state.cardStatements?.filter(s=>s.walletId===w.id&&s.asOf<=now).sort((a,b)=>b.asOf.localeCompare(a.asOf))[0]??null;
  const outstanding=Math.max(0,-w.paise);
  // Unknown card-side movements or unallocated card activity make issuer-style
  // remaining-balance estimates unsafe even if a historical check matched.
  const cardActivityUncertain=active.some(e=>walletLegs(e).some(([account],i)=>account==="card"&&(assignments.get(e.id)?.[i]===null||assignments.get(e.id)?.[i]===undefined||assignments.get(e.id)?.[i]===w.id&&["Unclassified debit","Unclassified credit"].includes(e.kind))));
  const recordedAtStatement=statement?Math.max(0,-(walletBalances(l,statement.asOf).wallets.find(x=>x.id===w.id)?.paise??0)):null;
  const statementDifference=statement&&recordedAtStatement!==null?statement.balancePaise-recordedAtStatement:null;
  const payments=statement?active.filter(e=>e.date>statement.asOf&&(e.kind==="Credit card payment"||e.kind==="Transfer in"&&e.cardSettlement)).reduce((n,e)=>n+walletLegs(e).reduce((sum,[account,p],i)=>sum+(account==="card"&&p>0&&assignments.get(e.id)?.[i]===w.id?p:0),0),0):0;
  // Payments are recorded after the statement, not issuer-confirmed allocation.
  return {...w,terms,statement,outstanding,recordedAtStatement,statementDifference,payments,statementRemaining:statement&&statementDifference===0&&!cardActivityUncertain?Math.max(0,statement.balancePaise-payments):null,minimumRemaining:statement&&statementDifference===0&&!cardActivityUncertain?Math.max(0,statement.minimumPaise-payments):null,cardActivityUncertain,utilization:terms&&!cardActivityUncertain?outstanding/terms.limitPaise:null,availableCredit:terms&&!cardActivityUncertain?Math.max(0,terms.limitPaise-outstanding):null};
 });
}
