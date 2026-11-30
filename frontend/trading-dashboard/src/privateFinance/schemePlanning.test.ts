import {it,expect} from "vitest";
import {emptyLedger} from "./ledger";
import {standardIncomeScheme,epfCappedContribution,npsNormalExit,savingsPayoutSchedule} from "./schemePlanning";
const l=emptyLedger(),now="2026-11-30";
it("uses the dated capped payroll boundary and separates EPS",()=>{
 const x={payMonth:"2026-10",eligibleWages:3000000,employeeBps:1200,employerBps:1200,epsEligible:true,confirmed:true};
 expect(epfCappedContribution(l,now,x)).toMatchObject({ceiling:2500000,employee:300000,employer:300000,eps:208300,employerEPF:91700,epfTotal:391700});
 expect(epfCappedContribution(l,now,{...x,payMonth:"2026-08"}).ceiling).toBe(1500000);
 expect(()=>epfCappedContribution(l,now,{...x,payMonth:"2026-09"})).toThrow();
});
it("enforces reviewed NPS normal exit allocation and conserves corpus",()=>{
 const x={apw:200000000,sector:"Non-government" as const,lump:160000000,annuity:40000000,periodic:0,periodicYears:0,annuityRateBps:600,confirmed:true};
 expect(npsNormalExit(l,now,x)).toMatchObject({minAnnuity:40000000,maxLump:160000000,annuityMonthly:200000});
 expect(()=>npsNormalExit(l,now,{...x,sector:"Government"})).toThrow();
 expect(()=>npsNormalExit(l,now,{...x,apw:100000000,lump:60000000,annuity:0,periodic:40000000,periodicYears:5})).toThrow();
});
it("preserves anchored payout dates and returns principal once",()=>{
 const r=savingsPayoutSchedule({principal:100000,annualBps:1200,months:3,frequency:12,taxBps:1000,startOn:"2025-01-31"});
 expect(r.rows.map(x=>x.date)).toEqual(["2025-02-28","2025-03-31","2025-04-30"]);expect(r.rows.map(x=>x.principal)).toEqual([0,0,100000]);expect(r.netTotal).toBe(2700);
});
it("checks standard single MIS and senior SCSS aggregate caps, age and deposit multiples",()=>{
 const x={scheme:"MIS" as const,age:35,existingPrincipal:80000000,proposed:10000000,annualBps:740,taxBps:1000,confirmed:true};
 expect(standardIncomeScheme(emptyLedger(),"2026-11-30",x)).toMatchObject({remainingAfter:0,frequency:12,termYears:5});
 expect(()=>standardIncomeScheme(emptyLedger(),"2026-11-30",{...x,proposed:10100000})).toThrow();
 expect(()=>standardIncomeScheme(emptyLedger(),"2026-11-30",{...x,scheme:"SCSS"})).toThrow();
 expect(standardIncomeScheme(emptyLedger(),"2026-11-30",{...x,scheme:"SCSS",age:60})).toMatchObject({frequency:4});
});
