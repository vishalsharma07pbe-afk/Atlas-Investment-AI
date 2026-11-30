import {describe,it,expect} from "vitest";
import {integratedPlan} from "./integratedPlan";
import {addEntries,emptyLedger,validate,type Entry} from "./ledger";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const e=(n:number,date:string,kind:Entry["kind"],paise:number,category:Entry["category"]="Review"):Entry=>({id:id(n),date,kind,paise,method:"Cash",category});
describe("integrated local financial planning",()=>{
 it("withholds capacity on empty or unverified records",()=>{
  const p=integratedPlan(emptyLedger(),"2025-04-01");expect(p.monthly).toBeNull();expect(p.cashBoundary).toBeNull();expect(p.total).toBe(0);
 });
 it("reuses checked cash, observed months, reserve and goal constraints without external input",()=>{
  let l=addEntries(emptyLedger(),[e(1,"2025-01-01","Opening cash",100000),e(2,"2025-01-02","Income",50000),e(3,"2025-01-03","Expense",20000,"Food"),e(4,"2025-02-02","Income",50000),e(5,"2025-02-03","Expense",25000,"Food"),e(6,"2025-03-02","Income",50000),e(7,"2025-03-03","Expense",30000,"Food")]);
  l=validate({...l,goals:[{id:id(8),kind:"Emergency savings",targetPaise:100000,savedPaise:100000,targetOn:"2025-12-01"}],operations:{...l.operations,checks:[{id:id(9),wallet:"Cash",date:"2025-04-01",paise:175000},{id:id(10),wallet:"Online",date:"2025-04-01",paise:0},{id:id(11),wallet:"Card debt",date:"2025-04-01",paise:0}]}});
  const p=integratedPlan(l,"2025-04-01");expect(p.monthly).toBe(20000);expect(p.uncommittedMonthly).toBe(20000);expect(p.cashBoundary).toBe(75000);expect(p.total).toBe(175000);
  const withGoal=validate({...l,goals:[...l.goals,{id:id(13),kind:"Home",targetPaise:120000,savedPaise:0,targetOn:"2026-04-01"}]});
  expect(integratedPlan(withGoal,"2025-04-01").uncommittedMonthly).toBe(10000);
  const unresolved=addEntries(l,[e(12,"2025-04-01","Expense",1000)]);
  expect(integratedPlan(unresolved,"2025-04-01").monthly).toBeNull();
 });
});
