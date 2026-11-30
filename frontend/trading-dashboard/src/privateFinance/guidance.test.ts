import {describe,it,expect} from "vitest";
import {compareTax,depositProtection,evidenceCurrent,researchPaths,taxPeriods,validateProgress} from "./knowledge";
import {loanScenario,metalScenario,propertyScenario,retirementScenario,termDeposit} from "./calculators";
const now="2026-11-30";
const input={period:taxPeriods[0],age:"Under 60" as const,resident:true,ordinaryOnly:true,salary:127500000,other:0,oldDeductions:0,newDeductions:0,credits:0};
describe("versioned financial guidance",()=>{
 it("implements resident salary rebate boundary and marginal relief",()=>{
  expect(compareTax(input,now).modern.tax).toBe(0);
  expect(compareTax({...input,salary:128500000},now).modern.tax).toBe(1040000);
  expect(compareTax({...input,salary:157500000},now).modern.tax).toBe(10920000);
  expect(compareTax({...input,salary:157500000,period:taxPeriods[1]},now).modern.tax).toBe(10920000);
  expect(compareTax({...input,salary:55000000},now).old.tax).toBe(0);
  expect(compareTax({...input,salary:105000000},now).old.tax).toBe(11700000);
 });
 it("withholds unsupported or expired tax calculations",()=>{
  expect(()=>compareTax({...input,ordinaryOnly:false},now)).toThrow();
  expect(()=>compareTax({...input,salary:501000000},now)).toThrow();
  expect(()=>compareTax({...input,newDeductions:500000000},now)).toThrow();
  expect(()=>compareTax(input,"2027-01-01")).toThrow();
  expect(evidenceCurrent(now)).toBe(true);
 });
 it("protects near-term needs and excludes unsuitable research paths",()=>{
  const base={capital:10000000,reserve:2000000,nearTerm:3000000,months:24,risk:"Capital protection" as const,retirement:false,ppfEligible:true};
  const a=researchPaths(base,now);expect(a.available).toBe(5000000);expect(a.paths.map(p=>p.name)).toEqual(["Eligible bank FD / RD","Government securities"]);
  expect(researchPaths({...base,reserve:10000000},now).paths).toEqual([]);
  expect(researchPaths(base,"2027-01-01").available).toBeNull();
  expect(depositProtection(70000000,true,now)).toEqual({withinLimit:50000000,aboveLimit:20000000});
  expect(depositProtection(70000000,false,now)).toBeNull();
 });
 it("persists only allowed checklist IDs",()=>{
  expect(validateProgress([{journey:"ITR preparation",version:1,checked:["ais"]}])).toHaveLength(1);
  expect(()=>validateProgress([{journey:"ITR preparation",version:1,checked:["PAN"]}])).toThrow();
 });
});
describe("local decision scenarios",()=>{
 it("computes principal, interest and prepayment without losing a paisa",()=>{
  const a=loanScenario(10000000,1200,12),b=loanScenario(10000000,1200,12,100000);
  expect(a.rows.reduce((s,r)=>s+r.principal,0)).toBe(10000000);
  expect(a.total).toBe(10000000+a.interest);expect(a.rows[a.rows.length-1]?.remaining).toBe(0);
  expect(b.interest).toBeLessThan(a.interest);expect(b.months).toBeLessThanOrEqual(a.months);
  expect(loanScenario(10000000,0,12).interest).toBe(0);
 });
 it("uses whole-term compounding, pure metal quantity and zero-real-return retirement",()=>{
  expect(termDeposit(10000000,800,12,1).maturity).toBe(10800000);
  expect(termDeposit(10000000,800,12,4).maturity).toBe(10824322);
  expect(()=>termDeposit(10000000,800,5,4)).toThrow();
  expect(metalScenario(10000,9000,1000000,1000,7000000)).toEqual({value:9000000,resale:8100000,gain:1100000});
  expect(retirementScenario(1000000,0,500,20)).toEqual({firstMonthly:1000000,corpus:240000000});
 });
 it("flags property scenario cash and stressed EMI gaps",()=>{
  const p=propertyScenario({price:100000000,down:20000000,fees:5000000,capital:20000000,reserve:1000000,monthlyIncome:3000000,monthlyNeeds:2500000,existingPayments:0,annualBps:800,months:120});
  expect(p.availableAfterReserve).toBe(-6000000);expect(p.stressAfter).toBeLessThan(p.monthlyAfter);expect(p.affordable).toBe(false);
 });
});
