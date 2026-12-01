import {summarize,type Ledger} from "./ledger";
import {liquidAvailability} from "./wallets";
import {walletCoverage} from "./walletCoverage";
import {hasUnresolvedFinancialReview} from "./financialReviewGate";
import {forecast} from "./operations";
import {monthSeries,protection} from "./reports";
import {sharedGoalPlan} from "./assetTerms";
import {effectiveGoals,goalPlan,linkedGoalValue} from "./planning";
const days=(a:string,b:string)=>Math.round((Date.parse(b+"T00:00:00Z")-Date.parse(a+"T00:00:00Z"))/86400000);
export function integratedPlan(l:Ledger,now:string){
 const s=summarize(l,now.slice(0,7)),f=forecast(l,now,30),p=protection(l,now);
 const months=monthSeries(l,now.slice(0,7),4).slice(0,3).map(m=>{
  const x=summarize(l,m.month);return {...m,debt:x.debt,surplus:x.income-x.expenses-x.invested-x.debt};
 });
 // Recorded scenarios only. Three observed months and balance checks are
 // prerequisites, not proof of complete income or spending.
 const coverage=walletCoverage(l,now),checked=coverage.checked;
 const unsettled=hasUnresolvedFinancialReview(l,now);
 const observed=months.every(m=>m.activity>0&&m.income>0&&m.expenses>0);
 const monthly=observed&&checked&&!unsettled?Math.max(0,Math.min(...months.map(m=>Math.min(m.surplus,m.cashFlow-summarize(l,m.month).borrowed-summarize(l,m.month).redeemed-summarize(l,m.month).recovered)))):null;
 const liquidity=liquidAvailability(l,now),liquid=liquidity.available, earmarked=l.goals.reduce((a,g)=>a+g.savedPaise,0);
 const linked=effectiveGoals(l.goals,l.assets),linkedValue=l.goals.reduce((n,g)=>n+linkedGoalValue(g,l.assets),0);
 const goalFunding=monthly===null?null:sharedGoalPlan(linked,now,monthly,Math.max(0,liquid)+linkedValue);
 const required=linked.map(g=>goalPlan(g,now)).filter(g=>g.remaining>0);
 // New discretionary monthly commitments must not spend the same surplus
 // needed to achieve existing goals. Unknown or infeasible goals block it.
 const uncommittedMonthly=monthly===null||!goalFunding||goalFunding.required===null||goalFunding.overAllocated?null:Math.max(0,monthly-goalFunding.required);
 const reserveGoal=l.goals.filter(g=>g.kind==="Emergency savings").reduce((n,g)=>n+g.targetPaise,0);
 // A conservative cash boundary, not investment advice: withhold without
 // checked balances, expense history, an explicit reserve target and review.
 const reserve=reserveGoal>0?Math.max(reserveGoal,p.monthlyEssential??0):null;
 const nonEmergencyEarmarks=l.goals.filter(g=>g.kind!=="Emergency savings").reduce((a,g)=>a+g.savedPaise,0);
 const earmarksCovered=earmarked<=Math.max(0,liquid);
 const cashBoundary=checked&&earmarksCovered&&!unsettled&&!l.assets.some(a=>a.kind==="Other debt"&&a.valuePaise>0)&&observed&&reserve!==null&&f.overdue.length===0&&liquid>=0?Math.max(0,liquid-reserve-nonEmergencyEarmarks-f.outflow-Math.max(0,-s.balances.card)):null;
 const maturities=l.assets.filter(a=>a.maturityOn!==null).map(a=>({id:a.id,kind:a.kind,date:a.maturityOn!,days:days(now,a.maturityOn!),value:a.valuePaise})).sort((a,b)=>a.date.localeCompare(b.date));
 const stale=l.assets.filter(a=>days(a.valuedOn,now)>30);
 const allocation=[{name:"Cash & online",value:Math.max(0,s.balances.cash)+Math.max(0,s.balances.online)},{name:"Money in transit",value:s.moneyInTransit},...Array.from(new Set(l.assets.filter(a=>a.kind!=="Other debt").map(a=>a.kind))).map(kind=>({name:kind,value:l.assets.filter(a=>a.kind===kind).reduce((a,b)=>a+b.valuePaise,0)}))].filter(a=>a.value>0).sort((a,b)=>b.value-a.value);
 const total=allocation.reduce((a,b)=>a+b.value,0);
 return {monthly,uncommittedMonthly,months,checked,coverage,liquidity,earmarksCovered,unsettled,observed,liquid,earmarked,goalFunding,goalCount:required.length,reserve,cashBoundary,maturities,stale,allocation,total,cardDebt:Math.max(0,-s.balances.card)};
}
