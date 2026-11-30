import {activeEntries,categories,postings,summarize,type Ledger} from "./ledger";
import {doctor,forecast,latestChecks,transferCandidates} from "./operations";
import {effectiveGoals,goalPlan,wealth} from "./planning";
export function monthSeries(l:Ledger,end:string,count=6){
 if(!/^20\d\d-(0[1-9]|1[0-2])$/.test(end)||!Number.isInteger(count)||count<1||count>12)return [];
 const y=Number(end.slice(0,4)),m=Number(end.slice(5))-1;
 return Array.from({length:count},(_,i)=>{
  const month=new Date(Date.UTC(y,m-count+1+i,1)).toISOString().slice(0,7),s=summarize(l,month);
  const activity=activeEntries(l).filter(e=>e.date.startsWith(month+"-")).length;
  return {month,income:s.income,expenses:s.expenses,invested:s.invested,cashFlow:s.cashFlow,activity};
 });
}
export function dailySpending(l:Ledger,month:string){
 if(!/^20\d\d-(0[1-9]|1[0-2])$/.test(month))return [];
 const last=new Date(Date.UTC(Number(month.slice(0,4)),Number(month.slice(5)),0)).getUTCDate();
 const totals=Array.from({length:last},(_,i)=>({day:i+1,expense:0,refund:0,count:0}));
 for(const e of activeEntries(l)){if(!e.date.startsWith(month+"-")||!["Expense","Refund"].includes(e.kind))continue;const row=totals[Number(e.date.slice(8))-1];if(row){if(e.kind==="Expense")row.expense+=e.paise;else row.refund+=e.paise;row.count++;}}
 return totals;
}
export function cashHistory(l:Ledger,end:string){
 const entries=activeEntries(l).filter(e=>e.date<=end).sort((a,b)=>a.date.localeCompare(b.date)),out:{date:string;balance:number}[]=[];
 let balance=0;
 for(const e of entries){
  for(const [account,p] of postings(e)){if(account==="cash"||account==="online")balance+=p;}
  if(out[out.length-1]?.date===e.date)out[out.length-1].balance=balance;else out.push({date:e.date,balance});
 }
 return out;
}
export function protection(l:Ledger,now:string){
 const months=monthSeries(l,now.slice(0,7),4).slice(0,3);
 // Calendar periods with records are not proof of complete spending history.
 const complete=months.every(m=>m.activity>0&&m.expenses>0);
 const essential=new Set(["Groceries","Home","Health","Bills","Travel","Education","Utilities","Transport","Insurance"]);
 const spending=activeEntries(l).filter(e=>months.some(m=>e.date.startsWith(m.month+"-"))&&essential.has(e.category)&&["Expense","Refund"].includes(e.kind)).reduce((n,e)=>n+(e.kind==="Expense"?e.paise:-e.paise),0);
 const avg=complete&&spending>0?Math.ceil(spending/3):null;
 const s=summarize(l,now.slice(0,7)),liquid=s.balances.cash+s.balances.online;
 const confirmed=latestChecks(l).filter(c=>c.wallet!=="Card debt").every(c=>c.date===now&&c.difference===0);
 const unknownSpending=activeEntries(l).some(e=>["Expense","Refund"].includes(e.kind)&&e.category==="Review"&&months.some(m=>e.date.startsWith(m.month+"-")));
 return {liquid,monthlyEssential:avg,monthsCovered:avg&&confirmed&&!unknownSpending&&s.unclassifiedCount===0&&s.moneyInTransit===0&&transferCandidates(l,1).length===0&&liquid>=0?liquid/avg:null,confirmed,unknownSpending};
}
export const questions=["Where did I spend my money?","Can I cover upcoming payments?","How much do I need to save for goals?","What is my recorded wealth?","How much emergency money do I have?","What should I review next?"] as const;
export type Question=typeof questions[number];
export type Answer={title:string;rows:{label:string;amount?:number;text?:string}[];note:string;workspace:"money"|"wealth"|"review"};
export function answerQuestion(q:Question,l:Ledger,now:string,month=now.slice(0,7)):Answer{
 const s=summarize(l,month);
 switch(q){
 case "Where did I spend my money?":return {title:"Recorded spending",rows:categories.filter(c=>s.spending[c]!==0).sort((a,b)=>s.spending[b]-s.spending[a]).map(c=>({label:c,amount:s.spending[c]})),note:"Net expenses after refunds, including spending needing review. Missing payments are not estimated.",workspace:"money"};
 case "Can I cover upcoming payments?":{const f=forecast(l,now,30);return {title:"Next 30 days",rows:[{label:"Expected payments",amount:f.outflow},{label:"Expected income",amount:f.inflow},{label:"Lowest projected balance",amount:f.minimum}],note:(f.confirmed?"Today's recorded balances match user checks. ":"Starting balances not fully checked. ")+(f.overdue.length?"Overdue items excluded and need review. ":"")+"Expected receipts are not guaranteed.",workspace:"review"};}
 case "How much do I need to save for goals?":return {title:"Monthly goal savings",rows:effectiveGoals(l.goals,l.assets).map(g=>{const p=goalPlan(g,now);return p.monthly===null?{label:g.kind,text:"Review deadline"}:{label:g.kind,amount:p.monthly};}),note:"No future growth assumed. Linked assets use dated recorded values and may be illiquid; independent cash earmarks still need confirmation.",workspace:"wealth"};
 case "What is my recorded wealth?":{const w=wealth(l.assets,s.balances,s.moneyInTransit);return {title:"Recorded wealth",rows:[{label:"Recorded net value",amount:w.recordedNet},{label:"Other assets",amount:w.noncash},{label:"Money in transit (not spendable)",amount:s.moneyInTransit},{label:"Other debt",amount:w.otherDebt}],note:"Manual dated valuations and recorded ledger balances, not verified net worth.",workspace:"wealth"};}
 case "How much emergency money do I have?":{const p=protection(l,now);return {title:"Emergency money",rows:[{label:"Recorded cash and online money",amount:p.liquid},p.monthsCovered===null?{label:"Months of recorded essential spending",text:"Not enough checked information"}:{label:"Months of recorded essential spending",text:p.monthsCovered.toFixed(1)}],note:"Three previous calendar months of recorded essential categories only; completeness and future costs are not certified.",workspace:"review"};}
 case "What should I review next?":return {title:"Your attention list",rows:doctor(l,now).alerts.map(a=>({label:a.label,text:a.count===undefined?a.kind:String(a.count)})),note:"Calculated locally from recorded information; an empty list is not a financial health certificate.",workspace:"review"};
 default:throw Error("Unsupported private question");
 }
}
