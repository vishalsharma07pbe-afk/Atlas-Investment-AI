// Evidence-limited health indicators; no composite credit/financial health score.
import {activeEntries,expenseParts,postings,summarize,type Ledger} from "./ledger";
import {integratedPlan} from "./integratedPlan";
import {openDisputes} from "./disputes";
import {sharedExpenseOverview} from "./sharedExpenses";
import {budgetStatus} from "./budgetPlans";
import {forecast,latestChecks} from "./operations";
import {cardOverview} from "./wallets";
import {protectionOverview} from "./protection";
import {effectiveGoals,goalPlan} from "./planning";
import {taxReceiptReview} from "./taxPreparation";
import {evidenceGate} from "./knowledgeGate";
import {sourceKeys,taxPeriods} from "./knowledge";
export type HealthAction={code:string;priority:1|2|3;label:string;reason:string;target:string;amount?:number};
const dateShift=(d:string,n:number)=>new Date(Date.parse(d+"T00:00:00Z")+n*86400000).toISOString().slice(0,10);
export function observedWindow(l:Ledger,start:string,end:string){
 const rows=activeEntries(l).filter(e=>e.date>=start&&e.date<=end&&!e.kind.startsWith("Opening"));
 let income=0,spent=0,invested=0,redeemed=0,principal=0,borrowed=0,cashFlow=0,unresolved=0;
 for(const e of rows){
 if(e.kind==="Income")income+=e.paise;
 spent+=expenseParts(e).reduce((n,p)=>n+p.paise,0);
 if(e.kind==="Investment")invested+=e.paise;
 if(e.kind==="Investment redemption")redeemed+=e.paise;
 if(e.kind==="Loan disbursement")borrowed+=e.paise;
 if(e.kind==="Debt payment")principal+=e.capitalActivity?.principalPaise??e.paise;
 if(e.kind==="Unclassified debit"||e.kind==="Unclassified credit")unresolved++;
 cashFlow+=postings(e).filter(([a])=>a==="cash"||a==="online").reduce((n,[,p])=>n+p,0);
 }
 return {start,end,records:rows.length,observedDays:new Set(rows.map(e=>e.date)).size,income,spent,invested,redeemed,principal,borrowed,cashFlow,unresolved};
}
export function spendingComparison(l:Ledger,now:string,days:number){
 if(![7,30,90,365].includes(days))throw Error("Unsupported comparison");
 const current=observedWindow(l,dateShift(now,1-days),now),prior=observedWindow(l,dateShift(now,1-2*days),dateShift(now,-days));
 return {current,prior,change:current.records&&prior.records&&!current.unresolved&&!prior.unresolved?current.spent-prior.spent:null};
}
export function financialHealth(l:Ledger,now:string){
 const p=integratedPlan(l,now),s=summarize(l,now.slice(0,7)),f=forecast(l,now,30),checks=latestChecks(l),loans=protectionOverview(l,now),cards=cardOverview(l,now),actions:HealthAction[]=[];
 const add=(a:HealthAction)=>actions.push(a);
 const prior=Array.from({length:3},(_,i)=>{const d=new Date(Date.UTC(Number(now.slice(0,4)),Number(now.slice(5,7))-2-i,1)),start=d.toISOString().slice(0,10),end=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).toISOString().slice(0,10);return observedWindow(l,start,end);});
 const observed=prior.every(m=>m.records>0&&m.income>0&&m.spent>0&&!m.unresolved);
 const incomeFloor=observed?Math.min(...prior.map(m=>m.income)):null,incomeAverage=observed?Math.floor(prior.reduce((n,m)=>n+m.income,0)/3):null;
 const savingsRate=incomeAverage!==null&&p.monthly!==null?Math.floor(p.monthly*10000/incomeAverage):null;
 if(p.liquidity.stale||p.liquidity.inconsistent)add({code:"holds",priority:1,label:"Review restricted cash",reason:"Recorded holds need a current consistent wallet observation.",target:"pf-money"});
 if(!p.earmarksCovered)add({code:"earmarks",priority:1,label:"Review overallocated goal cash",reason:"Recorded independent goal earmarks exceed liquid cash.",target:"pf-wealth"});
 if(openDisputes(l,now).length)add({code:"disputes",priority:1,label:"Review disputed payments",reason:"Actual postings remain recorded; unresolved disputes block checked planning capacity.",target:"pf-capture"});
 if(!p.checked||p.unsettled)add({code:"coverage",priority:1,label:"Reconcile recorded finances",reason:"Balance checks, unknown movements, pending payments and classification must be resolved before estimating capacity.",target:"pf-intelligence"});
 const shared=sharedExpenseOverview(l,now).filter(r=>!r.closed&&(r.overdue||r.needsReview||r.remaining>0&&r.dueOn===now));
 if(shared.length)add({code:"shared",priority:shared.some(r=>r.needsReview)?1:2,label:"Review expected reimbursements",reason:shared.length+" shared expense allocations need review. Unreceived amounts are not available cash.",target:"pf-intelligence"});
 if(f.overdue.length)add({code:"overdue",priority:1,label:"Review overdue commitments",reason:"Unsettled expected payments or receipts are excluded from the forward scenario.",target:"pf-intelligence"});
 if(f.minimum<0)add({code:"shortfall",priority:1,label:"Recorded cash-flow shortfall",reason:"The expected 30-day scenario reaches a negative balance.",target:"pf-intelligence",amount:-f.minimum});
 if(p.reserve===null)add({code:"reserve-missing",priority:2,label:"Set an emergency reserve target",reason:"No user-confirmed emergency target is recorded.",target:"pf-wealth"});
 else if(p.checked&&!p.unsettled&&p.liquid<p.reserve)add({code:"reserve-gap",priority:1,label:"Build recorded emergency reserves",reason:"Checked liquid balances are below the recorded reserve target.",target:"pf-wealth",amount:p.reserve-p.liquid});
 const over=budgetStatus(l,now).filter(b=>b.remaining<0);
 if(over.length)add({code:"budgets",priority:2,label:"Review exceeded spending limits",reason:over.length+" recurring limits exceeded; overlapping budgets cannot be summed.",target:"pf-money"});
 if(cards.some(c=>c.statement&&(c.statementRemaining===null||c.statementRemaining>0)&&c.statement.dueOn<=dateShift(now,7)))add({code:"card",priority:1,label:"Review upcoming or overdue card statement",reason:"Recorded card settlement or statement coverage requires review.",target:"pf-money"});
 if(loans.debt>0||p.cardDebt>0)add({code:"debt",priority:2,label:"Compare repayment and interest costs",reason:"Outstanding recorded liabilities constrain investable cash; verify terms and minimums.",target:"pf-protection"});
 if(!loans.policies.length)add({code:"protection",priority:2,label:"Review protection needs",reason:"No insurance records; coverage adequacy is unknown.",target:"pf-protection"});
 const goals=effectiveGoals(l.goals,l.assets).map(g=>goalPlan(g,now));
 if(goals.some(g=>g.remaining>0&&g.monthly===null)||p.goalFunding&&!p.goalFunding.feasible)add({code:"goals",priority:2,label:"Rework competing goal funding",reason:"Recorded deadlines or shared contribution capacity require review.",target:"pf-wealth"});
 if(p.stale.length)add({code:"valuation",priority:2,label:"Refresh dated asset observations",reason:p.stale.length+" recorded assets have values older than 30 days.",target:"pf-wealth"});
 const largest=p.allocation[0],concentration=largest&&p.total>0?Math.round(largest.value/p.total*10000):null;
 if(concentration!==null&&concentration>=6000&&largest.name!=="Cash & online")add({code:"concentration",priority:3,label:"Review recorded asset-class concentration",reason:"One recorded asset class represents at least 60% of positive recorded assets; not security-level diversification.",target:"pf-wealth"});
 if(!evidenceGate(l,sourceKeys,now).allowed)add({code:"rules",priority:2,label:"Refresh reviewed public rules",reason:evidenceGate(l,sourceKeys,now).reason,target:"pf-guidance"});
 const taxPeriod=now<"2026-04-01"?taxPeriods[0]:taxPeriods[1],tax=taxReceiptReview(l,taxPeriod);
 if(tax.count&&!l.taxFacts.some(t=>t.period===taxPeriod&&t.confirmed))add({code:"tax",priority:3,label:"Prepare verified tax totals",reason:"Recorded receipts do not determine taxable income; independently confirm annual facts.",target:"pf-guidance"});
 return {actions:actions.sort((a,b)=>a.priority-b.priority||a.code.localeCompare(b.code)),incomeFloor,incomeAverage,savingsRate,monthly:p.monthly,cashBoundary:p.cashBoundary,checked:p.checked,unsettled:p.unsettled,observed,checkedWallets:checks.filter(c=>c.date===now&&c.difference===0).length,concentration,largest:largest?.name??null,loanDebt:loans.debt,cardDebt:p.cardDebt,unclassified:s.unclassifiedCount,comparison:spendingComparison(l,now,30)};
}
