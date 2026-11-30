import {it,expect} from "vitest";
import {emptyLedger,addEntries,correct,resolveMatch,setExpenseSplit,summarize,type Entry} from "./ledger";
import {activitySeries} from "./activitySeries";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const e=(n:number,kind:Entry["kind"],paise:number,category:Entry["category"]="Review",month="2025-01"):Entry=>({id:id(n),kind,paise,method:"Cash",category,date:month+"-01"});
it("matches canonical monthly totals across corrections, split, refund and missing months",()=>{
 let l=addEntries(emptyLedger(),[e(1,"Income",10000),e(2,"Expense",4000,"Food"),e(3,"Refund",1000,"Food"),e(4,"Investment",2000),e(5,"Expense",100,"Food","2025-02")]);
 l=setExpenseSplit(l,id(2),[{category:"Food",paise:2000},{category:"Groceries",paise:2000}]);
 l=resolveMatch(l,{id:id(6),leftId:id(2),rightId:id(3),kind:"Refund",allocation:[{category:"Food",paise:1000}]});
 l=correct(l,{id:id(7),entryId:id(5),date:"2025-02-01",action:"Void",category:null});
 const rows=activitySeries(l,["2025-01","2025-02","2025-03"]);
 for(const r of rows){const s=summarize(l,r.month);expect(r).toMatchObject({income:s.income,expenses:s.expenses,invested:s.invested});}
 expect(rows[0]).toMatchObject({activity:4,income:10000,expenses:3000,invested:2000});expect(rows[1].activity).toBe(0);expect(rows[2].activity).toBe(0);
});
