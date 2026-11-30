// Anonymous wallet allocation is a projection of the existing balanced ledger.
// Never collect names, account numbers, card suffixes, UPI IDs or balances from banks.
import {activeEntries,day,postings,entry,validate,methods,type Ledger,type Entry,type Method} from "./ledger";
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
export type SourceBinding={sourceAlias:string;walletId:string};
export type WalletState={wallets:Wallet[];assignments:Assignment[];routes:Route[];checks:Check[];sourceBindings?:SourceBinding[]};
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
 const hasBindings=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"sourceBindings");
 const v=exact(raw,["wallets","assignments","routes","checks",...(hasBindings?["sourceBindings"]:[])]);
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
  const b=exact(x,["sourceAlias","walletId"]);
  if(!validId(b.sourceAlias)||!validId(b.walletId)||!ids.has(b.walletId))throw Error("Invalid anonymous source binding");
  return {sourceAlias:b.sourceAlias,walletId:b.walletId};
 }),b=>b.sourceAlias):[];
 if(new Set(sourceBindings.map(b=>b.walletId)).size!==sourceBindings.length)throw Error("Choose distinct wallets for source approvals");
 return {wallets,assignments,routes,checks,...(hasBindings?{sourceBindings}:{})};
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
export function walletReview(l:Ledger){
 const balances=walletBalances(l);
 return balances.wallets.map(w=>{
  const check=l.walletState.checks.filter(c=>c.walletId===w.id).sort((a,b)=>b.date.localeCompare(a.date))[0];
  const recorded=check?walletBalances(l,check.date).wallets.find(x=>x.id===w.id)?.paise??0:null;
  return {...w,check:check??null,difference:check&&recorded!==null?check.paise-(w.account==="card"?-recorded:recorded):null};
 });
}
