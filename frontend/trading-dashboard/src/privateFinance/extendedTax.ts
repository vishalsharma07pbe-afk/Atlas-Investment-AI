// Narrow AY 2026–27 rule components. No raw return or assessed tax documents.
import {evidenceGate} from "./knowledgeGate";
import {reviewedRules,ruleReference,type RuleId} from "./reviewedRules";
import type {Ledger} from "./ledger";
const MAX=100000000000;
const amount=(n:number,max=MAX)=>{if(!Number.isSafeInteger(n)||n<0||n>max)throw Error("Unsupported tax amount");return n;};
function gate(l:Ledger,id:RuleId,now:string,confirmed:boolean){
 const g=evidenceGate(l,reviewedRules[id].sources,now);if(!confirmed||!g.allowed)throw Error("Review scope or source evidence unavailable");
}
export type CarryLoss={originAY:number;kind:"Short-term"|"Long-term";balance:number;toShort:number;toLong:number;eligibleConfirmed:boolean};
export function carriedCapitalLoss(l:Ledger,now:string,x:{shortGain:number;longGain:number;lots:CarryLoss[];confirmed:boolean}){
 gate(l,"capitalCarry",now,x.confirmed);amount(x.shortGain);amount(x.longGain);
 if(!Array.isArray(x.lots)||x.lots.length>16)throw Error("Too many assessed balances");
 const seen=new Set<string>();let shortUsed=0,longUsed=0;
 const rows=x.lots.map(r=>{
 const key=r.originAY+"/"+r.kind;
 if(!Number.isInteger(r.originAY)||r.originAY<2018||r.originAY>=2026||!["Short-term","Long-term"].includes(r.kind)||seen.has(key)||!r.eligibleConfirmed)throw Error("Confirm eligible assessed loss in preceding eight AYs");
 seen.add(key);amount(r.balance);amount(r.toShort);amount(r.toLong);
 if(r.toShort+r.toLong>r.balance||r.kind==="Long-term"&&r.toShort!==0)throw Error("Loss allocation exceeds eligible balance or type");
 shortUsed+=r.toShort;longUsed+=r.toLong;const unused=r.balance-r.toShort-r.toLong,expiresAY=r.originAY+8;
 return {...r,unused,expiresAY,carryPotential:expiresAY>2026?unused:0,expiresAfterCurrentAY:expiresAY===2026?unused:0};
 });
 if(shortUsed>x.shortGain||longUsed>x.longGain)throw Error("Losses exceed remaining current gains");
 return {rows,shortNet:x.shortGain-shortUsed,longNet:x.longGain-longUsed,carryPotential:rows.reduce((n,r)=>n+r.carryPotential,0),rule:ruleReference("capitalCarry",now)};
}
const percent=(n:number,bps:number)=>Number((BigInt(n)*BigInt(bps)+5000n)/10000n);
export function propertyGainComponent(l:Ledger,now:string,x:{saleOn:string;acquiredOn:string;nonIndexedGain:number;indexedGain:number|null;totalIncome:number;confirmed:boolean}){
 gate(l,"propertyGain",now,x.confirmed);
 const date=(d:string)=>/^20\d\d-\d\d-\d\d$/.test(d)&&Number.isFinite(Date.parse(d+"T00:00:00Z"))&&new Date(d+"T00:00:00Z").toISOString().slice(0,10)===d;
 if(!date(x.saleOn)||!date(x.acquiredOn)||x.saleOn<"2025-04-01"||x.saleOn>"2026-03-31")throw Error("Outside supported sale period");
 const acquired=new Date(x.acquiredOn+"T00:00:00Z");acquired.setUTCFullYear(acquired.getUTCFullYear()+2);
 if(x.saleOn<=acquired.toISOString().slice(0,10))throw Error("Only confirmed long-term property gains");
 amount(x.nonIndexedGain);amount(x.totalIncome,500000000);if(x.nonIndexedGain>x.totalIncome)throw Error("Gain exceeds total income");
 const grandfather=x.acquiredOn<"2024-07-23";
 if(grandfather!==(x.indexedGain!==null))throw Error("Confirmed alternative indexed gain required for eligible acquisition");
 if(x.indexedGain!==null&&(!Number.isSafeInteger(x.indexedGain)||Math.abs(x.indexedGain)>MAX))throw Error("Unsupported assessed comparison");
 // Negative indexed comparator contributes no tax in this isolated comparison;
 // it is not an independently usable capital loss or carry-forward entitlement.
 const current=percent(x.nonIndexedGain,1250),old=x.indexedGain===null?null:percent(Math.max(0,x.indexedGain),2000);
 return {current,old,beforeCess:old===null?current:Math.min(current,old),grandfather,rule:ruleReference("propertyGain",now)};
}
// Conservative AY 2026–27 routing only, including the two-property
// amendment in Notification 45/2026; official utility confirmation required.
export function returnRoute(l:Ledger,now:string,x:{residentOrdinary:boolean;business:"None"|"Presumptive"|"Other";income:number;properties:number;agri:number;gain112A:number;otherGains:boolean;exclusions:boolean;confirmed:boolean}){
 gate(l,"returnRouting",now,x.confirmed);amount(x.income);amount(x.agri);amount(x.gain112A);
 if(!Number.isInteger(x.properties)||x.properties<0||x.properties>100||!["None","Presumptive","Other"].includes(x.business)||x.gain112A>x.income)throw Error("Invalid return facts");
 const narrow=x.residentOrdinary&&x.income<=500000000&&x.properties<=2&&x.agri<=500000&&x.gain112A<=12500000&&!x.otherGains&&!x.exclusions;
 const candidate=x.business==="None"?(narrow?"ITR-1":"ITR-2"):x.business==="Presumptive"&&narrow?"ITR-4":"ITR-3";
 return {candidate,review:true,reason:narrow?"Narrow scenario; confirm notified form and all exclusions":"Simplified form not established; review broader return form and official instructions",rule:ruleReference("returnRouting",now)};
}
