import {it,expect} from "vitest";
import {activeEntries,addEntries,emptyLedger,postings,resolveMatch,setExpenseSplit,summarize,validate} from "./ledger";
import {dailySpending} from "./reports";
import {budgetStatus} from "./budgetPlans";
import {recentMoney} from "./MoneyCommandCenter";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const row=(n:number,kind:string,paise:number)=>({id:id(n),date:"2025-01-01",kind,paise,method:"Bank",category:"Review"});
it("separates explicit transfer charges from principal across the ledger and reports",()=>{
 const l=addEntries(emptyLedger(),[row(1,"Expense",100500),row(2,"Income",100000)]);
 const next=resolveMatch(l,{id:id(3),leftId:id(1),rightId:id(2),kind:"Transfer with fee"});
 expect(summarize(next,"2025-01")).toMatchObject({expenses:500,income:0,balances:{online:-500},moneyInTransit:0,spending:{"Financial fees":500}});
 expect(dailySpending(next,"2025-01")[0]).toMatchObject({expense:500,refund:0,count:1});
 expect(recentMoney(next,"2025-01-31")[5].spent).toBe(500);
 expect(activeEntries(next).every(e=>postings(e).reduce((n,[,p])=>n+p,0)===0)).toBe(true);
 expect(validate(next)).toEqual(next);
});
it("splits one expense exactly, updates budgets, retains history and rejects incompatible links",()=>{
 const l=addEntries(emptyLedger(),[row(1,"Expense",10000),row(2,"Income",10000)]);
 const next=setExpenseSplit(l,id(1),[{category:"Food",paise:4000},{category:"Shopping",paise:6000}]);
 expect(next.entries).toEqual(l.entries);
 expect(summarize(next,"2025-01")).toMatchObject({expenses:10000,review:0,spending:{Food:4000,Shopping:6000,Review:0},balances:{online:0}});
 const budget=validate({...next,budgetPlans:[{id:id(3),scope:"Food",cadence:"Monthly",startsOn:"2025-01-01",paise:5000,nearBps:9000,carryUnused:false}]});
 expect(budgetStatus(budget,"2025-01-10")[0].spent).toBe(4000);
 expect(dailySpending(next,"2025-01")[0]).toMatchObject({expense:10000,count:1});
 expect(()=>resolveMatch(next,{id:id(4),leftId:id(1),rightId:id(2),kind:"Self transfer"})).toThrow();
 expect(()=>setExpenseSplit(l,id(1),[{category:"Food",paise:4000},{category:"Shopping",paise:5000}])).toThrow();
 const restored=setExpenseSplit(next,id(1),null);expect(restored.operations.splits).toHaveLength(2);expect(summarize(restored,"2025-01").spending.Review).toBe(10000);
});