import {it,expect} from "vitest";
import {retirementFunding,retirementProjection} from "./longTermFinance";
it("finds the least whole-paise contribution for fixed assumptions",()=>{
 const x={starting:0,monthly:0,spendingToday:1000,pensionAtRetirement:0,monthsToRetirement:12,retirementMonths:12,inflationBps:0,accumulationBps:0,retirementRealBps:0};
 const r=retirementFunding(x,800);expect(r.base).toBe(1000);expect(r.baseGap).toBe(200);
 expect(retirementProjection({...x,monthly:r.base!}).shortfall).toBe(0);
 expect(retirementProjection({...x,monthly:r.base!-1}).shortfall).toBeGreaterThan(0);
 expect(r.adverse!).toBeGreaterThan(r.base!);
 expect(retirementFunding({...x,monthsToRetirement:0},null).base).toBeNull();
 expect(retirementFunding({...x,starting:12000},null).base).toBe(0);
});