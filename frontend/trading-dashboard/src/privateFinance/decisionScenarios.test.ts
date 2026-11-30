import {expect,it} from "vitest";
import {housingComparison,rentalYield,loanRefinance,coverGap} from "./decisionScenarios";
const base={price:10000000,down:10000000,purchaseCosts:0,startingCapital:10000000,monthlyBudget:100000,rent:100000,ownershipMonthly:0,loanBps:0,loanMonths:12,months:12,rentIncreaseBps:0,homeGrowthBps:0,cashReturnBps:0,saleCostBps:0};
it("compares equal cash and budgets, not rent against EMI alone",()=>{
 const x=housingComparison(base);expect(x.buyTerminal).toBe(11200000);expect(x.rentTerminal).toBe(10000000);
 const bad=housingComparison({...base,monthlyBudget:50000});expect(bad.shortfallAt).toBe(1);expect(bad.buyTerminal).toBeNull();expect(bad.rentTerminal).toBeNull();
 expect(()=>housingComparison({...base,startingCapital:1})).toThrow();
});
it("accounts for remaining loan, sale costs and refinancing fees",()=>{
 const x=housingComparison({...base,down:5000000,loanMonths:24,monthlyBudget:500000});
 expect(x.loanBalance).toBeGreaterThan(0);expect(x.proceeds).toBe(x.home-x.loanBalance);
 expect(loanRefinance({balance:10000000,oldBps:1200,oldMonths:24,newBps:800,newMonths:24,costs:1000}).nominalSaving).toBeGreaterThan(0);
 expect(rentalYield(10000000,100000,200000,0)).toEqual({grossBps:1200,netBps:1000,net:1000000});
 expect(coverGap(100,40)).toBe(60);
});
