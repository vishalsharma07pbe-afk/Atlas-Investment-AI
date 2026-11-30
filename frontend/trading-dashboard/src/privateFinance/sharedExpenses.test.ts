import {it,expect} from "vitest";
import {addEntries,emptyLedger,resolveMatch,summarize,validate} from "./ledger";
import {recordSharedExpense,sharedExpenseOverview,closeSharedExpense,removeSharedExpense} from "./sharedExpenses";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("tracks anonymous expected shares without adding income or assets",()=>{
 const l=addEntries(emptyLedger(),[{id:id(1),kind:"Expense",date:"2025-01-01",paise:10000,method:"Bank",category:"Food"},{id:id(2),kind:"Income",date:"2025-01-02",paise:3000,method:"Bank",category:"Review"}]);
 let next=recordSharedExpense(l,id(1),6000,"2025-01-03");
 expect(summarize(next,"2025-01")).toEqual(summarize(l,"2025-01"));
 expect(sharedExpenseOverview(next,"2025-01-04")[0]).toMatchObject({remaining:6000,overdue:true});
 next=resolveMatch(next,{id:id(3),leftId:id(1),rightId:id(2),kind:"Reimbursement"});
 expect(sharedExpenseOverview(next,"2025-01-04")[0]).toMatchObject({received:3000,remaining:3000});
 expect(summarize(next,"2025-01")).toMatchObject({income:0,expenses:7000});
 const closed=closeSharedExpense(next,next.operations.sharedExpenses![0].id,true);
 expect(sharedExpenseOverview(closed)[0].closed).toBe(true);
 expect(summarize(closed,"2025-01")).toEqual(summarize(next,"2025-01"));
 expect(()=>recordSharedExpense(l,id(1),11000,null)).toThrow();
 expect(removeSharedExpense(closed,closed.operations.sharedExpenses![0].id).operations.matches).toEqual(next.operations.matches);
 expect(validate(closed)).toEqual(closed);
});