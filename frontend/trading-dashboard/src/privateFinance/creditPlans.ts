// Actual posted card payments and charges are the only settlement evidence.
import {activeEntries,day,isCreditMethod,validate,type Ledger} from "./ledger";
import {walletLegs} from "./wallets";
import {loanScenario} from "./calculators";
export type CreditPlan={id:string;walletId:string;purchaseId:string;principal:number;annualBps:number;months:number;firstDue:string};
export type CreditAllocation={id:string;planId:string;paymentId:string;principal:number;charges:number;chargeId:string|null};
export type CreditBook={plans:CreditPlan[];allocations:CreditAllocation[]};
const uid=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[0-9a-f]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(v);
const num=(v:unknown,min:number,max=100000000000):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=min&&v<=max;
const date=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
function exact(v:unknown,keys:string):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==keys)throw Error("Invalid credit record");return v as Record<string,unknown>;}
export function readCreditBook(raw:unknown):CreditBook{
 const b=exact(raw,"allocations,plans");if(!Array.isArray(b.plans)||b.plans.length>500||!Array.isArray(b.allocations)||b.allocations.length>5000)throw Error("Credit records exceed limit");
 const ids=new Set<string>(),purchases=new Set<string>();
 const plans=b.plans.map(v=>{const x=exact(v,"annualBps,firstDue,id,months,principal,purchaseId,walletId");
 if(!uid(x.id)||ids.has(x.id)||!uid(x.walletId)||!uid(x.purchaseId)||purchases.has(x.purchaseId)||!num(x.principal,1)||!num(x.annualBps,0,4000)||!num(x.months,1,480)||!date(x.firstDue))throw Error("Invalid installment terms");
 loanScenario(x.principal,x.annualBps,x.months);ids.add(x.id);purchases.add(x.purchaseId);return {id:x.id,walletId:x.walletId,purchaseId:x.purchaseId,principal:x.principal,annualBps:x.annualBps,months:x.months,firstDue:x.firstDue};});
 const allocations=b.allocations.map(v=>{const x=exact(v,"chargeId,charges,id,paymentId,planId,principal");
 if(!uid(x.id)||ids.has(x.id)||!uid(x.planId)||!uid(x.paymentId)||!num(x.principal,0)||!num(x.charges,0)||x.principal+x.charges<=0||(x.charges>0?!uid(x.chargeId):x.chargeId!==null))throw Error("Invalid credit settlement");
 ids.add(x.id);return {id:x.id,planId:x.planId,paymentId:x.paymentId,principal:x.principal,charges:x.charges,chargeId:x.chargeId as string|null};});
 return {plans,allocations};
}
export function creditPlanOverview(l:Ledger){
 const book=l.operations.creditBook??{plans:[],allocations:[]},entries=new Map(activeEntries(l).map(e=>[e.id,e])),assign=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs])),wallets=new Map(l.walletState.wallets.map(w=>[w.id,w]));
 const plans=new Map(book.plans.map(p=>[p.id,p])),paid=new Map<string,number>(),charges=new Map<string,number>(),principalPaid=new Map<string,number>(),feesPaid=new Map<string,number>();
 const walletFor=(id:string)=>{const e=entries.get(id);if(!e)return null;const i=walletLegs(e).findIndex(([a])=>a==="card");return i<0?null:assign.get(id)?.[i]??null;};
 const refunds=new Map<string,number>(),raw=new Map(l.entries.map(e=>[e.id,e]));
 for(const m of l.operations.matches.filter(m=>m.kind==="Refund"||m.kind==="Reimbursement"))refunds.set(m.leftId,(refunds.get(m.leftId)??0)+(raw.get(m.rightId)?.paise??0));
 for(const p of book.plans){
 const e=entries.get(p.purchaseId),wallet=wallets.get(p.walletId);
 if(!wallet||wallet.account!=="card"||!e||e.kind!=="Expense"||!isCreditMethod(e.method)||walletFor(e.id)!==p.walletId||p.principal>e.paise-(refunds.get(e.id)??0)||p.firstDue<e.date)throw Error("Installment plan must link a recorded unreversed credit purchase");
 }
 for(const a of book.allocations){
 const p=plans.get(a.planId),payment=entries.get(a.paymentId),purchase=p?entries.get(p.purchaseId):null;
 if(!p||!payment||!purchase||!(payment.kind==="Credit card payment"||payment.kind==="Transfer in"&&payment.cardSettlement)||walletFor(payment.id)!==p.walletId||payment.date<purchase.date)throw Error("Installment allocation requires posted credit repayment");
 const pTotal=(principalPaid.get(p.id)??0)+a.principal,paymentTotal=(paid.get(payment.id)??0)+a.principal+a.charges;
 if(pTotal>p.principal||paymentTotal>payment.paise)throw Error("Allocation exceeds recorded principal or payment");
 principalPaid.set(p.id,pTotal);paid.set(payment.id,paymentTotal);feesPaid.set(p.id,(feesPaid.get(p.id)??0)+a.charges);
 if(a.chargeId){const c=entries.get(a.chargeId),total=(charges.get(a.chargeId)??0)+a.charges;
 if(!c||c.kind!=="Expense"||c.category!=="Financial fees"||c.expenseSplit||!isCreditMethod(c.method)||walletFor(c.id)!==p.walletId||c.date<purchase.date||c.date>payment.date||total>c.paise-(refunds.get(c.id)??0)||book.plans.some(plan=>plan.purchaseId===c.id))throw Error("Interest/fees require actual separate recorded charge");
 charges.set(c.id,total);}
 }
 return book.plans.map(p=>{const modeled=loanScenario(p.principal,p.annualBps,p.months),settled=principalPaid.get(p.id)??0;return {...p,settled,remaining:p.principal-settled,chargesPaid:feesPaid.get(p.id)??0,modeled};});
}
export function addCreditPlan(l:Ledger,input:Omit<CreditPlan,"id">){
 const b=l.operations.creditBook??{plans:[],allocations:[]};
 return validate({...l,operations:{...l.operations,creditBook:{...b,plans:[...b.plans,{id:crypto.randomUUID(),...input}]}}});
}
export function allocateCreditPayment(l:Ledger,input:Omit<CreditAllocation,"id">){
 const b=l.operations.creditBook;if(!b)throw Error("Create a plan first");
 return validate({...l,operations:{...l.operations,creditBook:{...b,allocations:[...b.allocations,{id:crypto.randomUUID(),...input}]}}});
}
export function undoCreditRecord(l:Ledger,id:string){
 const b=l.operations.creditBook;if(!b)throw Error("No plans");
 return validate({...l,operations:{...l.operations,creditBook:{plans:b.plans.filter(x=>x.id!==id),allocations:b.allocations.filter(x=>x.id!==id)}}});
}
export function creditPlanDueDate(first:string,index:number){
 const y=Number(first.slice(0,4)),m=Number(first.slice(5,7))-1+index,d=Number(first.slice(8));
 return new Date(Date.UTC(y,m,Math.min(d,new Date(Date.UTC(y,m+1,0)).getUTCDate()))).toISOString().slice(0,10);
}
export function creditPlanReview(l:Ledger,now=day()){
 return creditPlanOverview(l).map(p=>{let total=0,due:string|null=null,expected=0;
 for(const row of p.modeled.rows){total+=row.principal;if(total>p.settled&&due===null)due=creditPlanDueDate(p.firstDue,row.month-1);if(creditPlanDueDate(p.firstDue,row.month-1)<=now)expected+=row.principal;}
 return {...p,due,modeledPrincipalBehind:Math.max(0,expected-p.settled)};});
}
