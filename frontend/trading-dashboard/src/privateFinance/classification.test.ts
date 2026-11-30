import {it,expect} from "vitest";
import {addEntries,emptyLedger,importSanitized,summarize,validate,activeEntries} from "./ledger";
import {emptyExpenseDetail,expenseBehavior,expenseDetails,setExpenseDetail} from "./classification";
import {categorize} from "./automation";
import {approveNewSourceWallet} from "./sourceEvidence";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const row=(n:number,sourceAlias:string)=>({id:id(n),date:"2025-01-01",paise:10000,kind:"Expense",method:"UPI",category:"Review",source:"Sanitized statement",status:"Confirmed",confidence:"Reported",incomeCategory:null,sourceAlias,transferAlias:null});
const packet=(entries:unknown[])=>({schema_version:4,currency:"INR",entries});
it("validates closed subcategories and behavioral details without changing balances",()=>{
 const l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-01",paise:10000,kind:"Expense",method:"UPI",category:"Food"}]);
 const next=setExpenseDetail(l,id(1),{...emptyExpenseDetail("Food"),subcategory:"Food delivery",necessity:"Discretionary",frequency:"Recurring"});
 expect(next.entries).toEqual(l.entries);expect(expenseBehavior(next,"2025-01")).toMatchObject({discretionary:10000,recurring:10000});
 expect(summarize(next,"2025-01")).toEqual(summarize(l,"2025-01"));expect(validate(next)).toEqual(next);
 expect(()=>setExpenseDetail(l,id(1),{...emptyExpenseDetail("Food"),subcategory:"private merchant"})).toThrow();
 const cleared=setExpenseDetail(next,id(1),null);expect(expenseDetails(cleared).size).toBe(0);expect(expenseBehavior(cleared,"2025-01").unknown).toBe(10000);
});
it("learns source-specific categories without leaking them to another source",()=>{
 const a=id(10),b=id(11);
 const base=approveNewSourceWallet(importSanitized(emptyLedger(),packet([row(1,a)])),a);
 const learned=categorize(base,activeEntries(base)[0],"Food",true);
 expect(learned.operations.rules).toHaveLength(0);expect(learned.operations.sourceRules).toHaveLength(1);
 const next=importSanitized(learned,packet([row(2,a),row(3,b)]));
 expect(activeEntries(next).map(e=>e.category)).toEqual(["Food","Food","Review"]);
 expect(importSanitized(next,packet([row(2,a),row(3,b)]))).toEqual(next);
});

it("withholds a learned category after a conflicting manual correction",()=>{
 const a=id(10),base=approveNewSourceWallet(importSanitized(emptyLedger(),packet([row(1,a)])),a);
 const learned=categorize(base,activeEntries(base)[0],"Food",true);
 const corrected=categorize(learned,activeEntries(learned)[0],"Groceries",false);
 const next=importSanitized(corrected,packet([row(2,a)]));
 expect(activeEntries(next).map(e=>e.category)).toEqual(["Groceries","Review"]);
 expect(summarize(next,"2025-01").expenses).toBe(20000);
});

it("allows only anonymous custom group slots and never changes ledger totals",()=>{
 const l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-01",paise:10000,kind:"Expense",method:"UPI",category:"Food"}]);
 const tagged=setExpenseDetail(l,id(1),{...emptyExpenseDetail("Food"),tags:["Custom group 1","Custom group 2"]});
 expect(expenseDetails(tagged).get(id(1))?.tags).toEqual(["Custom group 1","Custom group 2"]);
 expect(summarize(tagged,"2025-01")).toEqual(summarize(l,"2025-01"));
 expect(()=>setExpenseDetail(l,id(1),{...emptyExpenseDetail("Food"),tags:["personal name" as never]})).toThrow();
});
