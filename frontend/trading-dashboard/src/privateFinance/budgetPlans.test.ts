import {expect,it} from "vitest";
import {addEntries,emptyLedger,validate} from "./ledger";
import {budgetStatus,periodFor,type BudgetPlan} from "./budgetPlans";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const plan:BudgetPlan={id:id(1),scope:"All spending",cadence:"Salary cycle",startsOn:"2025-01-31",paise:10000,nearBps:8000,carryUnused:true};
it("clamps salary days without drifting, includes review and refunds, caps single-period carry",()=>{
 expect(periodFor(plan,"2025-02-28")).toEqual({start:"2025-02-28",end:"2025-03-31"});
 expect(periodFor(plan,"2025-03-31")).toEqual({start:"2025-03-31",end:"2025-04-30"});
 let l=addEntries(emptyLedger(),[{id:id(2),date:"2025-02-01",paise:3000,kind:"Expense",method:"Cash",category:"Review"},{id:id(3),date:"2025-03-01",paise:15000,kind:"Expense",method:"Cash",category:"Food"},{id:id(4),date:"2025-03-02",paise:2000,kind:"Refund",method:"Cash",category:"Food"}]);
 l=validate({...l,budgetPlans:[plan]});
 const b=budgetStatus(l,"2025-03-10")[0];expect(b).toMatchObject({rollover:7000,limit:17000,spent:13000,remaining:4000,status:"On track"});
 expect(budgetStatus(l,"2025-01-01")).toEqual([]);
 expect(()=>validate({...l,budgetPlans:[{...plan,account:"private"}]})).toThrow();
});
it("weekly, annual and calendar month periods remain deterministic",()=>{
 expect(periodFor({...plan,cadence:"Weekly",startsOn:"2025-01-01"},"2025-01-08")).toEqual({start:"2025-01-08",end:"2025-01-15"});
 expect(periodFor({...plan,cadence:"Annual",startsOn:"2025-01-01"},"2025-11-08")).toEqual({start:"2025-01-01",end:"2026-01-01"});
 expect(periodFor({...plan,cadence:"Monthly",startsOn:"2025-01-01"},"2025-02-08")).toEqual({start:"2025-02-01",end:"2025-03-01"});
});
