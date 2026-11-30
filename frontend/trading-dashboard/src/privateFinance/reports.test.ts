import {describe,expect,it} from "vitest";
import {addEntries,emptyLedger,type Entry} from "./ledger";
import {answerQuestion,cashHistory,dailySpending,monthSeries} from "./reports";
const e=(n:number,date:string,kind:Entry["kind"],paise:number,category:Entry["category"]="Review"):Entry=>({id:"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),date,kind,paise,method:"Cash",category});
describe("private command center data",()=>{
 it("keeps month gaps, refunds and recorded cash flow distinct",()=>{
 const l=addEntries(emptyLedger(),[e(1,"2025-01-01","Opening cash",100000),e(2,"2025-01-03","Expense",2000,"Food"),e(3,"2025-01-03","Refund",500,"Food"),e(4,"2025-03-01","Income",10000)]);
 expect(monthSeries(l,"2025-03",3).map(m=>[m.month,m.expenses,m.activity])).toEqual([["2025-01",1500,3],["2025-02",0,0],["2025-03",0,1]]);
 expect(dailySpending(l,"2025-01")[2]).toEqual({day:3,expense:2000,refund:500,count:2});
 expect(cashHistory(l,"2025-01-31")).toEqual([{date:"2025-01-01",balance:100000},{date:"2025-01-03",balance:98500}]);
 expect(answerQuestion("Where did I spend my money?",l,"2025-03-01","2025-01").rows).toEqual([{label:"Food",amount:1500}]);
 });
 it("withholds emergency coverage without matched balances and prior records",()=>{
 const a=answerQuestion("How much emergency money do I have?",emptyLedger(),"2025-03-01");
 expect(a.rows[1].text).toBe("Not enough checked information");
 });
});
