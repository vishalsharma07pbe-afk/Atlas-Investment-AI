// Dated fixed-rate baseline using the existing exact paise amortization engine.
// Actuals come only from canonical capital-activity links, never from calendar passage.
import {day,type Ledger} from "./ledger";
import type {Asset} from "./planning";
import {loanScenario} from "./calculators";
import {creditPlanDueDate} from "./creditPlans";

export function loanSchedule(l:Ledger,a:Asset,now=day()){
 const terms=a.loanTerms,contract=terms?.schedule;
 if(!terms||!contract)return null;
 const model=loanScenario(contract.principalPaise,terms.annualBps,terms.months);
 const payments=(l.operations.capitalActivities??[]).filter(r=>r.assetId===a.id&&r.reversedOn===null&&r.kind==="Loan repayment"&&r.afterOn>=contract.startedOn&&r.afterOn<=now).sort((x,y)=>x.afterOn.localeCompare(y.afterOn));
 const moreBorrowing=(l.operations.capitalActivities??[]).some(r=>r.assetId===a.id&&r.reversedOn===null&&r.kind==="Loan disbursement"&&r.afterOn>contract.startedOn&&r.afterOn<=now);
 const principalPaid=payments.reduce((n,r)=>n+(r.principalPaise??0),0),interestPaid=payments.reduce((n,r)=>n+r.interestPaise,0),feesPaid=payments.reduce((n,r)=>n+r.feePaise,0);
 // A manual balance edit or new disbursement cannot silently mark installments paid.
 const reconciled=!moreBorrowing&&a.valuedOn>=contract.startedOn&&a.valuedOn<=now&&a.valuePaise===contract.principalPaise-principalPaid&&principalPaid<=contract.principalPaise;
 let principal=principalPaid,interest=interestPaid;
 const rows=model.rows.map(r=>{
  const date=creditPlanDueDate(contract.firstDue,r.month-1);
  const principalCovered=Math.min(principal,r.principal),interestCovered=Math.min(interest,r.interest);
  principal-=principalCovered;interest-=interestCovered;
  const remaining=r.payment-principalCovered-interestCovered;
  const status=!reconciled?"Needs reconciliation":remaining===0?"Covered by linked payments":principalCovered+interestCovered>0?(date<now?"Partial · overdue":"Partial"):date<now?"Overdue":date===now?"Due today":"Expected";
  return {...r,date,principalCovered,interestCovered,unpaidPaise:reconciled?remaining:null,status};
 });
 // Prepayment may reduce actual interest, not automatically settle a modeled interest amount.
 const closed=reconciled&&a.valuePaise===0;
 return {model,rows,payments,principalPaid,interestPaid,feesPaid,reconciled,closed,next:closed||!reconciled?null:rows.find(r=>(r.unpaidPaise??0)>0)??null,unallocatedInterest:interest};
}
