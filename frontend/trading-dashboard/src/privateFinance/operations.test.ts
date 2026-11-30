import {describe,it,expect} from "vitest";
import {activeEntries,addEntries,emptyLedger,resolveMatch,correct,validate,summarize,type Entry} from "./ledger";
import {balanceAt,budgetRunRate,candidatePairs,forecast,latestChecks,ruleCategory,doctor} from "./operations";
const date="2025-01-10";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
function e(n:number,kind:Entry["kind"],paise:number,category:Entry["category"]="Review"):Entry{return {id:id(n),date,kind,paise,method:"Cash",category};}
describe("private money workflows",()=>{
 it("migrates existing preview vault without losing records",()=>{
  const l=emptyLedger();const {operations,journeys,captures,policies,wealthHistory,budgetPlans,taxFacts,notificationReviews,walletState,...prior}=l;expect(policies).toEqual([]);expect(wealthHistory).toEqual([]);expect(budgetPlans).toEqual([]);expect(taxFacts).toEqual([]);expect(notificationReviews).toEqual([]);expect(walletState.wallets).toEqual([]);expect(captures).toEqual([]);expect(operations.rules).toEqual([]);expect(journeys).toEqual([]);
  const migrated=validate({...prior,version:1});
  expect(migrated).toEqual(l);expect(validate({...prior,version:2,operations})).toEqual(l);expect(validate({...prior,version:3,operations,journeys})).toEqual(l);expect(validate({...prior,version:4,operations,journeys,captures})).toEqual(l);expect(validate({...prior,version:5,operations,journeys,captures,policies})).toEqual(l);expect(validate({...prior,version:6,operations,journeys,captures,policies,wealthHistory})).toEqual(l);expect(validate({...prior,version:7,operations,journeys,captures,policies,wealthHistory,budgetPlans})).toEqual(l);expect(validate({...prior,version:8,operations,journeys,captures,policies,wealthHistory,budgetPlans,taxFacts})).toEqual(l);expect(validate({...prior,version:9,operations,journeys,captures,policies,wealthHistory,budgetPlans,taxFacts,notificationReviews})).toEqual(l);
 });
 it("matches exact approved rule on new expenses without mutating original",()=>{
  const l=validate({...emptyLedger(),operations:{...emptyLedger().operations,rules:[{id:id(5),method:"Cash",paise:1500,category:"Food"}]}});
  const row=e(1,"Expense",1500);
  expect(ruleCategory(row,l.operations.rules)).toBe("Food");
  expect(ruleCategory(e(2,"Expense",1501),l.operations.rules)).toBe("Review");
  const added=addEntries(l,[row]);expect(added.entries[0].category).toBe("Review");expect(activeEntries(added)[0].category).toBe("Food");
  expect(addEntries(added,[row]).corrections.length).toBe(1);
  expect(()=>validate({...l,operations:{...l.operations,rules:[{...l.operations.rules[0],receiver:"private"}]}})).toThrow();
 });
 it("flags ambiguous duplicates and only voids on explicit resolution",()=>{
  let l=addEntries(emptyLedger(),[e(1,"Expense",500,"Food"),e(2,"Expense",500,"Food")]);
  expect(candidatePairs(l)).toHaveLength(1);
  expect(summarize(l,"2025-01").expenses).toBe(1000);
  l=resolveMatch(l,{id:id(3),leftId:id(1),rightId:id(2),kind:"Duplicate"});
  expect(candidatePairs(l)).toHaveLength(0);expect(summarize(l,"2025-01").expenses).toBe(500);expect(l.entries.length).toBe(2);
 });
 it("links a refund and inherits category, rejecting over-refund",()=>{
  let l=addEntries(emptyLedger(),[e(1,"Expense",1000,"Food"),e(2,"Refund",400),e(3,"Refund",700)]);
  l=resolveMatch(l,{id:id(4),leftId:id(1),rightId:id(2),kind:"Refund"});
  expect(activeEntries(l)[1].category).toBe("Food");
  expect(()=>resolveMatch(l,{id:id(5),leftId:id(1),rightId:id(3),kind:"Refund"})).toThrow();
  expect(()=>correct(l,{id:id(6),entryId:id(1),date,action:"Void",category:null})).toThrow();
  expect(()=>correct(l,{id:id(7),entryId:id(2),date,action:"Void",category:null})).toThrow();
 });
 it("reconciles counted money without inventing spending and forecasts schedules",()=>{
  let l=addEntries(emptyLedger(),[e(1,"Opening cash",100000),e(2,"Expense",10000,"Food")]);
  l=validate({...l,budgets:[{month:"2025-01",category:"Food",paise:20000}],operations:{...l.operations,checks:[{id:id(3),wallet:"Cash",date,paise:85000}],commitments:[{id:id(4),kind:"Rent",paise:30000,nextOn:"2025-01-31",repeat:"Monthly"},{id:id(5),kind:"Salary",paise:50000,nextOn:"2025-02-01",repeat:"Monthly"}]}});
  expect(balanceAt(l,"Cash",date)).toBe(90000);
  expect(latestChecks(l)[0].difference).toBe(-5000);
  expect(summarize(l,"2025-01").expenses).toBe(10000);
  expect(forecast(l,date,60).rows.map(r=>r.date)).toEqual(["2025-01-31","2025-02-01","2025-02-28","2025-03-01"]);
  expect(forecast(l,date,30).projected).toBe(110000);
  expect(budgetRunRate(l,"2025-01",date)[0].projection).toBe(31000);
  expect(doctor(l,date).alerts.some(a=>a.label.includes("matching"))).toBe(true);
 });
});
