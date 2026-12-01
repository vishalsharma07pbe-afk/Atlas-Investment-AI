// Local notification inbox. Acknowledgement does not resolve a financial issue.
// Only predefined codes, locally generated IDs and numeric revisions persist.
import {activeEntries,expenseParts,pendingTransferEntries,summarize,type Ledger} from "./ledger";
import {journeyReminders} from "./journeyEngine";
import {goalFundingBudgets} from "./goalEarmarks";
import {openDisputes} from "./disputes";
import {sharedExpenseOverview} from "./sharedExpenses";
import {budgetStatus,budgetLabel} from "./budgetPlans";
import {candidatePairs,transferCandidates,forecast,latestChecks} from "./operations";
import {financialCalendar,spendingInsights} from "./financialInsights";
import {sourceKeys} from "./knowledge";
import {evidenceGate} from "./knowledgeGate";
export type ReviewStamp={key:string;revision:string};
export type LocalAlert=ReviewStamp&{label:string;detail:string;target:string;priority:number;date:string};
const uid="[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}";
const datePattern="20\\d\\d-\\d\\d-\\d\\d",monthPattern="20\\d\\d-\\d\\d";
const keyPattern=new RegExp("^(?:(?:category|pending|unusual|transit|nature|dispute|shared):"+uid+"|(?:duplicate|transfer):"+uid+":"+uid+"|balance:(?:Cash|Online|Card debt)|budget:"+monthPattern+":(?:Food|Groceries|Home|Travel|Shopping|Health|Education|Bills|Other|Transport|Fitness|Entertainment|Subscriptions|Insurance|Financial fees|Taxes|Gifts|Donations|Personal care|Family support|Professional|Pets|Utilities)|recurring:"+uid+":"+datePattern+"|calendar:(?:commitment/"+uid+"/"+datePattern+"|(?:card|loan|personal)/"+uid+"/"+datePattern+"|(?:overdue|asset|policy|loan|goal|journey)/"+uid+")|goalbudget:"+uid+":"+monthPattern+"|cashflow:"+monthPattern+"|evidence:review)$");
const revisionPattern=/^[0-9:.\-]{1,80}$/;
export function validateReviewStamps(v:unknown):ReviewStamp[]{
 if(!Array.isArray(v)||v.length>2000)throw Error("Invalid notification history");
 const stamps=v.map(raw=>{
  if(!raw||typeof raw!=="object"||Array.isArray(raw)||Object.keys(raw).sort().join(",")!=="key,revision")throw Error("Unexpected notification fields");
  const s=raw as Record<string,unknown>;
  if(typeof s.key!=="string"||!keyPattern.test(s.key)||typeof s.revision!=="string"||!revisionPattern.test(s.revision))throw Error("Invalid notification stamp");
  return {key:s.key,revision:s.revision};
 });
 if(new Set(stamps.map(s=>s.key)).size!==stamps.length)throw Error("Duplicate notification stamp");
 return stamps;
}
export function localAlerts(l:Ledger,now:string){
 const rows:LocalAlert[]=[],month=now.slice(0,7),s=summarize(l,month);
 function push(key:string,revision:string,label:string,detail:string,target:string,priority:number,date=now){
  rows.push({key,revision,label,detail,target,priority,date});
 }
 for(const e of activeEntries(l))if(e.kind==="Unclassified debit"||e.kind==="Unclassified credit")push("nature:"+e.id,e.date+":"+e.paise,"Money movement needs classification",e.date,"pf-money",2,e.date);
 for(const e of activeEntries(l))if(expenseParts(e).some(p=>p.category==="Review"))push("category:"+e.id,e.date+":"+e.paise,"Payment needs a category",e.date,"pf-money",2,e.date);
 for(const d of openDisputes(l,now))push("dispute:"+d.entry.id,d.event.date+":"+d.revision,"Disputed payment needs review",d.entry.date,"pf-capture",1,d.openedOn);
 for(const r of sharedExpenseOverview(l,now)){
 if(r.closed||!r.needsReview&&!r.overdue&&!(r.remaining>0&&r.dueOn!==null&&r.dueOn===now))continue;
 const severity=r.needsReview?3:r.overdue?2:1;
 push("shared:"+r.id,[severity,r.expectedPaise,r.received,r.refund,r.remaining,r.dueOn??"0"].join(":"),r.needsReview?"Shared expense allocation needs review":r.overdue?"Expected reimbursement overdue":"Expected reimbursement due today","Expected only · not available cash","pf-intelligence",r.needsReview?1:2,r.dueOn??r.date);
 }
 for(const c of l.captures.filter(c=>c.status==="Pending"))push("pending:"+c.event.id,c.event.date+":"+c.event.paise,"Pending payment to check",c.event.date,"pf-capture",2,c.event.date);
 for(const [a,b] of candidatePairs(l,40))push("duplicate:"+[a.id,b.id].sort().join(":"),a.date+":"+a.paise,"Possible duplicate payment",a.date,"pf-intelligence",2,a.date);
 for(const [a,b] of transferCandidates(l,40))push("transfer:"+a.id+":"+b.id,a.date+":"+a.paise,"Possible self-transfer",a.date,"pf-intelligence",2,a.date);
 for(const e of pendingTransferEntries(l))push("transit:"+e.id,e.date+":"+e.paise,"Money in transit needs confirmation",e.date,"pf-intelligence",1,e.date);
 for(const c of latestChecks(l))if(c.difference!==null&&c.difference!==0)push("balance:"+c.wallet,c.date+":"+c.difference,"Balance needs matching",c.wallet,"pf-intelligence",1,c.date!);
 for(const b of s.budgets)if(b.status!=="On track")push("budget:"+month+":"+b.category,(b.status==="Over limit"?"2":"1")+":"+b.paise,b.category+" spending limit",b.status,"pf-money",b.status==="Over limit"?1:3);
 for(const b of budgetStatus(l,now)){const status=b.status==="Over limit"?2:b.status==="Near limit"?1:b.projected!==null&&b.projected>b.limit?3:0;if(status)push("recurring:"+b.id+":"+b.start,status+":"+b.limit,budgetLabel(b)+" spending limit",status===3?"May exceed limit":b.status,"pf-money",status===2?1:3);}
 for(const b of goalFundingBudgets(l,now))if(Number(now.slice(8))>=25&&b.remaining>0)push("goalbudget:"+b.id+":"+b.month,b.target+":"+b.funded,"Review monthly goal funding",b.kind+" · remaining target","pf-wealth",3);
 for(const c of financialCalendar(l,now,7).filter(c=>c.type!=="Journey review"))push("calendar:"+c.key,c.date+":"+(c.date<now?2:c.date===now?1:0)+":"+(c.amount??-1),c.label,c.date+" · "+(c.date<now?"Overdue review":c.type),c.target,c.date<=now?1:3,c.date);
 for(const j of journeyReminders(l,now,7))push("calendar:journey/"+j.id,j.date+":"+(j.date<now?2:j.date===now?1:0)+":"+j.revision,j.title,j.date+" · "+(j.date<now?"Overdue review":"Personal review reminder"),"pf-journeys",j.date<=now?1:3,j.date);
 for(const e of spendingInsights(l,now).unusual)push("unusual:"+e.id,e.date+":"+e.paise+":"+e.typical,"Unusual recorded spending",e.category+" · "+e.date,"pf-calendar",2,e.date);
 const f=forecast(l,now,30);
 if(f.rows.length&&f.minimum<0)push("cashflow:"+month,String(f.minimum),"Upcoming money may fall short","30-day recorded scenario","pf-intelligence",1);
 if(!evidenceGate(l,sourceKeys,now).allowed)push("evidence:review",(l.operations.evidenceState?.retrievedOn??"1")+":"+(l.operations.evidenceState?.changedSources.length??0),"Official guidance needs review",evidenceGate(l,sourceKeys,now).reason,"pf-guidance",3);
 const unique=new Map(rows.map(a=>[a.key,a]));
 return [...unique.values()].sort((a,b)=>a.priority-b.priority||a.date.localeCompare(b.date)||a.key.localeCompare(b.key)).slice(0,500);
}
export function unreadFromAlerts(l:Ledger,alerts:readonly LocalAlert[]){const seen=new Map(l.notificationReviews.map(s=>[s.key,s.revision]));return alerts.filter(a=>seen.get(a.key)!==a.revision);}
export function unreadAlerts(l:Ledger,now:string){return unreadFromAlerts(l,localAlerts(l,now));}
export function acknowledgeAlerts(l:Ledger,now:string,keys:string[]){
 const alerts=localAlerts(l,now),requested=new Set(keys),current=new Map(l.notificationReviews.map(s=>[s.key,s.revision]));
 for(const a of alerts)if(requested.has(a.key)){current.delete(a.key);current.set(a.key,a.revision);}
 return validateReviewStamps([...current].slice(-2000).map(([key,revision])=>({key,revision})));
}
