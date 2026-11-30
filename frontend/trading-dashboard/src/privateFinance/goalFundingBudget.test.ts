import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate} from "./ledger";
import {goalFundingBudgets} from "./goalEarmarks";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("uses the actual allocation date and preserves undated legacy earmarks",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-02",kind:"Income",method:"Bank",paise:10000,category:"Review"}]);
 l=validate({...l,goals:[{id:id(2),kind:"Car",targetPaise:50000,savedPaise:6000,targetOn:"2027-01-01",fundingBudget:{monthlyPaise:5000,startsOn:"2025-02-01"}}],operations:{...l.operations,goalContributions:[{id:id(3),goalId:id(2),entryId:id(1),paise:4000,allocatedOn:"2025-02-05"},{id:id(4),goalId:id(2),entryId:id(1),paise:2000}]}});
 expect(goalFundingBudgets(l,"2025-02-20")[0]).toMatchObject({funded:4000,remaining:1000,undated:2000});
 expect(goalFundingBudgets(l,"2025-01-20")).toEqual([]);
 expect(goalFundingBudgets(l,"2025-03-20")[0].funded).toBe(0);
 expect(validate(l)).toEqual(l);
});