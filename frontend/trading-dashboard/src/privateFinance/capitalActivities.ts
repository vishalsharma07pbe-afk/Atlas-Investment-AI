// Explicit local cash-flow links. Amounts and balance observations are not market prices or tax basis certification.
import {activeEntries,day,isCreditMethod,validate,type Entry,type Ledger} from "./ledger";
import {assetKinds,type Asset,type AssetKind} from "./planning";
import type {Match} from "./operations";
export const capitalKinds=["Investment contribution","Investment redemption","Loan disbursement","Loan repayment","Personal lending","Personal recovery"] as const;
export type CapitalKind=typeof capitalKinds[number];
export type CapitalActivity={id:string;entryId:string;assetId:string;assetKind:AssetKind;kind:CapitalKind;principalPaise:number|null;interestPaise:number;feePaise:number;balanceBefore:number|null;beforeOn:string|null;balanceAfter:number;afterOn:string;reversedOn:string|null};
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const id=(v:unknown):v is string=>typeof v==="string"&&UUID.test(v);
const money=(v:unknown):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0&&v<=100000000000;
function date(v:unknown):v is string{return typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v&&v<=day();}
function member<T extends string>(v:unknown,opts:readonly T[]):v is T{return typeof v==="string"&&opts.includes(v as T);}
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected capital activity fields");return v as Record<string,unknown>;}
export function compatibleCapitalEntry(e:Entry,k:CapitalKind){
 if(isCreditMethod(e.method))return false;
 switch(k){
 case "Investment contribution":return e.kind==="Investment"||e.kind==="Unclassified debit";
 case "Investment redemption":case "Loan disbursement":return e.kind==="Unclassified credit";
 case "Loan repayment":return e.kind==="Debt payment"||e.kind==="Unclassified debit";
 case "Personal lending":return e.kind==="Unclassified debit";
 case "Personal recovery":return e.kind==="Unclassified credit";
 }
}
function personal(k:CapitalKind){return k==="Personal lending"||k==="Personal recovery";}
function debt(k:CapitalKind){return k==="Loan repayment"||k==="Loan disbursement";}
export function validateCapitalActivities(raw:unknown,entries:Entry[]):CapitalActivity[]{
 if(!Array.isArray(raw)||raw.length>5000)throw Error("Capital activity limit");
 const byId=new Map(entries.map(e=>[e.id,e])),ids=new Set<string>(),active=new Set<string>();
 return raw.map(v=>{
 const r=exact(v,["id","entryId","assetId","assetKind","kind","principalPaise","interestPaise","feePaise","balanceBefore","beforeOn","balanceAfter","afterOn","reversedOn"]);
 if(!id(r.id)||ids.has(r.id)||!id(r.entryId)||!id(r.assetId)||!member(r.assetKind,assetKinds)||!member(r.kind,capitalKinds)||!money(r.balanceAfter)||!date(r.afterOn)||!money(r.interestPaise)||!money(r.feePaise)||r.principalPaise!==null&&!money(r.principalPaise)||r.reversedOn!==null&&!date(r.reversedOn))throw Error("Invalid capital activity");
 const e=byId.get(r.entryId),k=r.kind,p=r.principalPaise as number|null;
 if(!e||!compatibleCapitalEntry(e,k)||debt(k)!==(r.assetKind==="Other debt")||personal(k)&&r.assetKind!=="Other asset"||r.afterOn<e.date||r.reversedOn!==null&&r.reversedOn<r.afterOn)throw Error("Invalid capital activity target");
 if(k==="Loan repayment"){if(p===null||p+r.interestPaise+r.feePaise!==e.paise)throw Error("Repayment allocation must equal payment");}
 else if(r.interestPaise||r.feePaise||k!=="Investment redemption"&&p!==e.paise)throw Error("Invalid principal allocation");
 if(personal(k)&&r.balanceBefore===null)throw Error("Personal debt requires linked balance update");
 if(r.balanceBefore===null){if(r.beforeOn!==null)throw Error("Invalid existing balance observation");}
 else{
 if(!money(r.balanceBefore)||!date(r.beforeOn)||r.beforeOn>e.date||r.afterOn!==e.date)throw Error("Invalid updated balance observation");
 if(k==="Loan repayment"&&r.balanceAfter!==r.balanceBefore-(p??0)||(k==="Loan disbursement"||k==="Personal lending")&&r.balanceAfter!==r.balanceBefore+e.paise||k==="Personal recovery"&&r.balanceAfter!==r.balanceBefore-e.paise)throw Error("Debt principal and balance do not reconcile");
 }
 if(r.reversedOn===null){if(active.has(e.id))throw Error("Activity already allocated");active.add(e.id);}ids.add(r.id);
 return {id:r.id,entryId:r.entryId,assetId:r.assetId,assetKind:r.assetKind,kind:k,principalPaise:p,interestPaise:r.interestPaise,feePaise:r.feePaise,balanceBefore:r.balanceBefore as number|null,beforeOn:r.beforeOn as string|null,balanceAfter:r.balanceAfter,afterOn:r.afterOn,reversedOn:r.reversedOn as string|null};
 });
}
export function validateCapitalLinks(activities:CapitalActivity[],assets:Asset[],matches:Match[],voided:Set<string>,pending:Set<string>,splitIds:Set<string>){
 const byId=new Map(assets.map(a=>[a.id,a]));
 for(const a of assets.filter(a=>a.personalDebt)){
  const t=a.personalDebt!,rows=activities.filter(r=>r.assetId===a.id&&r.reversedOn===null),advance=t.direction==="Lent"?"Personal lending":"Loan disbursement",repay=t.direction==="Lent"?"Personal recovery":"Loan repayment";
  let balance=0,last=t.openedOn;
  for(const [i,r] of rows.entries()){
   if((i===0?(r.kind!==advance||r.principalPaise!==t.originalPaise||r.afterOn!==t.openedOn):r.kind!==repay)||r.balanceBefore!==balance||r.beforeOn!==last||r.afterOn<last)throw Error("Personal debt history does not reconcile");
   balance=r.balanceAfter;last=r.afterOn;
  }
  if(balance!==a.valuePaise||last!==a.valuedOn)throw Error("Personal debt balance must follow linked activity");
 }
 for(const r of activities.filter(x=>x.reversedOn===null)){
 const a=byId.get(r.assetId);
 if(!a||a.kind!==r.assetKind||personal(r.kind)&&a.personalDebt?.direction!=="Lent"||a.valuedOn<r.afterOn||voided.has(r.entryId)||pending.has(r.entryId)||splitIds.has(r.entryId)||matches.some(m=>(m.leftId===r.entryId||m.rightId===r.entryId)&&!["Different payments","Separate movements","Rejected source match"].includes(m.kind)))throw Error("Resolve linked capital activity first");
 }
}
export function linkCapitalActivity(l:Ledger,input:{entryId:string;assetId:string;kind:CapitalKind;principalPaise:number|null;interestPaise:number;feePaise:number;observedValue:number|null}):Ledger{
 const e=activeEntries(l).find(x=>x.id===input.entryId),a=l.assets.find(x=>x.id===input.assetId);
 if(!e||!a||!compatibleCapitalEntry(e,input.kind)||debt(input.kind)!==(a.kind==="Other debt")||personal(input.kind)&&a.personalDebt?.direction!=="Lent"||a.personalDebt&&input.observedValue===null||e.capitalActivity||e.expenseSplit||l.captures.some(c=>c.event.id===e.id&&c.evidence?.transferAlias))throw Error("Choose an eligible movement and asset");
 const update=input.observedValue!==null;
 if(update&&(a.valuedOn>e.date||a.valuationEvidence||a.portfolioObservedAt))throw Error("Use already reflected valuation for newer or provider-observed values");
 if(!update&&a.valuedOn<e.date)throw Error("Record a balance observation covering this movement first");
 const r:CapitalActivity={id:crypto.randomUUID(),entryId:e.id,assetId:a.id,assetKind:a.kind,kind:input.kind,principalPaise:input.principalPaise,interestPaise:input.interestPaise,feePaise:input.feePaise,balanceBefore:update?a.valuePaise:null,beforeOn:update?a.valuedOn:null,balanceAfter:input.observedValue??a.valuePaise,afterOn:update?e.date:a.valuedOn,reversedOn:null};
 const assets=update?l.assets.map(x=>x.id===a.id?{...x,valuePaise:r.balanceAfter,valuedOn:r.afterOn}:x):l.assets;
 return validate({...l,assets,operations:{...l.operations,capitalActivities:[...(l.operations.capitalActivities??[]),r]}});
}
export function undoCapitalActivity(l:Ledger,id:string):Ledger{
 const rows=l.operations.capitalActivities??[],r=rows.find(x=>x.id===id&&x.reversedOn===null);
 if(!r)throw Error("Unknown capital activity");
 let assets=l.assets;
 if(r.balanceBefore!==null){
 const a=assets.find(x=>x.id===r.assetId);
 if(!a||a.valuePaise!==r.balanceAfter||a.valuedOn!==r.afterOn||a.valuationEvidence||a.portfolioObservedAt||rows.slice(rows.indexOf(r)+1).some(x=>x.assetId===r.assetId&&x.reversedOn===null))throw Error("Newer asset observations must be reconciled before undo");
 assets=assets.map(x=>x.id===r.assetId?{...x,valuePaise:r.balanceBefore!,valuedOn:r.beforeOn!}:x);
 }
 return validate({...l,assets,operations:{...l.operations,capitalActivities:rows.map(x=>x.id===id?{...x,reversedOn:day()}:x)}});
}
