import {expect,it} from "vitest";
import {addEntries,emptyLedger,validate,type Entry} from "./ledger";
import {annualActivity,financialCalendar,spendingInsights} from "./financialInsights";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const expense=(n:number,date:string,paise:number):Entry=>({id:id(n),date,kind:"Expense",method:"UPI",category:"Food",paise});
it("uses comparable recorded history and suggests but does not create limits",()=>{
 const l=addEntries(emptyLedger(),[expense(1,"2025-01-03",100000),expense(2,"2025-01-05",100000),expense(3,"2025-02-03",100000),expense(4,"2025-02-05",100000),expense(5,"2025-03-03",100000),expense(6,"2025-03-05",100000),expense(7,"2025-04-01",250000)]);
 const x=spendingInsights(l,"2025-04-01");expect(x.suggestions).toEqual([{category:"Food",paise:200000}]);expect(x.unusual[0]).toMatchObject({id:id(7),typical:100000,count:6});expect(l.budgets).toEqual([]);
 expect(annualActivity(l,2025)).toMatchObject({observed:4,expenses:850000});
 expect(spendingInsights(emptyLedger(),"2025-04-01").suggestions).toEqual([]);
});
it("combines dates without posting or combining potentially overlapping obligations",()=>{
 const l=validate({...emptyLedger(),assets:[{id:id(1),kind:"Fixed deposit",valuePaise:500000,valuedOn:"2025-01-01",maturityOn:"2025-04-10"}],policies:[{id:id(2),kind:"Health",coverage:1000000,premium:50000,renewalOn:"2025-04-05",frequency:"Yearly"}],goals:[{id:id(3),kind:"Car",targetPaise:100000,savedPaise:10000,targetOn:"2025-04-20"}]});
 const rows=financialCalendar(l,"2025-04-01");expect(rows.map(r=>r.type)).toEqual(["Insurance","Maturity","Goal"]);expect(rows[1].amount).toBeNull();expect(l.entries).toEqual([]);
});
