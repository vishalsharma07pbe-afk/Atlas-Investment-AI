// Anonymous, owner-confirmed expected shares. No participant identifiers,
// contacts, invitations, collection actions or additional balance postings.
import {activeEntries,day,validate,type Ledger} from "./ledger";
export type SharedExpense={id:string;entryId:string;expectedPaise:number;dueOn:string|null;closedOn:string|null};
const id=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[a-f0-9]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[a-f0-9]{12}$/.test(v);
const date=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
export function readSharedExpenses(raw:unknown):SharedExpense[]{
 if(!Array.isArray(raw)||raw.length>5000)throw Error("Shared expense limit");
 const ids=new Set<string>(),entries=new Set<string>();
 return raw.map(v=>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="closedOn,dueOn,entryId,expectedPaise,id")throw Error("Unexpected shared expense fields");
 const p=v as Record<string,unknown>;
 if(!id(p.id)||ids.has(p.id)||!id(p.entryId)||entries.has(p.entryId)||typeof p.expectedPaise!=="number"||!Number.isSafeInteger(p.expectedPaise)||p.expectedPaise<1||p.expectedPaise>100000000000||p.dueOn!==null&&!date(p.dueOn)||p.closedOn!==null&&(!date(p.closedOn)||p.closedOn>day()))throw Error("Invalid shared expense");
 ids.add(p.id);entries.add(p.entryId);
 return {id:p.id,entryId:p.entryId,expectedPaise:p.expectedPaise,dueOn:p.dueOn as string|null,closedOn:p.closedOn as string|null};
 });
}
export function sharedExpenseOverview(l:Ledger,now=day()){
 const active=new Map(activeEntries(l).map(e=>[e.id,e])),originals=new Map(l.entries.map(e=>[e.id,e])),totals=new Map<string,{refund:number;reimbursement:number}>();
 for(const m of l.operations.matches){if(m.kind!=="Refund"&&m.kind!=="Reimbursement")continue;const e=active.get(m.rightId);if(!e||e.date>now)continue;const t=totals.get(m.leftId)??{refund:0,reimbursement:0};if(m.kind==="Refund")t.refund+=e.paise;else t.reimbursement+=e.paise;totals.set(m.leftId,t);}
 return (l.operations.sharedExpenses??[]).flatMap(r=>{
 const e=active.get(r.entryId),raw=originals.get(r.entryId);
 if(!raw||!e||e.kind!=="Expense"||raw.kind!=="Expense"||r.expectedPaise>e.paise||r.dueOn!==null&&r.dueOn<e.date||r.closedOn!==null&&r.closedOn<e.date)throw Error("Resolve shared expense before changing original activity");
 if(e.date>now)return [];
 const t=totals.get(e.id)??{refund:0,reimbursement:0};
 // A refund reduces the amount actually paid; a share cannot exceed that net
 // expense. Never invent a repayment or apportion a merchant refund by guess.
 const maximum=Math.max(0,e.paise-t.refund),remaining=Math.max(0,Math.min(r.expectedPaise,maximum)-t.reimbursement);
 return [{...r,date:e.date,category:e.category,paid:e.paise,received:t.reimbursement,refund:t.refund,remaining,closed:r.closedOn!==null&&r.closedOn<=now,overdue:r.dueOn!==null&&r.dueOn<now&&remaining>0&&!(r.closedOn!==null&&r.closedOn<=now),needsReview:r.expectedPaise>maximum||t.reimbursement>r.expectedPaise}];
 });
}
export function recordSharedExpense(l:Ledger,entryId:string,expectedPaise:number,dueOn:string|null){
 if(l.operations.sharedExpenses?.some(r=>r.entryId===entryId))throw Error("Expense already tracked");
 return validate({...l,operations:{...l.operations,sharedExpenses:[...(l.operations.sharedExpenses??[]),{id:crypto.randomUUID(),entryId,expectedPaise,dueOn,closedOn:null}]}});
}
export function closeSharedExpense(l:Ledger,id:string,closed:boolean){
 if(!l.operations.sharedExpenses?.some(r=>r.id===id))throw Error("Unknown share");
 return validate({...l,operations:{...l.operations,sharedExpenses:l.operations.sharedExpenses.map(r=>r.id===id?{...r,closedOn:closed?day():null}:r)}});
}
export function removeSharedExpense(l:Ledger,id:string){
 if(!l.operations.sharedExpenses?.some(r=>r.id===id))throw Error("Unknown share");
 return validate({...l,operations:{...l.operations,sharedExpenses:l.operations.sharedExpenses.filter(r=>r.id!==id)}});
}
