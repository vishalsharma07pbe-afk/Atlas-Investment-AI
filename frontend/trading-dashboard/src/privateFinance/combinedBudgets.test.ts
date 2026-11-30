import {it,expect} from "vitest";
import {emptyLedger,validate,addEntries} from "./ledger";
import {budgetStatus,budgetKey} from "./budgetPlans";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("combines distinct categories under one cap and withholds incomplete projections",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-02",kind:"Expense",method:"Cash",paise:1000,category:"Food"},{id:id(2),date:"2025-01-03",kind:"Expense",method:"Cash",paise:2000,category:"Groceries"},{id:id(3),date:"2025-01-04",kind:"Expense",method:"Cash",paise:5000,category:"Travel"}]);
 const plan={id:id(4),scope:"Combined spending",groupCategories:["Groceries","Food"],cadence:"Monthly",startsOn:"2025-01-01",paise:4000,nearBps:7500,carryUnused:false};
 l=validate({...l,budgetPlans:[plan]});expect(budgetStatus(l,"2025-01-20")[0]).toMatchObject({spent:3000,remaining:1000,status:"Near limit",unresolved:false});
 expect(budgetKey(l.budgetPlans[0])).toBe("Combined spending/Monthly/Food,Groceries");
 expect(()=>validate({...l,budgetPlans:[{...plan,groupCategories:["Food","Food"]}]})).toThrow();
 l=addEntries(l,[{id:id(5),date:"2025-01-05",kind:"Unclassified debit",method:"Bank",paise:1000,category:"Review"}]);
 expect(budgetStatus(l,"2025-01-20")[0]).toMatchObject({spent:3000,projected:null,unresolved:true});
});