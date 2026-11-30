import {it,expect} from "vitest";
import {emptyLedger} from "./ledger";
import {carriedCapitalLoss,propertyGainComponent,returnRoute} from "./extendedTax";
const l=emptyLedger(),now="2026-11-30";
it("caps carried losses by assessed year, type and remaining gain",()=>{
 const x={shortGain:100000,longGain:200000,confirmed:true,lots:[{originAY:2018,kind:"Short-term" as const,balance:100000,toShort:50000,toLong:20000,eligibleConfirmed:true}]};
 expect(carriedCapitalLoss(l,now,x)).toMatchObject({shortNet:50000,longNet:180000,carryPotential:0,rows:[{expiresAY:2026,expiresAfterCurrentAY:30000}]});
 expect(()=>carriedCapitalLoss(l,now,{...x,lots:[{...x.lots[0],originAY:2017}]})).toThrow();
 expect(()=>carriedCapitalLoss(l,now,{...x,lots:[{...x.lots[0],kind:"Long-term"}]})).toThrow();
});
it("compares confirmed long-term property components only for eligible acquisition",()=>{
 const x={saleOn:"2026-01-01",acquiredOn:"2020-01-01",nonIndexedGain:20000000,indexedGain:10000000,totalIncome:30000000,confirmed:true};
 expect(propertyGainComponent(l,now,x)).toMatchObject({current:2500000,old:2000000,beforeCess:2000000});
 expect(()=>propertyGainComponent(l,now,{...x,acquiredOn:"2025-01-01"})).toThrow();
 expect(()=>propertyGainComponent(l,now,{...x,indexedGain:null})).toThrow();
});
it("routes narrow return scenarios without certifying eligibility",()=>{
 const x={residentOrdinary:true,business:"None" as const,income:40000000,properties:1,agri:0,gain112A:0,otherGains:false,exclusions:false,confirmed:true};
 expect(returnRoute(l,now,x)).toMatchObject({candidate:"ITR-1",review:true});
 expect(returnRoute(l,now,{...x,otherGains:true}).candidate).toBe("ITR-2");
 expect(returnRoute(l,now,{...x,business:"Other"}).candidate).toBe("ITR-3");
 expect(returnRoute(l,now,{...x,business:"Presumptive"}).candidate).toBe("ITR-4");
});
it("handles an assessed negative indexed comparator without inventing a loss entitlement",()=>{
 expect(propertyGainComponent(l,now,{saleOn:"2026-01-01",acquiredOn:"2020-01-01",nonIndexedGain:10000000,indexedGain:-100000,totalIncome:20000000,confirmed:true})).toMatchObject({current:1250000,old:0,beforeCess:0});
});
it("routes two-property AY 2026–27 cases within the notified simplified scope, but not three or exclusions",()=>{
 const x={residentOrdinary:true,business:"None" as const,income:40000000,properties:2,agri:0,gain112A:0,otherGains:false,exclusions:false,confirmed:true};
 expect(returnRoute(l,now,x).candidate).toBe("ITR-1");
 expect(returnRoute(l,now,{...x,properties:3}).candidate).toBe("ITR-2");
 expect(returnRoute(l,now,{...x,business:"Presumptive"}).candidate).toBe("ITR-4");
 expect(returnRoute(l,now,{...x,exclusions:true}).candidate).toBe("ITR-2");
});
