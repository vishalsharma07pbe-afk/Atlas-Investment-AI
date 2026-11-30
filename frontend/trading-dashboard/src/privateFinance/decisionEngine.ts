// Hypothetical constrained comparison, never a qualified product recommendation.
// Input assumptions must be explicitly supplied, not sourced from private prompts.
import {integratedPlan} from "./integratedPlan";
import {effectiveGoals,goalPlan} from "./planning";
import type {Ledger} from "./ledger";
export const scenarioKinds=["Cash reserve","Fixed income","Diversified equity","Gold","Property","Retirement savings"] as const;
export type ScenarioKind=typeof scenarioKinds[number];
export type Alternative={kind:ScenarioKind;eligible:boolean;lockMonths:number;maxAllocation:number;annualNetBps:number;adverseTotalBps:number;exitCostBps:number};
export type Constraints={capital:number;months:number;liquidRequired:number;maxLoss:number;inflationBps:number};
const MAX=100000000000;
function int(n:number,min:number,max:number){if(!Number.isSafeInteger(n)||n<min||n>max)throw Error("Unsupported scenario");return n;}
function safe(v:bigint){if(v<0n||v>BigInt(Number.MAX_SAFE_INTEGER))throw Error("Scenario exceeds precision");return Number(v);}
const mul=(a:number,b:number,d=10000)=>safe(BigInt(a)*BigInt(b)/BigInt(d));
function growth(p:number,annual:number,months:number){
 const base=120000n,b=base+BigInt(annual);
 return safe(BigInt(p)*b**BigInt(months)/base**BigInt(months));
}
function check(a:Alternative,c:Constraints){
 if(!scenarioKinds.includes(a.kind)||typeof a.eligible!=="boolean")throw Error("Invalid asset class");
 int(a.lockMonths,0,600);int(a.maxAllocation,0,c.capital);int(a.annualNetBps,-10000,3000);int(a.adverseTotalBps,-10000,0);int(a.exitCostBps,0,10000);
 if(a.kind==="Cash reserve"&&(a.lockMonths!==0||a.exitCostBps!==0))throw Error("Cash scenario must be liquid");
}
export function compareAllocations(c:Constraints,alternatives:Alternative[]){
 int(c.capital,1,MAX);int(c.months,1,480);int(c.liquidRequired,0,c.capital);int(c.maxLoss,0,c.capital);int(c.inflationBps,0,2000);
 if(alternatives.length<1||alternatives.length>4||new Set(alternatives.map(x=>x.kind)).size!==alternatives.length)throw Error("Choose one to four different alternatives");
 alternatives.forEach(a=>check(a,c));
 const options=alternatives.filter(a=>a.eligible&&a.lockMonths<=c.months&&a.maxAllocation>0);
 const prepared=options.map(a=>{
  // Factor computed once per alternative using integer arithmetic.
  const scale=1000000000,nominal=mul(growth(scale,a.annualNetBps,c.months),10000-a.exitCostBps);
  const adverse=mul(mul(scale,10000+a.adverseTotalBps),10000-a.exitCostBps);
  const lossFactor=scale-adverse;
  return {...a,scale,nominal,adverse,lossFactor};
 });
 type Row={allocations:{kind:ScenarioKind;paise:number}[];projected:number;real:number;adverse:number;loss:number;liquid:number};
 const rows:Row[]=[];let examined=0;
 function evaluate(weights:number[]){
  examined++;
  let assigned=0,liquid=0,projected=0,adverse=0;
  const allocations=prepared.map((a,i)=>{
   const paise=i===prepared.length-1?c.capital-assigned:mul(c.capital,weights[i],20);
   assigned+=paise;
   if(a.lockMonths===0)liquid+=mul(paise,a.adverse,a.scale); // liquid under entered adverse assumptions, after exit costs
   projected+=mul(paise,a.nominal,a.scale);adverse+=mul(paise,a.adverse,a.scale);
   return {kind:a.kind,paise};
  });
  if(allocations.some((a,i)=>a.paise>prepared[i].maxAllocation)||liquid<c.liquidRequired)return;
  const loss=Math.max(0,c.capital-adverse);
  if(loss>c.maxLoss)return;
  const inflation=growth(1000000000,c.inflationBps,c.months);
  const real=mul(projected,1000000000,inflation);
  rows.push({allocations:allocations.filter(a=>a.paise>0),projected,real,adverse,loss,liquid});
 }
 function enumerate(i:number,remaining:number,weights:number[]){
  if(i===prepared.length-1){evaluate([...weights,remaining]);return;}
  for(let w=0;w<=remaining;w++)enumerate(i+1,remaining-w,[...weights,w]);
 }
 if(prepared.length)enumerate(0,20,[]);
 const byReturn=[...rows].sort((a,b)=>b.real-a.real||a.loss-b.loss||b.liquid-a.liquid);
 const byRisk=[...rows].sort((a,b)=>a.loss-b.loss||b.liquid-a.liquid||b.real-a.real);
 const byLiquidity=[...rows].sort((a,b)=>b.liquid-a.liquid||a.loss-b.loss||b.real-a.real);
 const picks=[{label:"Higher modeled real value",row:byReturn[0]},{label:"Lower modeled loss",row:byRisk[0]},{label:"More modeled liquid money",row:byLiquidity[0]}].filter((p,i,a)=>p.row&&a.findIndex(x=>x.row===p.row)===i);
 return {examined,feasible:rows.length,excluded:alternatives.filter(a=>!options.includes(a)).map(a=>a.kind),choices:picks};
}
export function goalAlternatives(l:Ledger,now:string,stressBps:number){
 int(stressBps,0,10000);
 const p=integratedPlan(l,now),g=effectiveGoals(l.goals,l.assets);
 const monthly=p.monthly,stress=monthly===null?null:mul(monthly,10000-stressBps);
 // Individual goal what-ifs are not simultaneous funding commitments.
 return {monthly,stress,rows:g.map(x=>{
  const plan=goalPlan(x,now);
  return {id:x.id,kind:x.kind,remaining:plan.remaining,months:plan.months,required:plan.monthly,
   stressedGap:stress===null?null:Math.max(0,plan.remaining-stress*plan.months),
   extraMonths:stress===null||stress===0?null:Math.max(0,Math.ceil(plan.remaining/stress)-plan.months)};
 })};
}
