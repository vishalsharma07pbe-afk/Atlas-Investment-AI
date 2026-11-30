import {describe,it,expect} from "vitest";
import {addEntries,emptyLedger,activeEntries,type Entry} from "./ledger";
import {categorize,recurringCandidates} from "./automation";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const e=(n:number,date:string,category:Entry["category"]="Food"):Entry=>({id:id(n),date,paise:15000,kind:"Expense",method:"UPI",category});
describe("automation without identity data",()=>{
 it("learns a rule only on explicit consent and reuses it for new payments",()=>{
  let l=addEntries(emptyLedger(),[e(1,"2025-01-01","Review")]);
  l=categorize(l,l.entries[0],"Food",true);
  expect(l.operations.rules).toHaveLength(1);
  l=addEntries(l,[e(2,"2025-02-01","Review")]);
  expect(activeEntries(l)[1].category).toBe("Food");
  expect(l.entries[1].category).toBe("Review");
  expect(()=>categorize(l,l.entries[1],"Bills",true)).toThrow();
 });
 it("suggests but never posts recurrence",()=>{
  const l=addEntries(emptyLedger(),[e(1,"2025-01-10"),e(2,"2025-02-10"),e(3,"2025-03-10")]);
  expect(recurringCandidates(l,"2025-03-11")[0]).toMatchObject({nextOn:"2025-04-10",paise:15000,observations:3});
  expect(l.operations.commitments).toHaveLength(0);
  expect(recurringCandidates(l,"2025-04-11")).toHaveLength(0);
 });
});
