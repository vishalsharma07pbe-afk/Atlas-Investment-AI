// Explicit owner-approved recurrence patterns. Never infer merchant identity.
import {activeEntries,day,methods,validate,type Ledger,type Method} from "./ledger";
import {commitmentProgress,eligibleSettlement,isOccurrence,settleCommitment,type Settlement} from "./commitmentSettlement";
import type {Commitment} from "./operations";
export type SettlementRule={id:string;commitmentId:string;sourceAlias:string;signer:string;method:Method;kind:"Expense"|"Income";classification:string;paise:number};
import {categories,incomeCategories} from "./ledger";
const uuid=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(v);
export function readSettlementRules(raw:unknown,commitments:Commitment[]):SettlementRule[]{
 if(!Array.isArray(raw)||raw.length>300)throw Error("Recurring rule limit");
 const ids=new Set<string>(),targets=new Set<string>();
 return raw.map(v=>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="classification,commitmentId,id,kind,method,paise,signer,sourceAlias")throw Error("Invalid recurring rule fields");
 const r=v as Record<string,unknown>,c=commitments.find(c=>c.id===r.commitmentId);
 if(!uuid(r.id)||ids.has(r.id)||!uuid(r.commitmentId)||targets.has(r.commitmentId)||!uuid(r.sourceAlias)||typeof r.signer!=="string"||!/^[a-f0-9]{64}$/.test(r.signer)||!methods.includes(r.method as Method)||r.kind!=="Expense"&&r.kind!=="Income"||typeof r.classification!=="string"||!(r.kind==="Expense"?categories.filter(c=>c!=="Review") as readonly string[]:incomeCategories.filter(c=>c!=="Unclassified income") as readonly string[]).includes(r.classification)||!c||c.repeat==="Once"||r.paise!==c.paise||(r.kind==="Income")!==(c.kind==="Salary"||c.kind==="Other income"))throw Error("Invalid recurring rule");
 ids.add(r.id);targets.add(r.commitmentId);
 return {id:r.id,commitmentId:r.commitmentId,sourceAlias:r.sourceAlias,signer:r.signer,method:r.method as Method,kind:r.kind,classification:r.classification,paise:c.paise};
 });
}
function factReader(l:Ledger){
 const entries=new Map(activeEntries(l).map(e=>[e.id,e])),captures=new Map(l.captures.map(c=>[c.event.id,c])),bindings=new Map((l.walletState.sourceBindings??[]).map(b=>[b.sourceAlias,b.walletId])),assigned=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs[0]])),signers=new Map<string,Set<string>>();
 for(const c of l.captures){const alias=c.evidence?.sourceAlias;if(!alias)continue;const values=signers.get(alias)??new Set<string>();values.add(c.signer??"");signers.set(alias,values);}
 return (entryId:string)=>{
 const e=entries.get(entryId),capture=captures.get(entryId),alias=capture?.evidence?.sourceAlias;
 if(!e||!capture||capture.status!=="Confirmed"||capture.confidence!=="Reported"||!capture.signer||!alias||capture.evidence?.transferAlias||e.expenseSplit||e.kind!=="Expense"&&e.kind!=="Income"||capture.event.kind!==e.kind)return null;
 const wallet=bindings.get(alias);
 if(!wallet||assigned.get(entryId)!==wallet||signers.get(alias)?.size!==1)return null;
 const classification=e.kind==="Expense"?e.category:e.incomeCategory??"Unclassified income";
 if(classification==="Review"||classification==="Unclassified income")return null;
 return {sourceAlias:alias,signer:capture.signer,method:e.method,kind:e.kind,classification,paise:e.paise,date:e.date};
 };
}
export function approveSettlementRule(l:Ledger,settlementId:string){
 const s=l.operations.settlements?.find(s=>s.id===settlementId),c=l.operations.commitments.find(c=>c.id===s?.commitmentId),e=s?factReader(l)(s.entryId):null;
 if(!s||!c||!e||e.date!==s.dueOn||s.paise!==c.paise||e.paise!==s.paise||c.repeat==="Once")throw Error("Only an exact confirmed signed settlement can train a recurring rule");
 const {date,...pattern}=e;void date;
 const rule: SettlementRule={id:crypto.randomUUID(),commitmentId:c.id,...pattern};
 return validate({...l,operations:{...l.operations,settlementRules:[...(l.operations.settlementRules??[]).filter(r=>r.commitmentId!==c.id),rule]}});
}
function samePattern(a:NonNullable<ReturnType<ReturnType<typeof factReader>>>,r:SettlementRule){
 return a.sourceAlias===r.sourceAlias&&a.signer===r.signer&&a.method===r.method&&a.kind===r.kind&&a.classification===r.classification&&a.paise===r.paise;
}
export function applyRecurringRules(l:Ledger,newIds:Set<string>,now=day()){
 if(!newIds.size||!l.operations.settlementRules?.length)return l;
 const settled=new Set((l.operations.settlements??[]).map(s=>s.entryId)),entries=activeEntries(l);
 const facts=factReader(l),pool=entries.flatMap(e=>{const f=facts(e.id);return f?[{e,f}]:[];});
 const proposals:{r:SettlementRule;s:Omit<Settlement,"id">}[]=[];
 const paid=new Set((l.operations.settlements??[]).map(s=>s.commitmentId+"/"+s.dueOn));
 const dates=[...new Set(pool.filter(({e})=>newIds.has(e.id)&&e.date<=now).map(({e})=>e.date))];
 for(const r of l.operations.settlementRules){
 const c=l.operations.commitments.find(c=>c.id===r.commitmentId);
 if(!c)continue;
 // Each observed due date is independently eligible. An older unpaid
 // occurrence remains outstanding instead of swallowing a later receipt.
 for(const dueOn of dates){
 if(!isOccurrence(c,dueOn)||paid.has(c.id+"/"+dueOn))continue;
 const matches=pool.filter(({e,f})=>f.date===dueOn&&samePattern(f,r)&&eligibleSettlement(e,c)===r.paise);
 if(matches.length!==1||!newIds.has(matches[0].e.id)||settled.has(matches[0].e.id))continue;
 proposals.push({r,s:{commitmentId:c.id,dueOn,entryId:matches[0].e.id,paise:r.paise}});
 }
 }
 let next=l;
 for(const p of proposals){if(proposals.filter(x=>x.s.entryId===p.s.entryId).length!==1)continue;next=settleCommitment(next,p.s.commitmentId,p.s.dueOn,p.s.entryId,p.s.paise);}
 return next;
}
export function revokeSettlementRule(l:Ledger,commitmentId:string){
 return validate({...l,operations:{...l.operations,settlementRules:(l.operations.settlementRules??[]).filter(r=>r.commitmentId!==commitmentId)}});
}
export function subscriptionReviews(l:Ledger,now=day()){
 if(!l.operations.settlementRules?.length)return [];
 const progress=commitmentProgress(l,now),facts=factReader(l),pool=activeEntries(l).flatMap(e=>{const f=facts(e.id);return f?[{e,f}]:[];});
 return progress.flatMap(p=>{
 const r=l.operations.settlementRules?.find(r=>r.commitmentId===p.commitment.id);
 if(!r||p.commitment.kind!=="Subscription"||p.paid!==0)return [];
 const candidates=pool.filter(({e,f})=>f.date===p.dueOn&&f.sourceAlias===r.sourceAlias&&f.signer===r.signer&&f.method===r.method&&f.kind===r.kind&&f.classification===r.classification&&!(l.operations.settlements??[]).some(s=>s.entryId===e.id));
 if(candidates.length!==1||candidates[0].f.paise===r.paise)return [];
 return [{id:r.id,dueOn:p.dueOn,expected:r.paise,observed:candidates[0].f.paise,difference:candidates[0].f.paise-r.paise}];
 });
}
