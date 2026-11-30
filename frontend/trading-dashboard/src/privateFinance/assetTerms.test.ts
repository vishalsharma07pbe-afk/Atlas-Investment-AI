import {describe,it,expect} from "vitest";
import {validateTerms,termSummary,sharedGoalPlan} from "./assetTerms";
import {validateAssets,type Goal} from "./planning";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
describe("typed asset terms and shared funding",()=>{
 it("retains optional asset details without changing recorded values or allowing identity fields",()=>{
  const terms={type:"FD",principal:10000000,annualBps:800,months:12,frequency:4};
  const a={id:id(1),kind:"Fixed deposit",valuePaise:10300000,valuedOn:"2025-01-01",maturityOn:"2026-01-01",terms};
  const saved=validateAssets([a])[0];expect(saved.valuePaise).toBe(10300000);expect(termSummary(saved.terms!).value).toBe(10824322);
  expect(()=>validateAssets([{...a,terms:{...terms,account:"private"}}])).toThrow();
  expect(()=>validateTerms(terms,"Physical gold")).toThrow();
  expect(()=>validateTerms({...terms,frequency:3},"Fixed deposit")).toThrow();
  expect(termSummary(validateTerms({type:"RD",monthly:100000,annualBps:0,months:12},"Recurring deposit")!).value).toBe(1200000);
  expect(termSummary(validateTerms({type:"Metal",weightMg:10000,purityBps:9000,referencePaisePerGram:1000000,discountBps:1000,cost:7000000},"Physical gold")!).value).toBe(8100000);
 });
 it("calculates shared funding by cumulative deadline instead of summing independent contributions",()=>{
  const g:Goal[]=[{id:id(1),kind:"Home",targetPaise:120000,savedPaise:0,targetOn:"2027-01-01"},{id:id(2),kind:"Car",targetPaise:120000,savedPaise:0,targetOn:"2028-01-01"}];
  expect(sharedGoalPlan(g,"2026-01-01",10000,0)).toMatchObject({required:10000,monthlyGap:0,feasible:true});
  expect(sharedGoalPlan(g,"2026-01-01",9000,0)).toMatchObject({required:10000,monthlyGap:1000,feasible:false});
  expect(sharedGoalPlan(g,"2027-01-02",100000,0).required).toBeNull();
  expect(sharedGoalPlan([{...g[0],savedPaise:10000}],"2026-01-01",20000,5000).overAllocated).toBe(true);
 });
});
