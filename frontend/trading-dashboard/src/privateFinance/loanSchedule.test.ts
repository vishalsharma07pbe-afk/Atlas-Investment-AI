import {expect,it} from "vitest";
import {addEntries,emptyLedger,validate,summarize,type Ledger} from "./ledger";
import {loanSchedule,setContractRows,allocateLoanInstallment,undoLoanAllocation,reviseLoanTerms} from "./loanSchedule";
import {linkCapitalActivity,undoCapitalActivity} from "./capitalActivities";
import {financialCalendar} from "./financialInsights";
const asset="00000000-0000-4000-8000-000000000001",payment="00000000-0000-4000-8000-000000000002";
function base():Ledger{return validate({...emptyLedger(),assets:[{id:asset,kind:"Other debt",valuePaise:1000000,valuedOn:"2026-09-30",maturityOn:null,loanTerms:{kind:"Personal",annualBps:0,months:2,nextDue:"2026-10-31",schedule:{principalPaise:1000000,startedOn:"2026-09-30",firstDue:"2026-10-31"}}}]});}
it("dates end-of-month schedule and reduces only from linked actual payment",()=>{
 let l=base(),s=loanSchedule(l,l.assets[0],"2026-11-10")!;
 expect(s.rows.map(r=>[r.date,r.unpaidPaise])).toEqual([["2026-10-31",500000],["2026-11-30",500000]]);
 expect(s.rows[0].status).toBe("Overdue");
 l=addEntries(l,[{id:payment,date:"2026-10-31",paise:300000,kind:"Unclassified debit",method:"Bank",category:"Review"}]);
 l=linkCapitalActivity(l,{entryId:payment,assetId:asset,kind:"Loan repayment",principalPaise:300000,interestPaise:0,feePaise:0,observedValue:700000});
 s=loanSchedule(l,l.assets[0],"2026-11-10")!;
 expect(s.rows[0]).toMatchObject({unpaidPaise:200000,status:"Partial · overdue"});
 expect(summarize(l,"2026-10")).toMatchObject({debt:300000,expenses:0,cashFlow:-300000});
 expect(financialCalendar(l,"2026-11-10").filter(x=>x.type==="Loan").map(x=>x.amount)).toEqual([200000,500000]);
 l=undoCapitalActivity(l,l.operations.capitalActivities![0].id);
 expect(loanSchedule(l,l.assets[0],"2026-11-10")!.rows[0].unpaidPaise).toBe(500000);
});
it("withholds settlement when manual balance is inconsistent",()=>{
 const l=base(),a={...l.assets[0],valuePaise:800000};
 expect(loanSchedule(l,a,"2026-11-10")).toMatchObject({reconciled:false,next:null});
});

it("matches explicit installments, preserves revised baseline and protects historical repayment links",()=>{
 let l=base();l=setContractRows(l,asset,[{dueOn:"2026-10-31",principalPaise:500000,interestPaise:10000},{dueOn:"2026-11-30",principalPaise:500000,interestPaise:5000}]);
 l=addEntries(l,[{id:payment,date:"2026-10-31",paise:510000,kind:"Unclassified debit",method:"Bank",category:"Review"}]);
 l=linkCapitalActivity(l,{entryId:payment,assetId:asset,kind:"Loan repayment",principalPaise:500000,interestPaise:10000,feePaise:0,observedValue:500000});const activityId=l.operations.capitalActivities![0].id;
 expect(loanSchedule(l,l.assets[0],"2026-11-10")!.rows[0].unpaidPaise).toBe(510000);
 l=allocateLoanInstallment(l,asset,{activityId,dueOn:"2026-10-31",principalPaise:500000,interestPaise:10000});expect(loanSchedule(l,l.assets[0],"2026-11-10")!.rows[0].unpaidPaise).toBe(0);
 expect(()=>allocateLoanInstallment(l,asset,{activityId,dueOn:"2026-11-30",principalPaise:1,interestPaise:0})).toThrow();
 expect(()=>undoCapitalActivity(l,activityId)).toThrow();
 const undone=undoLoanAllocation(l,asset,activityId,"2026-10-31");expect(loanSchedule(undone,undone.assets[0],"2026-11-10")!.rows[0].unpaidPaise).toBe(510000);
 l=reviseLoanTerms(l,asset,{annualBps:1000,months:2,firstDue:"2026-11-30"});
 expect(l.assets[0].loanTerms!.history![0].paymentIds).toEqual([activityId]);expect(loanSchedule(l,l.assets[0],"2026-11-10")).toMatchObject({reconciled:true,principalPaid:0});expect(()=>undoCapitalActivity(l,activityId)).toThrow();
});
