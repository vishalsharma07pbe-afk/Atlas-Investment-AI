import {activeEntries,day,expenseParts,expenseAmount,type Category,type Ledger} from "./ledger";
export const cadences=["Weekly","Monthly","Salary cycle","Annual"] as const;
export const budgetScopes=["All spending","Food","Groceries","Home","Travel","Shopping","Health","Education","Bills","Other","Transport","Fitness","Entertainment","Subscriptions","Insurance","Financial fees","Taxes","Gifts","Donations","Personal care","Family support","Professional","Pets","Utilities"] as const;
type Cadence=typeof cadences[number];
export type BudgetPlan={id:string;scope:"All spending"|"Combined spending"|Exclude<Category,"Review">;cadence:Cadence;startsOn:string;paise:number;nearBps:number;carryUnused:boolean;groupCategories?:Exclude<Category,"Review">[]};
const UUID=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
function validDate(v:unknown):v is string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;const d=new Date(v+"T00:00:00Z");return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v;}
function n(v:unknown,min:number,max:number):v is number{return typeof v==="number"&&Number.isSafeInteger(v)&&v>=min&&v<=max;}
export function validateBudgetPlans(v:unknown):BudgetPlan[]{
 if(!Array.isArray(v)||v.length>100)throw Error("Invalid budget plans");
 const plans=v.map(raw=>{
  const grouped=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"groupCategories");
  if(!raw||typeof raw!=="object"||Array.isArray(raw)||Object.keys(raw).sort().join(",")!==(grouped?"cadence,carryUnused,groupCategories,id,nearBps,paise,scope,startsOn":"cadence,carryUnused,id,nearBps,paise,scope,startsOn"))throw Error("Unexpected budget fields");
  const p=raw as Record<string,unknown>;
  if(typeof p.id!=="string"||!UUID.test(p.id)||p.scope!=="Combined spending"&&!budgetScopes.includes(p.scope as typeof budgetScopes[number])||!cadences.includes(p.cadence as Cadence)||!validDate(p.startsOn)||p.startsOn>day()||!n(p.paise,1,100000000000)||!n(p.nearBps,1,10000)||typeof p.carryUnused!=="boolean")throw Error("Invalid budget plan");
  if(p.cadence==="Monthly"&&p.startsOn.slice(8)!=="01"||p.cadence==="Annual"&&p.startsOn.slice(5)!=="01-01")throw Error("Use the first day of the month or year");
  if(grouped!==(p.scope==="Combined spending")||grouped&&(!Array.isArray(p.groupCategories)||p.groupCategories.length<2||p.groupCategories.length>12||new Set(p.groupCategories).size!==p.groupCategories.length||p.groupCategories.some(c=>!budgetScopes.slice(1).includes(c))))throw Error("Choose distinct expense categories");
  return {id:p.id,scope:p.scope as BudgetPlan["scope"],cadence:p.cadence as Cadence,startsOn:p.startsOn,paise:p.paise,nearBps:p.nearBps,carryUnused:p.carryUnused,...(grouped?{groupCategories:[...(p.groupCategories as Exclude<Category,"Review">[])].sort()}: {})};
 });
 if(new Set(plans.map(p=>p.id)).size!==plans.length||new Set(plans.map(p=>budgetKey(p))).size!==plans.length)throw Error("Duplicate budget plan");
 return plans;
}
export function budgetKey(p:Pick<BudgetPlan,"scope"|"cadence"|"groupCategories">){return p.scope+"/"+p.cadence+"/"+[...(p.groupCategories??[])].sort().join(",");}
export function budgetLabel(p:Pick<BudgetPlan,"scope"|"groupCategories">){return p.scope==="Combined spending"?(p.groupCategories??[]).join(" + "):p.scope;}
const DAY=86400000,ms=(d:string)=>Date.parse(d+"T00:00:00Z");
const iso=(t:number)=>new Date(t).toISOString().slice(0,10);
function monthDate(y:number,m:number,d:number){return iso(Date.UTC(y,m,Math.min(d,new Date(Date.UTC(y,m+1,0)).getUTCDate())));}
export function periodFor(p:BudgetPlan,now:string):{start:string;end:string}|null{
 if(!validDate(now))throw Error("Invalid date");if(now<p.startsOn)return null;
 const y=Number(now.slice(0,4)),m=Number(now.slice(5,7))-1;
 if(p.cadence==="Weekly"){const start=ms(p.startsOn)+Math.floor((ms(now)-ms(p.startsOn))/(7*DAY))*7*DAY;return {start:iso(start),end:iso(start+7*DAY)};}
 if(p.cadence==="Annual")return {start:monthDate(y,0,1),end:monthDate(y+1,0,1)};
 const anchor=p.cadence==="Monthly"?1:Number(p.startsOn.slice(8)),thisMonth=monthDate(y,m,anchor);
 return now<thisMonth?{start:monthDate(y,m-1,anchor),end:thisMonth}:{start:thisMonth,end:monthDate(y,m+1,anchor)};
}
export function budgetStatus(l:Ledger,now:string){
 const entries=activeEntries(l);
 function spending(p:BudgetPlan,start:string,end:string){
  return entries.filter(e=>e.date>=start&&e.date<end&&e.date<=now).reduce((s,e)=>s+(p.scope==="Combined spending"?(p.groupCategories??[]).reduce((n,c)=>n+expenseAmount(e,c),0):expenseAmount(e,p.scope==="All spending"?undefined:p.scope)),0);
 }
 return l.budgetPlans.flatMap(p=>{
  const current=periodFor(p,now);if(!current)return [];
  const prior=periodFor(p,iso(ms(current.start)-DAY));
  // One preceding period only; no infinite accumulation or unrecorded cash.
  const incomplete=(start:string,end:string)=>entries.some(e=>e.date>=start&&e.date<end&&e.date<=now&&(e.kind==="Unclassified debit"||e.kind==="Unclassified credit"||p.scope!=="All spending"&&expenseParts(e).some(part=>part.category==="Review")));
  const rolloverWithheld=!!(p.carryUnused&&prior&&incomplete(prior.start,prior.end));
  const rollover=p.carryUnused&&prior&&!rolloverWithheld&&entries.some(e=>e.date>=prior.start&&e.date<prior.end&&expenseParts(e).length>0)?Math.max(0,p.paise-Math.max(0,spending(p,prior.start,prior.end))):0;
  const limit=p.paise+rollover,spent=spending(p,current.start,current.end),duration=(ms(current.end)-ms(current.start))/DAY,elapsed=(ms(now)-ms(current.start))/DAY+1;
  const unresolved=incomplete(current.start,current.end);
  const projected=!unresolved&&elapsed>=Math.min(7,Math.ceil(duration/2))&&spent>=0?Math.ceil(spent*duration/elapsed):null;
  return [{...p,...current,rollover,rolloverWithheld,limit,spent,remaining:limit-spent,projected,unresolved,status:spent>limit?"Over limit":BigInt(spent)*10000n>=BigInt(limit)*BigInt(p.nearBps)?"Near limit":"On track"}];
 });
}
