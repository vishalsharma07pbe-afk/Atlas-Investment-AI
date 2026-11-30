import {it,expect} from "vitest";
import {debtPayoff,earlyDepositExit,bondYield,prioritizedGoals,suitabilityReview} from "./advancedPlanning";
import {emptyLedger,validate} from "./ledger";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("compares full minimums and debt priorities with conservation",()=>{
 const rows=[{id:"a",balance:100000,annualBps:2400,minimum:5000},{id:"b",balance:50000,annualBps:800,minimum:5000}];
 const a=debtPayoff(rows,20000,"Avalanche"),s=debtPayoff(rows,20000,"Snowball");
 expect(a.status).toBe("Repaid");expect(a.paid).toBe(150000+a.interest!);expect(a.interest!).toBeLessThanOrEqual(s.interest!);
 expect(debtPayoff(rows,9000,"Avalanche").status).toBe("Budget below required payments");
});
it("computes explicit deposit exit and zero coupon yield",()=>{
 expect(earlyDepositExit({principal:100000,actualAnnualBps:800,elapsedMonths:12,frequency:1,penaltyBps:100,fixedFee:100,interestTaxBps:1000})).toMatchObject({effectiveBps:700,gross:107000,tax:700,net:106200});
 expect(bondYield({cost:90000,face:100000,couponBps:0,periods:1,frequency:1,redemption:100000,couponTaxBps:0,exitFees:0})?.annualBps).toBe(1111);
});
it("never double allocates monthly funding and withholds unsupported investment research",()=>{
 const l=validate({...emptyLedger(),goals:[{id:id(1),kind:"Car",targetPaise:10000,savedPaise:0,targetOn:"2025-03-01"},{id:id(2),kind:"Home",targetPaise:20000,savedPaise:0,targetOn:"2025-04-01"}]});
 const g=prioritizedGoals(l,"2025-01-01",5000,[],3);
 expect(g.rows.map(r=>r.gap)).toEqual([0,15000]);expect(g.rows.reduce((n,r)=>n+r.funded,0)).toBe(15000);
 expect(suitabilityReview(emptyLedger(),"2026-11-30",{months:60,risk:"Growth",maxLoss:1000,nearTerm:0,confirmed:true,retirement:false,ppfEligible:false}).paths).toEqual([]);
});