import {activeEntries,categories,expenseParts,summarize,type Ledger,type Category} from "./ledger";
import {activitySeries} from "./activitySeries";
import {journeyReminders} from "./journeyEngine";
import {upcoming} from "./operations";
import {commitmentProgress} from "./commitmentSettlement";
import {effectiveGoals,goalPlan} from "./planning";
import {protectionOverview} from "./protection";
import {cardOverview} from "./wallets";
export type CalendarRow={key:string;date:string;label:string;amount:number|null;type:"Expected income"|"Expected payment"|"Maturity"|"Insurance"|"Loan"|"Goal"|"Card statement"|"Journey review";target:string};
export function financialCalendar(l:Ledger,now:string,horizon=30){
 const end=new Date(Date.parse(now+"T00:00:00Z")+horizon*86400000).toISOString().slice(0,10);
 const rows:CalendarRow[]=upcoming(l,now,horizon).map(x=>({key:"commitment/"+x.id+"/"+x.date,date:x.date,label:x.kind,amount:x.paise,type:x.inflow?"Expected income":"Expected payment",target:"pf-intelligence"}));
 for(const p of commitmentProgress(l,now).filter(p=>p.dueOn<now)){const c=p.commitment;rows.push({key:"overdue/"+c.id,date:p.dueOn,label:c.kind,amount:p.remaining,type:c.kind==="Salary"||c.kind==="Other income"?"Expected income":"Expected payment",target:"pf-intelligence"});}
 for(const a of l.assets)if(a.maturityOn&&a.maturityOn<=end)rows.push({key:"asset/"+a.id,date:a.maturityOn,label:a.kind,amount:null,type:"Maturity",target:"pf-wealth"});
 const p=protectionOverview(l,now);
 for(const a of p.policies)if(a.renewalOn<=end)rows.push({key:"policy/"+a.id,date:a.renewalOn,label:a.kind,amount:a.premium,type:"Insurance",target:"pf-protection"});
 for(const a of l.assets.filter(a=>a.personalDebt&&a.valuePaise>0&&a.personalDebt.dueOn&&a.personalDebt.dueOn<=end)){
  const t=a.personalDebt!;rows.push({key:"personal/"+a.id+"/"+t.dueOn,date:t.dueOn!,label:t.direction==="Lent"?"Personal receivable reminder":"Personal debt repayment",amount:a.valuePaise,type:t.direction==="Lent"?"Expected income":"Loan",target:"pf-protection"});
 }
 for(const a of p.loans){
  if(a.schedule){
   if(!a.schedule.reconciled){if(a.terms&&a.terms.nextDue<=end)rows.push({key:"loan/"+a.id,date:a.terms.nextDue,label:"Loan schedule needs reconciliation",amount:null,type:"Loan",target:"pf-protection"});continue;}
   for(const due of a.schedule.rows.filter(r=>r.date<=end&&(r.unpaidPaise??0)>0))rows.push({key:"loan/"+a.id+"/"+due.date,date:due.date,label:(a.terms?.kind??"Recorded")+" loan · modeled installment",amount:due.unpaidPaise,type:"Loan",target:"pf-protection"});
  }else if(a.terms&&a.terms.nextDue<=end)rows.push({key:"loan/"+a.id,date:a.terms.nextDue,label:a.terms.kind+" loan",amount:a.scenario?.emi??null,type:"Loan",target:"pf-protection"});
 }
 for(const c of cardOverview(l,now))if(c.statement&&c.statement.dueOn<=end&&(c.statementRemaining===null||c.statementRemaining>0))rows.push({key:"card/"+c.id+"/"+c.statement.asOf,date:c.statement.dueOn,label:c.statementRemaining===null?"Card statement needs reconciliation":"Card statement payment",amount:c.statementRemaining,type:"Card statement",target:"pf-money"});
 for(const goal of effectiveGoals(l.goals,l.assets))if(goal.targetOn<=end&&goalPlan(goal,now).remaining>0)rows.push({key:"goal/"+goal.id,date:goal.targetOn,label:goal.kind,amount:goalPlan(goal,now).remaining,type:"Goal",target:"pf-wealth"});
 for(const j of journeyReminders(l,now,horizon))rows.push({key:"journey/"+j.id,date:j.date,label:j.title,amount:null,type:"Journey review",target:"pf-journeys"});
 return rows.sort((a,b)=>a.date.localeCompare(b.date)||a.key.localeCompare(b.key));
}
function earlierMonths(now:string,n:number){return Array.from({length:n},(_,i)=>new Date(Date.UTC(Number(now.slice(0,4)),Number(now.slice(5,7))-2-i,1)).toISOString().slice(0,7));}
function median(a:number[]){const s=[...a].sort((x,y)=>x-y),m=Math.floor(s.length/2);return s.length%2?s[m]:Math.round((s[m-1]+s[m])/2);}
export function spendingInsights(l:Ledger,now:string){
 const month=now.slice(0,7),records=activeEntries(l),prior=earlierMonths(now,3),history=prior.map(m=>summarize(l,m));
 const eligible=!records.some(e=>e.kind==="Unclassified debit"||e.kind==="Unclassified credit")&&prior.every(m=>records.some(e=>expenseParts(e).some(p=>p.paise>0)&&e.date.startsWith(m+"-"))&&!records.some(e=>expenseParts(e).some(p=>p.category==="Review")&&e.date.startsWith(m+"-")));
 const suggestions:{category:Category;paise:number}[]=eligible?categories.filter(c=>c!=="Review"&&!l.budgets.some(b=>b.category===c&&b.month===month)).flatMap(category=>{
  const values=history.map(s=>s.spending[category]);if(values.some(x=>x<=0))return [];
  return [{category,paise:median(values)}];
 }):[];
 const unusual=records.filter(e=>e.kind==="Expense"&&!e.expenseSplit&&e.category!=="Review"&&e.date.startsWith(month+"-")&&e.date<=now).flatMap(e=>{
  const from=new Date(Date.parse(e.date+"T00:00:00Z")-90*86400000).toISOString().slice(0,10);
  const prior=records.filter(x=>x.kind==="Expense"&&!x.expenseSplit&&x.category===e.category&&x.method===e.method&&x.date>=from&&x.date<e.date);
  if(prior.length<6||new Set(prior.map(x=>x.date)).size<6)return [];
  const typical=median(prior.map(x=>x.paise));
  return e.paise>=2*typical&&e.paise-typical>=50000?[{id:e.id,date:e.date,category:e.category,paise:e.paise,typical,count:prior.length}]:[];
 }).sort((a,b)=>b.paise-b.typical-(a.paise-a.typical)).slice(0,10);
 return {suggestions,unusual,eligible};
}
export function annualActivity(l:Ledger,year:number){
 if(!Number.isInteger(year)||year<2000||year>2099)throw Error("Invalid year");
 const months=activitySeries(l,Array.from({length:12},(_,i)=>year+"-"+String(i+1).padStart(2,"0")));
 return {months,observed:months.filter(m=>m.activity>0).length,income:months.reduce((n,m)=>n+m.income,0),expenses:months.reduce((n,m)=>n+m.expenses,0),invested:months.reduce((n,m)=>n+m.invested,0)};
}
