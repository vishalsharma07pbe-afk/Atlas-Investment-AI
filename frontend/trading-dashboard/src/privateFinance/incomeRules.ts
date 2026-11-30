// Explicit income classification learning from signed, approved anonymous sources.
import {activeEntries,classifyIncome,incomeCategories,methods,validate,type IncomeCategory,type Ledger,type Method} from "./ledger";
import {sourceReview} from "./sourceEvidence";
type KnownIncome=Exclude<IncomeCategory,"Unclassified income">;
type Pattern={sourceAlias:string;signer:string;method:Method;paise:number};
export type IncomeRule=Pattern&{id:string;category:KnownIncome};
const uuid=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(v);
const known=(v:unknown):v is KnownIncome=>typeof v==="string"&&v!=="Unclassified income"&&incomeCategories.includes(v as IncomeCategory);
const key=(p:Pattern)=>[p.sourceAlias,p.signer,p.method,p.paise].join("/");
export function readIncomeRules(raw:unknown):IncomeRule[]{
 if(!Array.isArray(raw)||raw.length>1000)throw Error("Income rule limit");
 const ids=new Set<string>(),patterns=new Set<string>();
 return raw.map(v=>{
  if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="category,id,method,paise,signer,sourceAlias")throw Error("Unexpected income rule fields");
  const r=v as Record<string,unknown>;
  if(!uuid(r.id)||ids.has(r.id)||!uuid(r.sourceAlias)||typeof r.signer!=="string"||!/^[a-f0-9]{64}$/.test(r.signer)||!methods.includes(r.method as Method)||typeof r.paise!=="number"||!Number.isSafeInteger(r.paise)||r.paise<=0||r.paise>100000000000||!known(r.category))throw Error("Invalid income rule");
  const rule={id:r.id,sourceAlias:r.sourceAlias,signer:r.signer,method:r.method as Method,paise:r.paise,category:r.category};
  const k=key(rule);if(patterns.has(k))throw Error("Conflicting income rule");ids.add(r.id);patterns.add(k);return rule;
 });
}
function facts(l:Ledger){
 const sources=new Map(sourceReview(l).map(r=>[r.alias,r])),assigned=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs[0]])),captures=new Map(l.captures.map(c=>[c.event.id,c])),linked=new Set(l.operations.matches.flatMap(m=>[m.leftId,m.rightId]));
 return activeEntries(l).flatMap(e=>{
  const c=captures.get(e.id),alias=c?.evidence?.sourceAlias,s=alias?sources.get(alias):undefined;
  // Local confirmation of a pending packet is not a signed final observation.
  if(e.kind!=="Income"||!c||c.event.kind!=="Income"||c.status!=="Confirmed"||c.confidence!=="Reported"||!c.signer||!alias||c.evidence?.transferAlias||linked.has(e.id)||!s?.walletId||!s.account||s.signer!==c.signer||assigned.get(e.id)!==s.walletId)return [];
  const p:Pattern={sourceAlias:alias,signer:c.signer,method:e.method,paise:e.paise};
  return [{id:e.id,pattern:p,category:e.incomeCategory??"Unclassified income" as IncomeCategory}];
 });
}
export function incomeRuleCandidates(l:Ledger){
 const rows=facts(l),conflicts=new Map<string,Set<KnownIncome>>();
 for(const r of rows){if(!known(r.category))continue;const k=key(r.pattern),set=conflicts.get(k)??new Set<KnownIncome>();set.add(r.category);conflicts.set(k,set);}
 return new Set(rows.filter(r=>known(r.category)&&conflicts.get(key(r.pattern))?.size===1).map(r=>r.id));
}
export function rememberIncomeRule(l:Ledger,entryId:string){
 const row=facts(l).find(r=>r.id===entryId);
 if(!row||!known(row.category)||!incomeRuleCandidates(l).has(entryId))throw Error("Choose a classified, signed, approved income record without conflicting evidence");
 const rules=l.operations.incomeRules??[],prior=rules.find(r=>key(r)===key(row.pattern));
 if(prior){if(prior.category!==row.category)throw Error("Revoke conflicting income rule first");return l;}
 return validate({...l,operations:{...l.operations,incomeRules:[...rules,{...row.pattern,id:crypto.randomUUID(),category:row.category}]}});
}
export function revokeIncomeRule(l:Ledger,id:string){
 if(!(l.operations.incomeRules??[]).some(r=>r.id===id))throw Error("Unknown income rule");
 return validate({...l,operations:{...l.operations,incomeRules:(l.operations.incomeRules??[]).filter(r=>r.id!==id)}});
}
export function applyIncomeRules(l:Ledger,newIds:Set<string>){
 if(!newIds.size||!l.operations.incomeRules?.length)return l;
 const rules=new Map(l.operations.incomeRules.map(r=>[key(r),r])),rows=facts(l),blocked=new Set<string>();
 for(const r of rows){const k=key(r.pattern),rule=rules.get(k);if(rule&&known(r.category)&&r.category!==rule.category)blocked.add(k);}
 let next=l;
 for(const r of rows){const k=key(r.pattern),rule=rules.get(k);if(newIds.has(r.id)&&r.category==="Unclassified income"&&rule&&!blocked.has(k))next=classifyIncome(next,r.id,rule.category);}
 return next;
}
