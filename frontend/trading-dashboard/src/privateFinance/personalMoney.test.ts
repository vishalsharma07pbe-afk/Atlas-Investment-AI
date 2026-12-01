import {describe,it,expect} from "vitest";
import {addEntries,emptyLedger} from "./ledger";
import {personalMoney,categoryPayments} from "./personalMoney";
const period={start:"2026-11-01",end:"2026-11-30"};
describe("personal money period and category reference",()=>{
 it("reconciles recorded expense/refund and excludes opening balances and other months",()=>{
  const row=(id:string,date:string,kind:"Expense"|"Refund"|"Income"|"Opening cash",paise:number,category:"Food"|"Review"="Review")=>({id:"00000000-0000-4000-8000-"+id.padStart(12,"0"),date,kind,method:"Cash" as const,paise,category});
  const ledger=addEntries(emptyLedger(),[row("1","2026-11-01","Opening cash",100000),row("2","2026-11-02","Expense",10000,"Food"),row("3","2026-11-03","Refund",2000,"Food"),row("4","2026-10-10","Expense",3000,"Food"),row("5","2026-11-04","Income",50000)]);
  const data=personalMoney(ledger,period);
  expect(data.totals.expenses).toBe(8000);
  expect(data.totals.income).toBe(50000);
  expect(data.totals.cashFlow).toBe(42000);
  expect(categoryPayments(ledger,period,"Food").map(p=>p.amount)).toEqual([-2000,10000]);
  expect(data.entries).toHaveLength(3);
 });
 it("does not invent observations for an empty period",()=>{const data=personalMoney(emptyLedger(),period);expect(data.entries).toEqual([]);expect(data.observations).toEqual({income:false,expenses:false,invested:false,cashFlow:false});});
});
