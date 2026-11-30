import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate,summarize} from "./ledger";
import {addCreditPlan,allocateCreditPayment,creditPlanOverview,undoCreditRecord} from "./creditPlans";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("reconciles actual installment principal and posted charges without adding new debt or spending",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-01",kind:"Expense",method:"Credit card",paise:10000,category:"Shopping"},{id:id(2),date:"2025-02-01",kind:"Expense",method:"Credit card",paise:500,category:"Financial fees"},{id:id(3),date:"2025-02-02",kind:"Credit card payment",method:"Bank",paise:3500,category:"Review"}]);
 l=validate({...l,walletState:{...l.walletState,wallets:[{id:id(10),account:"card"},{id:id(11),account:"online"}],assignments:[{entryId:id(1),legs:[id(10)]},{entryId:id(2),legs:[id(10)]},{entryId:id(3),legs:[id(11),id(10)]}]}});
 const p=addCreditPlan(l,{walletId:id(10),purchaseId:id(1),principal:10000,annualBps:1200,months:4,firstDue:"2025-02-01"}),planId=p.operations.creditBook!.plans[0].id;
 const q=allocateCreditPayment(p,{planId,paymentId:id(3),principal:3000,charges:500,chargeId:id(2)});
 expect(creditPlanOverview(q)[0]).toMatchObject({remaining:7000,settled:3000,chargesPaid:500});
 expect(summarize(q,"2025-02")).toEqual(summarize(l,"2025-02"));
 expect(()=>allocateCreditPayment(q,{planId,paymentId:id(3),principal:100,charges:0,chargeId:null})).toThrow();
 expect(()=>undoCreditRecord(q,planId)).toThrow();
 expect(creditPlanOverview(undoCreditRecord(q,q.operations.creditBook!.allocations[0].id))[0].remaining).toBe(10000);
 expect(validate(q)).toEqual(q);
});