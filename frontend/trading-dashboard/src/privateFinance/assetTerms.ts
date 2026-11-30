// Typed, local asset terms; scenarios never overwrite dated recorded valuations.
import {monthlyGrowth,bondCashFlows} from "./longTermFinance";
import {metalScenario,termDeposit} from "./calculators";
import {depositScenario,goalPlan,type Asset,type Goal} from "./planning";
export type AssetTerms=
 |{type:"FD";principal:number;annualBps:number;months:number;frequency:1|2|4|12}
 |{type:"RD";monthly:number;annualBps:number;months:number}
 |{type:"Retirement";monthly:number;annualBps:number;months:number}
 |{type:"Bond";face:number;cost:number;couponBps:number;months:number;frequency:1|2|4|12;redemption:number;taxBps:number}
 |{type:"Metal";weightMg:number;purityBps:number;referencePaisePerGram:number;discountBps:number;cost:number};
const max=100000000000;
function n(v:unknown,min:number,max:number):number{if(typeof v!=="number"||!Number.isSafeInteger(v)||v<min||v>max)throw Error("Invalid numeric term");return v;}
function obj(raw:unknown,keys:string[]):Record<string,unknown>{
 if(!raw||typeof raw!=="object"||Array.isArray(raw)||Object.keys(raw).length!==keys.length||keys.some(k=>!Object.prototype.hasOwnProperty.call(raw,k)))throw Error("Unexpected asset terms");
 return raw as Record<string,unknown>;
}
export function validateTerms(raw:unknown,kind:Asset["kind"]):AssetTerms|null{
 if(raw===null)return null;
 if(!raw||typeof raw!=="object")throw Error("Invalid asset terms");
 const t=(raw as Record<string,unknown>).type;
 if(t==="FD"&&kind==="Fixed deposit"){
  const x=obj(raw,["type","principal","annualBps","months","frequency"]),frequency=n(x.frequency,1,12);
  if(frequency!==1&&frequency!==2&&frequency!==4&&frequency!==12)throw Error("Invalid compounding");
  const a:Extract<AssetTerms,{type:"FD"}>={type:"FD",principal:n(x.principal,1,max),annualBps:n(x.annualBps,0,3000),months:n(x.months,1,480),frequency};termDeposit(a.principal,a.annualBps,a.months,a.frequency);return a;
 }
 if(t==="RD"&&kind==="Recurring deposit"){
  const x=obj(raw,["type","monthly","annualBps","months"]),a={type:"RD" as const,monthly:n(x.monthly,1,max),annualBps:n(x.annualBps,0,3000),months:n(x.months,1,480)};depositScenario(0,a.monthly,a.annualBps,a.months);return a;
 }
 if(t==="Retirement"&&["PPF","EPF","NPS"].includes(kind)){
  const x=obj(raw,["type","monthly","annualBps","months"]),a={type:"Retirement" as const,monthly:n(x.monthly,0,max),annualBps:n(x.annualBps,-10000,3000),months:n(x.months,1,720)};
  if(kind!=="NPS"&&a.annualBps<0)throw Error("Use a nonnegative savings rate");
  return a;
 }
 if(t==="Bond"&&kind==="Bonds outside portfolio"){
  const x=obj(raw,["type","face","cost","couponBps","months","frequency","redemption","taxBps"]),frequency=n(x.frequency,1,12);
  if(frequency!==1&&frequency!==2&&frequency!==4&&frequency!==12)throw Error("Invalid coupon frequency");
  const a:Extract<AssetTerms,{type:"Bond"}>={type:"Bond",face:n(x.face,1,max),cost:n(x.cost,1,max),couponBps:n(x.couponBps,0,4000),months:n(x.months,1,480),frequency,redemption:n(x.redemption,0,max),taxBps:n(x.taxBps,0,10000)};
  bondCashFlows(a);return a;
 }
 if(t==="Metal"&&["Physical gold","Physical silver","Other physical metal"].includes(kind)){
  const x=obj(raw,["type","weightMg","purityBps","referencePaisePerGram","discountBps","cost"]),a={type:"Metal" as const,weightMg:n(x.weightMg,1,1000000000),purityBps:n(x.purityBps,1,10000),referencePaisePerGram:n(x.referencePaisePerGram,1,max),discountBps:n(x.discountBps,0,10000),cost:n(x.cost,0,max)};
  metalScenario(a.weightMg,a.purityBps,a.referencePaisePerGram,a.discountBps,a.cost);return a;
 }
 throw Error("Terms do not match asset");
}
export function termSummary(t:AssetTerms,recordedValue=0){
 if(t.type==="Retirement"){const x=monthlyGrowth(recordedValue,t.monthly,t.annualBps,t.months);return {label:"Modeled future balance",value:x.projected,otherLabel:"Modeled growth",other:x.growth};}
 if(t.type==="Bond"){const x=bondCashFlows(t);return {label:"Modeled future cash receipts",value:x.total,otherLabel:"Net coupon total",other:x.netCoupons};}
 if(t.type==="FD"){const x=termDeposit(t.principal,t.annualBps,t.months,t.frequency);return {label:"Estimated maturity",value:x.maturity,otherLabel:"Estimated interest",other:x.interest};}
 if(t.type==="RD"){const x=depositScenario(0,t.monthly,t.annualBps,t.months);return {label:"Estimated maturity",value:x.projected,otherLabel:"Estimated interest",other:x.interest};}
 const x=metalScenario(t.weightMg,t.purityBps,t.referencePaisePerGram,t.discountBps,t.cost);
 return {label:"Estimated resale",value:x.resale,otherLabel:"Difference from cost",other:x.gain};
}
// No-growth earliest-deadline funding bound for independently earmarked
// existing savings and shared, constant monthly contributions. No asset sale.
export function sharedGoalPlan(goals:Goal[],now:string,monthly:number,earmarkedAvailable:number){
 n(monthly,0,max);n(earmarkedAvailable,0,max);
 const items=goals.map(g=>({...goalPlan(g,now),kind:g.kind,id:g.id})).sort((a,b)=>a.months-b.months||a.id.localeCompare(b.id));
 const earmarked=goals.reduce((s,g)=>s+g.savedPaise,0);
 const expired=items.some(g=>g.remaining>0&&g.months===0);
 let cumulative=0,required=0;
 const milestones=items.filter(g=>g.remaining>0&&g.months>0).map(g=>{cumulative+=g.remaining;const need=Math.ceil(cumulative/g.months);required=Math.max(required,need);return {...g,cumulative,capacity:monthly*g.months,gap:Math.max(0,cumulative-monthly*g.months)};});
 return {earmarked,overAllocated:earmarked>earmarkedAvailable,expired,required:expired?null:required,monthlyGap:expired?null:Math.max(0,required-monthly),milestones,feasible:!expired&&earmarked<=earmarkedAvailable&&monthly>=required};
}
