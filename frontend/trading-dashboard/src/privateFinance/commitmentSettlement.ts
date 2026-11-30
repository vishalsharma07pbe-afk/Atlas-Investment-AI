// Explicit reconciliation of expected money with already recorded activity.
import {activeEntries,day,expenseAmount,isCreditMethod,validate,type Category,type Entry,type Ledger} from "./ledger";
import type {Commitment} from "./operations";
export type Settlement={id:string;commitmentId:string;dueOn:string;entryId:string;paise:number};
const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const uuid=(v:unknown):v is string=>typeof v==="string"&&UUID.test(v);
const date=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
export function commitmentDate(c:Commitment,i:number){
 const y=Number(c.nextOn.slice(0,4)),m=Number(c.nextOn.slice(5,7))-1+i*(c.repeat==="Yearly"?12:1),d=Number(c.nextOn.slice(8));
 return new Date(Date.UTC(y,m,Math.min(d,new Date(Date.UTC(y,m+1,0)).getUTCDate()))).toISOString().slice(0,10);
}
export function isOccurrence(c:Commitment,d:string){
 const months=(Number(d.slice(0,4))-Number(c.nextOn.slice(0,4)))*12+Number(d.slice(5,7))-Number(c.nextOn.slice(5,7));
 if(months<0||c.repeat==="Once"&&months!==0||c.repeat==="Yearly"&&months%12!==0)return false;
 return commitmentDate(c,c.repeat==="Yearly"?months/12:months)===d;
}
export function eligibleSettlement(e:Entry,c:Commitment){
 if(isCreditMethod(e.method))return 0;
 if(c.kind==="Salary")return e.kind==="Income"&&e.incomeCategory==="Salary"?e.paise:0;
 if(c.kind==="Other income")return e.kind==="Income"?e.paise:0;
 if(c.kind==="Investment contribution")return e.kind==="Investment"?e.paise:0;
 if(c.kind==="Loan payment")return e.kind==="Debt payment"?e.paise:0;
 const category:Category|null=({Rent:"Home",Utilities:"Utilities",Subscription:"Subscriptions",Insurance:"Insurance","Other bill":null} as const)[c.kind];
 return e.kind==="Expense"?Math.max(0,expenseAmount(e,category??undefined)):0;
}
export function readSettlements(raw:unknown,commitments:Commitment[]):Settlement[]{
 if(!Array.isArray(raw)||raw.length>5000)throw Error("Settlement limit");
 const byId=new Map(commitments.map(c=>[c.id,c])),ids=new Set<string>(),entries=new Set<string>(),totals=new Map<string,number>();
 return raw.map(v=>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="commitmentId,dueOn,entryId,id,paise")throw Error("Invalid settlement fields");
 const r=v as Record<string,unknown>;
 if(!uuid(r.id)||ids.has(r.id)||!uuid(r.commitmentId)||!uuid(r.entryId)||entries.has(r.entryId)||!date(r.dueOn)||typeof r.paise!=="number"||!Number.isSafeInteger(r.paise)||r.paise<=0)throw Error("Invalid settlement");
 const c=byId.get(r.commitmentId),key=r.commitmentId+"/"+r.dueOn,total=(totals.get(key)??0)+r.paise;
 if(!c||!isOccurrence(c,r.dueOn)||total>c.paise)throw Error("Settlement exceeds expected amount or schedule");
 ids.add(r.id);entries.add(r.entryId);totals.set(key,total);
 return {id:r.id,commitmentId:r.commitmentId,dueOn:r.dueOn,entryId:r.entryId,paise:r.paise};
 });
}
export function validateSettlementLinks(l:Ledger){
 const entries=new Map(activeEntries(l).map(e=>[e.id,e])),commitments=new Map(l.operations.commitments.map(c=>[c.id,c]));
 for(const r of l.operations.settlements??[]){
 const e=entries.get(r.entryId),c=commitments.get(r.commitmentId);
 if(!e||!c||eligibleSettlement(e,c)<r.paise||Math.abs(Date.parse(e.date)-Date.parse(r.dueOn))>31*86400000)throw Error("Undo settlement before changing linked money activity");
 }
}
export function settleCommitment(l:Ledger,commitmentId:string,dueOn:string,entryId:string,paise:number):Ledger{
 return validate({...l,operations:{...l.operations,settlements:[...(l.operations.settlements??[]),{id:crypto.randomUUID(),commitmentId,dueOn,entryId,paise}]}});
}
export function commitmentProgress(l:Ledger,asOf=day()){
 const entries=new Map(activeEntries(l).map(e=>[e.id,e])),totals=new Map<string,number>();
 for(const r of l.operations.settlements??[]){if((entries.get(r.entryId)?.date??"9999")>asOf)continue;const key=r.commitmentId+"/"+r.dueOn;totals.set(key,(totals.get(key)??0)+r.paise);}
 return l.operations.commitments.flatMap(c=>{
 for(let i=0;i<1200;i++){
 if(i>0&&c.repeat==="Once")return [];
 const dueOn=commitmentDate(c,i),paid=totals.get(c.id+"/"+dueOn)??0;
 if(paid<c.paise)return [{commitment:c,index:i,dueOn,paid,remaining:c.paise-paid}];
 }
 return [];
 });
}
export function settledAmount(l:Ledger,id:string,date:string,asOf:string){
 const entries=new Map(activeEntries(l).map(e=>[e.id,e]));
 return (l.operations.settlements??[]).filter(r=>r.commitmentId===id&&r.dueOn===date&&(entries.get(r.entryId)?.date??"9999")<=asOf).reduce((n,r)=>n+r.paise,0);
}
