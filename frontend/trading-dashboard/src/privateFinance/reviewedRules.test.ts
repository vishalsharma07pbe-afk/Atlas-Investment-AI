import {it,expect} from "vitest";
import {equityGainComponent,capitalLossAllocation,ppfContributionReview,evidenceCoverage} from "./reviewedRules";
import {sourceKeys} from "./knowledge";
const now="2026-11-30";
it("applies only confirmed eligible special-rate equity amounts and loss caps",()=>{
 const loss=capitalLossAllocation({shortGain:10000000,longGain:20000000,shortLoss:1000000,longLoss:2000000,shortToShort:1000000,shortToLong:0,longToLong:2000000},now);
 expect(loss).toMatchObject({shortNet:9000000,longNet:18000000});
 const x={shortNet:loss.shortNet,longNet:loss.longNet,totalIncome:40000000,resident:true,confirmed:true,ordinaryExemptionUsed:true};
 expect(equityGainComponent(x,now)).toMatchObject({shortTax:1800000,longTax:687500,beforeCess:2487500});
 expect(()=>equityGainComponent({...x,ordinaryExemptionUsed:false},now)).toThrow();
 expect(()=>equityGainComponent(x,"2027-01-01")).toThrow();
 expect(()=>capitalLossAllocation({shortGain:100,longGain:0,shortLoss:0,longLoss:100,shortToShort:100,shortToLong:0,longToLong:0},now)).toThrow();
});
it("checks PPF annual combined contribution and original fiscal maturity without rates",()=>{
 const x={openedYear:2020,combinedDeposits:10000000,ownDeposits:8000000,proposed:5000000,confirmed:true};
 expect(ppfContributionReview(x,now)).toMatchObject({maturityOn:"2036-03-31",remaining:5000000,proposedWithinLimit:true});
 expect(ppfContributionReview({...x,proposed:5005000},now).proposedWithinLimit).toBe(false);
 expect(()=>ppfContributionReview({...x,proposed:5000001},now)).toThrow();
 expect(ppfContributionReview({...x,openedYear:2010},now).remaining).toBeNull();
});
it("reports changed or missing evidence without treating collection as approval",()=>{
 const rows=sourceKeys.map(sourceId=>({sourceId,status:"Downloaded" as const,changed:sourceId==="capitalGains"}));
 expect(evidenceCoverage(rows,now).find(r=>r.id==="equityGains")?.status).toBe("Changed source needs review");
 expect(evidenceCoverage(rows,now).find(r=>r.id==="ppf")?.status).toBe("Collected; independent review still required");
});