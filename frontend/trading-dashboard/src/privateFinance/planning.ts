// Pure private planning models. Only generic asset and goal classes; no identities.
// Recorded asset values are not provider quotes and are excluded from investment recommendations.
import {validateTerms,type AssetTerms} from "./assetTerms";
import {validateLoanTerms,type LoanTerms} from "./protection";
export const assetKinds=["Existing stocks & funds (total)","Fixed deposit","Recurring deposit","PPF","EPF","NPS","Physical gold","Physical silver","Other physical metal","Bonds outside portfolio","Property","Other asset","Other debt"] as const;
export type AssetKind=typeof assetKinds[number];
export const goalKinds=["Emergency savings","Home","Car","Education","Retirement","Travel","Other"] as const;
export type GoalKind=typeof goalKinds[number];
export type PersonalDebtTerms={direction:"Lent"|"Borrowed";alias:string;originalPaise:number;openedOn:string;dueOn:string|null;disputed:boolean};
export type Asset={id:string;kind:AssetKind;valuePaise:number;valuedOn:string;maturityOn:string|null;terms?:AssetTerms|null;loanTerms?:LoanTerms|null;valuationEvidence?:{kind:"Signed metal reference";packHash:string};portfolioObservedAt?:string;personalDebt?:PersonalDebtTerms};
export type GoalLink={assetId:string;shareBps:number};
export type Goal={id:string;kind:GoalKind;targetPaise:number;savedPaise:number;targetOn:string;links?:GoalLink[];inflation?:{baseOn:string;annualBps:number};priority?:1|2|3;fundingBudget?:{monthlyPaise:number;startsOn:string}};
const MAX=100000000000;
const idPattern=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const localDay=()=>{const parts=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date());return ["year","month","day"].map(t=>parts.find(p=>p.type===t)?.value).join("-");};
function date(v:unknown):v is string{
 if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;
 const d=new Date(v+"T00:00:00Z");return Number.isFinite(d.valueOf())&&d.toISOString().slice(0,10)===v;
}
function amount(v:unknown):v is number{return typeof v==="number"&&Number.isSafeInteger(v)&&v>=0&&v<=MAX;}
function kind<T extends string>(v:unknown,list:readonly T[]):v is T{return typeof v==="string"&&list.includes(v as T);}
function object(v:unknown,fields:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...fields].sort().join(","))throw Error("Unexpected planning fields");
 return v as Record<string,unknown>;
}
function ids<T extends {id:string}>(rows:T[]):T[]{
 if(new Set(rows.map(r=>r.id)).size!==rows.length)throw Error("Duplicate record");return rows;
}
export function validateAssets(raw:unknown):Asset[]{
 if(!Array.isArray(raw)||raw.length>500)throw Error("Invalid assets");
 const rows=ids(raw.map(value=>{
  const hasTerms=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"terms");
  const hasLoan=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"loanTerms");
  const hasEvidence=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"valuationEvidence");
  const hasObserved=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"portfolioObservedAt");
  const hasPersonal=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"personalDebt");
  const a=object(value,["id","kind","valuePaise","valuedOn","maturityOn",...(hasTerms?["terms"]:[]),...(hasLoan?["loanTerms"]:[]),...(hasEvidence?["valuationEvidence"]:[]),...(hasObserved?["portfolioObservedAt"]:[]),...(hasPersonal?["personalDebt"]:[])]);
  if(typeof a.id!=="string"||!idPattern.test(a.id)||!kind(a.kind,assetKinds)||!amount(a.valuePaise)||!date(a.valuedOn)||a.valuedOn>localDay()||(a.maturityOn!==null&&(!date(a.maturityOn)||!["Fixed deposit","Recurring deposit","Bonds outside portfolio","PPF"].includes(a.kind))))throw Error("Invalid recorded value");
  const terms=hasTerms?validateTerms(a.terms,a.kind):null;
  let valuationEvidence:Asset["valuationEvidence"];
  if(hasEvidence){const e=object(a.valuationEvidence,["kind","packHash"]);if(!["Physical gold","Physical silver"].includes(a.kind)||terms?.type!=="Metal"||e.kind!=="Signed metal reference"||typeof e.packHash!=="string"||!/^[a-f0-9]{64}$/.test(e.packHash))throw Error("Invalid valuation evidence");valuationEvidence={kind:"Signed metal reference",packHash:e.packHash};}
  let portfolioObservedAt:string|undefined;
  if(hasObserved){if(a.kind!=="Existing stocks & funds (total)"||typeof a.portfolioObservedAt!=="string")throw Error("Invalid portfolio observation");const t=new Date(a.portfolioObservedAt);if(!Number.isFinite(+t)||t.toISOString()!==a.portfolioObservedAt||+t>Date.now()+5000)throw Error("Invalid portfolio observation");portfolioObservedAt=a.portfolioObservedAt;}
  let personalDebt:PersonalDebtTerms|undefined;
  if(hasPersonal){
   const t=object(a.personalDebt,["direction","alias","originalPaise","openedOn","dueOn","disputed"]);
   if(!kind(t.direction,["Lent","Borrowed"] as const)||a.kind!==(t.direction==="Lent"?"Other asset":"Other debt")||typeof t.alias!=="string"||!/^Person [1-9][0-9]{0,3}$/.test(t.alias)||!amount(t.originalPaise)||!t.originalPaise||a.valuePaise>t.originalPaise||!date(t.openedOn)||t.openedOn>a.valuedOn||t.dueOn!==null&&(!date(t.dueOn)||t.dueOn<t.openedOn)||typeof t.disputed!=="boolean"||a.maturityOn!==null||terms||a.loanTerms||hasEvidence||hasObserved)throw Error("Invalid personal debt terms");
   personalDebt={direction:t.direction,alias:t.alias,originalPaise:t.originalPaise,openedOn:t.openedOn,dueOn:t.dueOn as string|null,disputed:t.disputed};
  }
  return {id:a.id,kind:a.kind,valuePaise:a.valuePaise,valuedOn:a.valuedOn,maturityOn:a.maturityOn as string|null,...(personalDebt?{personalDebt}:{}),...(hasTerms?{terms}:{}),...(hasLoan?{loanTerms:validateLoanTerms(a.loanTerms,a.kind,a.valuePaise)}:{}),...(valuationEvidence?{valuationEvidence}:{}),...(portfolioObservedAt?{portfolioObservedAt}:{})};
 }));
 if(rows.filter(a=>a.kind==="Existing stocks & funds (total)").length>1)throw Error("Only one existing portfolio total");
 return rows;
}
export function validateGoals(raw:unknown):Goal[]{
 if(!Array.isArray(raw)||raw.length>100)throw Error("Invalid goals");
 return ids(raw.map(value=>{
  const hasLinks=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"links");
  const hasInflation=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"inflation"),hasPriority=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"priority"),hasBudget=!!value&&typeof value==="object"&&Object.prototype.hasOwnProperty.call(value,"fundingBudget");
  const g=object(value,["id","kind","targetPaise","savedPaise","targetOn",...(hasLinks?["links"]:[]),...(hasInflation?["inflation"]:[]),...(hasPriority?["priority"]:[]),...(hasBudget?["fundingBudget"]:[])]);
  if(typeof g.id!=="string"||!idPattern.test(g.id)||!kind(g.kind,goalKinds)||!amount(g.targetPaise)||g.targetPaise===0||!amount(g.savedPaise)||!date(g.targetOn))throw Error("Invalid goal");
  const links:GoalLink[]=[];
  if(hasLinks){if(!Array.isArray(g.links)||g.links.length>100)throw Error("Invalid goal links");for(const raw of g.links){const link=object(raw,["assetId","shareBps"]);if(typeof link.assetId!=="string"||!idPattern.test(link.assetId)||typeof link.shareBps!=="number"||!Number.isInteger(link.shareBps)||link.shareBps<1||link.shareBps>10000||links.some(x=>x.assetId===link.assetId))throw Error("Invalid goal allocation");links.push({assetId:link.assetId,shareBps:link.shareBps});}}
  let inflation:Goal["inflation"];
  if(hasInflation){const p=object(g.inflation,["baseOn","annualBps"]);if(!date(p.baseOn)||p.baseOn>localDay()||p.baseOn>g.targetOn||typeof p.annualBps!=="number"||!Number.isInteger(p.annualBps)||p.annualBps<0||p.annualBps>2000||g.kind==="Emergency savings")throw Error("Invalid future price assumption");inflation={baseOn:p.baseOn,annualBps:p.annualBps};}
  if(hasPriority&&g.priority!==1&&g.priority!==2&&g.priority!==3)throw Error("Invalid goal priority");
  let fundingBudget:Goal["fundingBudget"];
  if(hasBudget){const b=object(g.fundingBudget,["monthlyPaise","startsOn"]);if(!amount(b.monthlyPaise)||!b.monthlyPaise||!date(b.startsOn)||b.startsOn.slice(8)!=="01"||b.startsOn>localDay()||b.startsOn>g.targetOn)throw Error("Invalid goal funding budget");fundingBudget={monthlyPaise:b.monthlyPaise,startsOn:b.startsOn};}
  const goal:Goal={id:g.id,kind:g.kind,targetPaise:g.targetPaise,savedPaise:g.savedPaise,targetOn:g.targetOn,...(hasLinks?{links}:{}),...(inflation?{inflation}:{}),...(hasPriority?{priority:g.priority as 1|2|3}:{}),...(fundingBudget?{fundingBudget}:{})};
  goalTarget(goal);return goal;
 }));
}
export function wealth(assets:Asset[],balances:{cash:number;online:number;card:number},moneyInTransit=0){
 const byKind:Partial<Record<AssetKind,number>>={};
 for(const a of assets)byKind[a.kind]=(byKind[a.kind]??0)+a.valuePaise;
 const otherDebt=byKind["Other debt"]??0;
 const noncash=assets.filter(a=>a.kind!=="Other debt").reduce((s,a)=>s+a.valuePaise,0);
 return {byKind,noncash,otherDebt,recordedNet:balances.cash+balances.online+balances.card+noncash+moneyInTransit-otherDebt,oldest:assets.map(a=>a.valuedOn).sort()[0]??null};
}
// Price basis is saved, not reset every time a dashboard is opened.
// Use whole months rounded up for a conservative modeled future price.
export function goalTarget(g:Goal){
 if(!g.inflation)return g.targetPaise;
 const p=g.inflation,months=Math.max(0,(Number(g.targetOn.slice(0,4))-Number(p.baseOn.slice(0,4)))*12+Number(g.targetOn.slice(5,7))-Number(p.baseOn.slice(5,7))+(Number(g.targetOn.slice(8))>Number(p.baseOn.slice(8))?1:0));
 if(months>720)throw Error("Goal horizon outside supported range");
 const base=120000n,den=base**BigInt(months),num=BigInt(g.targetPaise)*(base+BigInt(p.annualBps))**BigInt(months);
 const adjusted=(num+den-1n)/den;
 if(adjusted>10000000000000n)throw Error("Goal target exceeds supported precision");
 return Number(adjusted);
}
export function goalPlan(g:Goal,now:string){
 if(!date(now))throw Error("Invalid planning date");
 const months=Math.max(0,(Number(g.targetOn.slice(0,4))-Number(now.slice(0,4)))*12+Number(g.targetOn.slice(5,7))-Number(now.slice(5,7))-(Number(g.targetOn.slice(8))<Number(now.slice(8))?1:0));
 const target=goalTarget(g),remaining=Math.max(0,target-g.savedPaise);
 return {target,remaining,months,monthly:remaining===0?0:months===0?null:Math.ceil(remaining/months),progress:Math.min(1,g.savedPaise/target)};
}
// Hypothetical nominal rates, not an actual bank quote. Equal whole months and
// end-of-month contributions; integer rational arithmetic, round final result only.
export function depositScenario(principal:number,monthly:number,annualBps:number,months:number){
 if(!amount(principal)||!amount(monthly)||!Number.isInteger(annualBps)||annualBps<0||annualBps>3000||!Number.isInteger(months)||months<1||months>480)throw Error("Invalid scenario");
 const base=120000n,rate=base+BigInt(annualBps);
 let numerator=BigInt(principal),denominator=1n;
 for(let i=0;i<months;i++){numerator=numerator*rate+BigInt(monthly)*denominator*base;denominator*=base;}
 const rounded=(numerator+denominator/2n)/denominator;
 if(rounded>BigInt(Number.MAX_SAFE_INTEGER))throw Error("Scenario outside range");
 const contributed=principal+monthly*months;
 return {contributed,projected:Number(rounded),interest:Number(rounded)-contributed};
}

export function validateGoalLinks(goals:Goal[],assets:Asset[]){
 const byId=new Map(assets.map(a=>[a.id,a])),allocated=new Map<string,number>();
 for(const g of goals)for(const link of g.links??[]){
  const a=byId.get(link.assetId);
  if(!a||a.kind==="Other debt"||a.personalDebt)throw Error("Goal link requires a recorded non-receivable asset");
  // Emergency reserves must be liquid money, not property, securities or deposits.
  if(g.kind==="Emergency savings")throw Error("Emergency goal uses separately recorded liquid savings");
  const total=(allocated.get(a.id)??0)+link.shareBps;if(total>10000)throw Error("Asset allocated above 100%");allocated.set(a.id,total);
 }
 return goals;
}
export function linkedGoalValue(g:Goal,assets:Asset[]){
 const byId=new Map(assets.map(a=>[a.id,a]));
 return (g.links??[]).reduce((sum,link)=>sum+Math.floor((byId.get(link.assetId)?.valuePaise??0)*link.shareBps/10000),0);
}
// Never change stored independent earmarks; valuation-driven progress is derived.
export function effectiveGoals(goals:Goal[],assets:Asset[]):Goal[]{
 return goals.map(g=>({...g,savedPaise:g.savedPaise+linkedGoalValue(g,assets)}));
}
