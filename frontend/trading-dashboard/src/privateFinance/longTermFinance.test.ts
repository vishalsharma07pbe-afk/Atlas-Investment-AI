import {expect,it} from "vitest";
import {monthlyGrowth,bondCashFlows,retirementProjection,retirementStress} from "./longTermFinance";
import {validateTerms,termSummary} from "./assetTerms";
it("uses recorded savings and explicit contributions and allows adverse market growth",()=>{
 expect(monthlyGrowth(100000,1000,0,12)).toEqual({projected:112000,contributed:112000,growth:0});
 expect(monthlyGrowth(100000,0,-1200,12).projected).toBeLessThan(100000);
 const t=validateTerms({type:"Retirement",monthly:1000,annualBps:0,months:12},"PPF")!;
 expect(termSummary(t,100000).value).toBe(112000);
 expect(()=>validateTerms({...t,account:"forbidden"},"PPF")).toThrow();
 expect(()=>validateTerms({type:"Retirement",monthly:1000,annualBps:-100,months:12},"EPF")).toThrow();
});
it("calculates remaining bond cash flows, not fictional live bond prices",()=>{
 const x={type:"Bond" as const,face:100000,cost:98000,couponBps:800,months:12,frequency:2,redemption:100000,taxBps:2500};
 expect(bondCashFlows(x)).toMatchObject({grossCoupon:4000,netCoupon:3000,netCoupons:6000,total:106000,profit:8000});
 expect(termSummary(validateTerms(x,"Bonds outside portfolio")!).value).toBe(106000);
 expect(()=>bondCashFlows({...x,months:5})).toThrow();
});
it("models pension gaps, zero real return and worse stress without guaranteeing outcomes",()=>{
 const x={starting:100000,monthly:1000,spendingToday:10000,pensionAtRetirement:2000,monthsToRetirement:12,retirementMonths:120,inflationBps:0,accumulationBps:0,retirementRealBps:0};
 expect(retirementProjection(x)).toMatchObject({spending:10000,gap:8000,projected:112000,required:960000,shortfall:848000});
 const r=retirementStress(x);expect(r.adverse.required).toBeGreaterThan(r.base.required);expect(r.adverse.projected).toBeLessThan(r.base.projected);
 expect(retirementProjection({...x,pensionAtRetirement:10000}).required).toBe(0);
});
