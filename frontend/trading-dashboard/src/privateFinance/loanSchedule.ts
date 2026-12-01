// One canonical loan balance and actual repayment links. Contract allocation
// is explicit; the legacy amortization path remains a labeled scenario.
import {day,validate,type Ledger} from "./ledger";
import type {Asset} from "./planning";
import type {CapitalActivity} from "./capitalActivities";
import type {LoanTerms} from "./protection";
import type {DatedLoanTerms,InstallmentAllocation,ContractRow} from "./loanContract";
import {loanScenario} from "./calculators";
import {creditPlanDueDate} from "./creditPlans";
type Payment=CapitalActivity&{paymentOn:string};
function actualPayments(l:Ledger,id:string){
 const dates=new Map(l.entries.map(e=>[e.id,e.date]));
 return (l.operations.capitalActivities??[]).filter(r=>r.assetId===id&&r.reversedOn===null&&r.kind==="Loan repayment").map(r=>({...r,paymentOn:dates.get(r.entryId)!})).sort((a,b)=>a.paymentOn.localeCompare(b.paymentOn));
}
function datedModel(c:DatedLoanTerms,annualBps:number,months:number){
 if(!c.contractRows){const m=loanScenario(c.principalPaise,annualBps,months);return {...m,rows:m.rows.map(r=>({...r,date:creditPlanDueDate(c.firstDue,r.month-1)}))};}
 let remaining=c.principalPaise;
 const rows=c.contractRows.map((r,i)=>{remaining-=r.principalPaise;return {month:i+1,date:r.dueOn,payment:r.principalPaise+r.interestPaise,principal:r.principalPaise,interest:r.interestPaise,remaining};});
 return {emi:rows[0].payment,total:rows.reduce((n,r)=>n+r.payment,0),interest:rows.reduce((n,r)=>n+r.interest,0),months:rows.length,rows};
}
function allocate(c:DatedLoanTerms,model:ReturnType<typeof datedModel>,payments:Payment[]){
 const perDue=new Map<string,{p:number;i:number}>(),perPayment=new Map<string,{p:number;i:number}>();
 const available=new Map(payments.map(r=>[r.id,r])),dues=new Map(model.rows.map(r=>[r.date,r]));
 for(const a of c.allocations??[]){
  const payment=available.get(a.activityId),due=dues.get(a.dueOn);if(!payment||!due)throw Error("Installment link requires a recorded repayment in this schedule");
  const p=perPayment.get(a.activityId)??{p:0,i:0},d=perDue.get(a.dueOn)??{p:0,i:0};
  p.p+=a.principalPaise;p.i+=a.interestPaise;d.p+=a.principalPaise;d.i+=a.interestPaise;
  if(p.p>(payment.principalPaise??0)||p.i>payment.interestPaise||d.p>due.principal||d.i>due.interest)throw Error("Installment allocation exceeds actual payment or due");
  perPayment.set(a.activityId,p);perDue.set(a.dueOn,d);
 }
 return perDue;
}
export function loanSchedule(l:Ledger,a:Asset,now=day()){
 const terms=a.loanTerms,contract=terms?.schedule;if(!terms||!contract)return null;
 const model=datedModel(contract,terms.annualBps,terms.months),historical=new Set((terms.history??[]).flatMap(h=>h.paymentIds));
 const all=actualPayments(l,a.id);
 const payments=all.filter(r=>!historical.has(r.id)&&r.paymentOn>=contract.startedOn&&r.paymentOn<=now);
 const dates=new Map(l.entries.map(e=>[e.id,e.date]));
 const moreBorrowing=(l.operations.capitalActivities??[]).some(r=>r.assetId===a.id&&!r.reversedOn&&r.kind==="Loan disbursement"&&(dates.get(r.entryId)??"")>contract.startedOn&&(dates.get(r.entryId)??"")<=now);
 const principalPaid=payments.reduce((n,r)=>n+(r.principalPaise??0),0),interestPaid=payments.reduce((n,r)=>n+r.interestPaise,0),feesPaid=payments.reduce((n,r)=>n+r.feePaise,0);
 const reconciled=!moreBorrowing&&a.valuedOn>=contract.startedOn&&a.valuedOn<=now&&a.valuePaise===contract.principalPaise-principalPaid&&principalPaid<=contract.principalPaise;
 const explicit=contract.allocations!==undefined;
 // Validate every link, including payments later than a historical query date.
 if(explicit)allocate(contract,model,all.filter(r=>!historical.has(r.id)&&r.paymentOn>=contract.startedOn));
 const eligible=new Set(payments.map(r=>r.id)),allocated=explicit?allocate({...contract,allocations:contract.allocations!.filter(r=>eligible.has(r.activityId))},model,payments):null;
 let principal=principalPaid,interest=interestPaid;
 const rows=model.rows.map(r=>{
  const principalCovered=explicit?allocated?.get(r.date)?.p??0:Math.min(principal,r.principal),interestCovered=explicit?allocated?.get(r.date)?.i??0:Math.min(interest,r.interest);
  principal-=principalCovered;interest-=interestCovered;
  const remaining=r.payment-principalCovered-interestCovered;
  const status=!reconciled?"Needs reconciliation":remaining===0?"Covered by linked payments":principalCovered+interestCovered>0?(r.date<now?"Partial · overdue":"Partial"):r.date<now?"Overdue":r.date===now?"Due today":"Expected";
  return {...r,principalCovered,interestCovered,unpaidPaise:reconciled?remaining:null,status};
 });
 const closed=reconciled&&a.valuePaise===0;
 return {model,rows,payments,principalPaid,interestPaid,feesPaid,reconciled,closed,explicit,next:closed||!reconciled?null:rows.find(r=>(r.unpaidPaise??0)>0)??null,unallocatedInterest:interest,unallocatedPrincipal:principal};
}
export function validateLoanSchedules(l:Ledger){
 for(const a of l.assets.filter(a=>a.loanTerms?.schedule)){
  const t=a.loanTerms!,current=t.schedule!,payments=actualPayments(l,a.id),byId=new Map(payments.map(r=>[r.id,r])),used=new Set<string>();
  for(const h of t.history??[]){
   const selected=h.paymentIds.map(id=>{const p=byId.get(id);if(!p||p.paymentOn<h.schedule.startedOn||p.paymentOn>h.closedOn||used.has(id))throw Error("Historical loan repayment changed");used.add(id);return p;});
   if(h.schedule.principalPaise-selected.reduce((n,r)=>n+(r.principalPaise??0),0)!==h.closingPaise)throw Error("Historical closing principal changed");
   allocate(h.schedule,datedModel(h.schedule,h.annualBps,h.months),selected);
  }
  if(t.history?.length&&payments.some(r=>!used.has(r.id)&&r.paymentOn>=t.history![0].schedule.startedOn&&r.paymentOn<current.startedOn))throw Error("Reconcile the earlier loan revision before backdating a repayment");
  loanSchedule(l,a);
 }
}
function updateTerms(l:Ledger,id:string,terms:LoanTerms){return validate({...l,assets:l.assets.map(a=>a.id===id?{...a,loanTerms:terms}:a)});}
export function setContractRows(l:Ledger,id:string,rows:ContractRow[]){
 const a=l.assets.find(x=>x.id===id),t=a?.loanTerms;if(!a||!t?.schedule||t.schedule.allocations?.length)throw Error("Remove current allocation links first");
 if(!rows.length)throw Error("Enter contract installments");
 return updateTerms(l,id,{...t,months:rows.length,nextDue:rows[0].dueOn,schedule:{...t.schedule,firstDue:rows[0].dueOn,contractRows:rows,allocations:[]}});
}
export function allocateLoanInstallment(l:Ledger,id:string,input:InstallmentAllocation){
 const a=l.assets.find(x=>x.id===id),t=a?.loanTerms;if(!a||!t?.schedule)throw Error("Record a dated loan first");
 return updateTerms(l,id,{...t,schedule:{...t.schedule,allocations:[...(t.schedule.allocations??[]),input]}});
}
export function undoLoanAllocation(l:Ledger,id:string,activityId:string,dueOn:string){
 const a=l.assets.find(x=>x.id===id),t=a?.loanTerms;if(!a||!t?.schedule?.allocations?.some(x=>x.activityId===activityId&&x.dueOn===dueOn))throw Error("Unknown allocation");
 return updateTerms(l,id,{...t,schedule:{...t.schedule,allocations:t.schedule.allocations.filter(x=>x.activityId!==activityId||x.dueOn!==dueOn)}});
}
export function reviseLoanTerms(l:Ledger,id:string,input:{annualBps:number;months:number;firstDue:string}){
 const a=l.assets.find(x=>x.id===id),t=a?.loanTerms,s=a&&loanSchedule(l,a);
 if(!a||!t?.schedule||!s?.reconciled||!a.valuePaise||a.valuedOn<=t.schedule.startedOn||input.firstDue<=a.valuedOn||s.payments.some(r=>r.paymentOn>a.valuedOn))throw Error("Reconcile closing balance and dates first");
 const history=[...(t.history??[]),{annualBps:t.annualBps,months:t.months,schedule:t.schedule,closedOn:a.valuedOn,closingPaise:a.valuePaise,paymentIds:s.payments.map(r=>r.id)}];
 return updateTerms(l,id,{kind:t.kind,annualBps:input.annualBps,months:input.months,nextDue:input.firstDue,history,schedule:{principalPaise:a.valuePaise,startedOn:a.valuedOn,firstDue:input.firstDue}});
}
