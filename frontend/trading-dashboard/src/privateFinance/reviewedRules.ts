// Explicitly scoped rules, sourced from the fixed public catalog. Never
// use an unreviewed downloaded document as executable tax or savings logic.
import {evidenceCurrent,reviewedOn,reviewBy,sources,type SourceKey} from "./knowledge";
import {activeEntries,type Ledger} from "./ledger";
export const reviewedRules={
 equityGains:{version:"ITA1961-AY2026-27-111A-112A-v1",from:"2025-04-01",through:"2026-03-31",sources:["capitalGains","capitalLosses","oldTax"] as const},
 ppf:{version:"PPF2019-paras4-11-v1",from:"2019-12-12",through:null,sources:["ppfScheme","savings"] as const},
 propertyGain:{version:"ITA1961-AY2026-27-112-property-v2",from:"2025-04-01",through:"2026-03-31",sources:["propertyGains","oldTax"] as const},
 capitalCarry:{version:"ITA1961-AY2026-27-74-v1",from:"2025-04-01",through:"2026-03-31",sources:["capitalLosses","oldTax"] as const},
 returnRouting:{version:"ITA1961-AY2026-27-ITR-notification45-v2",from:"2025-04-01",through:"2026-03-31",sources:["oldTax","itr","itrBusiness","itrNotification"] as const},
 epfContributions:{version:"EPFO-capped-wages-2026-09-v1",from:"2014-09-01",through:null,sources:["epf","epfCeiling"] as const},
 npsNormal:{version:"NPS-normal-exit-2026-11-v1",from:"2026-11-25",through:null,sources:["nps","npsNormalExit"] as const},
 smallSavings:{version:"NSI-standard-deposit-2026-11-v1",from:"2026-11-30",through:null,sources:["savings","smallSavingsLimits"] as const},
 depositCover:{version:"DICGC-5L-same-capacity-v1",from:"2020-02-04",through:null,sources:["dicgc"] as const}
} as const;
export type RuleId=keyof typeof reviewedRules;
export function ruleReference(id:RuleId,now:string){
 const rule=reviewedRules[id];return {id,...rule,reviewedOn,reviewBy,current:evidenceCurrent(now),references:rule.sources.map(key=>({key,...sources[key]}))};
}
const MAX=100000000000;
function amount(n:number,min=0,max=MAX){if(!Number.isSafeInteger(n)||n<min||n>max)throw Error("Unsupported reviewed amount");return n;}
function pct(n:number,bps:number){return Number((BigInt(n)*BigInt(bps)+5000n)/10000n);}
export function capitalGainReview(l:Ledger,year:number){
 if(!Number.isInteger(year)||year<2000||year>2098)throw Error("Invalid financial year");
 const start=year+"-04-01",end=(year+1)+"-03-31";
 const rows=activeEntries(l).filter(e=>e.kind==="Investment redemption"&&e.date>=start&&e.date<=end);
 const known=rows.filter(e=>e.capitalActivity?.principalPaise!==null&&e.capitalActivity?.principalPaise!==undefined);
 return {start,end,count:rows.length,proceeds:rows.reduce((n,e)=>n+e.paise,0),knownResult:known.reduce((n,e)=>n+e.paise-e.capitalActivity!.principalPaise!,0),unknown:rows.length-known.length};
}
// Only a separate special-rate component, not full tax. User supplies net
// eligible amounts after reviewed loss set-off and confirms no unused exemption.
export function equityGainComponent(x:{shortNet:number;longNet:number;totalIncome:number;ordinaryExemptionUsed:boolean;confirmed:boolean;resident:boolean},now:string){
 if(!evidenceCurrent(now)||!x.confirmed||!x.resident||!x.ordinaryExemptionUsed)throw Error("Reviewed scope unavailable");
 amount(x.shortNet);amount(x.longNet);amount(x.totalIncome,0,500000000);
 if(x.shortNet+x.longNet>x.totalIncome)throw Error("Gains exceed total income");
 const longTaxable=Math.max(0,x.longNet-12500000),shortTax=pct(x.shortNet,2000),longTax=pct(longTaxable,1250),beforeCess=shortTax+longTax;
 // Cess and rebate depend on overall computation; do not label tax due.
 return {shortTax,longTax,longTaxable,beforeCess,rule:ruleReference("equityGains",now)};
}
// Review current-year loss allocation explicitly; never guess loss ordering.
export function capitalLossAllocation(x:{shortGain:number;longGain:number;shortLoss:number;longLoss:number;shortToShort:number;shortToLong:number;longToLong:number},now:string){
 if(!evidenceCurrent(now))throw Error("Reviewed scope unavailable");
 Object.values(x).forEach(n=>amount(n));
 if(x.shortToShort+x.shortToLong>x.shortLoss||x.longToLong>x.longLoss||x.shortToShort>x.shortGain||x.shortToLong+x.longToLong>x.longGain)throw Error("Invalid loss allocation");
 return {shortNet:x.shortGain-x.shortToShort,longNet:x.longGain-x.shortToLong-x.longToLong,unadjustedShort:x.shortLoss-x.shortToShort-x.shortToLong,unadjustedLong:x.longLoss-x.longToLong};
}
export function ppfContributionReview(x:{openedYear:number;combinedDeposits:number;ownDeposits:number;proposed:number;confirmed:boolean},now:string){
 if(!evidenceCurrent(now)||!x.confirmed)throw Error("Review PPF eligibility and contribution records");
 amount(x.openedYear,2000,2090);amount(x.combinedDeposits);amount(x.ownDeposits);amount(x.proposed);
 const fy=Number(now.slice(0,4))-(Number(now.slice(5,7))<4?1:0);
 if(x.openedYear>fy||x.ownDeposits>x.combinedDeposits||x.combinedDeposits%5000||x.ownDeposits%5000||x.proposed%5000)throw Error("Invalid fiscal year or deposit increment");
 const maturityOn=(x.openedYear+16)+"-03-31";
 // No account extension state is inferred; contribution review only before
 // the original maturity. Rate, withdrawal, default revival are out of scope.
 const matured=now>maturityOn,remaining=Math.max(0,15000000-x.combinedDeposits),minimumGap=Math.max(0,50000-x.ownDeposits);
 return {fy,maturityOn,matured,remaining:matured?null:remaining,minimumGap:matured?null:minimumGap,proposedWithinLimit:!matured&&x.combinedDeposits+x.proposed<=15000000&&(x.ownDeposits>0||x.proposed===0||x.proposed>=50000),rule:ruleReference("ppf",now)};
}
export function evidenceCoverage(records:readonly {sourceId:SourceKey;status:"Downloaded"|"Unavailable";changed:boolean}[],now:string){
 return (Object.keys(reviewedRules) as RuleId[]).map(id=>{
 const r=ruleReference(id,now),required=r.sources.map(key=>records.find(x=>x.sourceId===key));
 const status=!r.current?"Expired review":required.some(x=>x?.changed)?"Changed source needs review":required.some(x=>x?.status!=="Downloaded")?"Source coverage unavailable":"Collected; independent review still required";
 return {id,version:r.version,status,required:r.sources.length,downloaded:required.filter(x=>x?.status==="Downloaded").length};
 });
}
