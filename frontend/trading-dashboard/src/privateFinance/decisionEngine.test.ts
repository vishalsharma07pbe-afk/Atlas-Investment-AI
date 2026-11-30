import {expect,it} from "vitest";
import {compareAllocations,type Alternative} from "./decisionEngine";
const cash:Alternative={kind:"Cash reserve",eligible:true,lockMonths:0,maxAllocation:100000,annualNetBps:0,adverseTotalBps:0,exitCostBps:0};
const equity:Alternative={kind:"Diversified equity",eligible:true,lockMonths:0,maxAllocation:100000,annualNetBps:1000,adverseTotalBps:-5000,exitCostBps:0};
const c={capital:100000,months:12,liquidRequired:0,maxLoss:10000,inflationBps:0};
it("conserves capital and enforces modeled downside and liquidity",()=>{
 const x=compareAllocations(c,[cash,equity]);expect(x.examined).toBe(21);expect(x.feasible).toBe(5);
 const best=x.choices[0].row;expect(best.allocations.reduce((s,a)=>s+a.paise,0)).toBe(c.capital);expect(best.loss).toBeLessThanOrEqual(c.maxLoss);
 expect(compareAllocations({...c,maxLoss:0},[cash,equity]).choices[0].row.allocations).toEqual([{kind:"Cash reserve",paise:100000}]);
 expect(compareAllocations({...c,liquidRequired:100000},[cash,equity]).feasible).toBe(1);
});
it("does not allocate to unconfirmed or locked instruments, or exceed limits",()=>{
 expect(compareAllocations(c,[{...equity,eligible:false}]).feasible).toBe(0);
 expect(compareAllocations(c,[{...equity,lockMonths:24}]).feasible).toBe(0);
 expect(compareAllocations(c,[{...cash,maxAllocation:50000}]).feasible).toBe(0);
 expect(()=>compareAllocations(c,[cash,cash])).toThrow();
});
