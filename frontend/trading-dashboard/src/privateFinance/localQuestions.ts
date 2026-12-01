// Bounded local question router, no network, storage, arbitrary tool calls,
// generated financial facts, or model inference. A limited alternative to LLM.
import {activeEntries,categories,incomeCategories,summarize,type Ledger} from "./ledger";
import {budgetStatus,budgetLabel} from "./budgetPlans";
import {answerQuestion,questions,type Answer} from "./reports";
import {integratedPlan} from "./integratedPlan";
import {debtOverview} from "./decisionScenarios";
import {personalDebtOverview} from "./personalDebts";
import {financialHealth,spendingComparison} from "./financialHealth";
import {cardOverview} from "./wallets";
import {expenseBehavior} from "./classification";
import {financialCalendar} from "./financialInsights";
type Tool="spending"|"income"|"wealth"|"goals"|"upcoming"|"reserve"|"review"|"budget"|"saving"|"debt"|"calendar"|"investment"|"health"|"cards"|"behavior"|"comparison";
export type Query={tool:Tool;month:string;category:typeof categories[number]|null};
export type LocalAnswer=Answer&{action?:string};
export function routeQuestion(raw:string,now:string):Query|null{
 if(typeof raw!=="string"||raw.length>180||/[@<>]|https?:|[0-9]{7,}|[\r\n]/i.test(raw))return null;
 let q=raw.trim().toLowerCase().replace(/[?!.]+$/,"").replace(/\s+/g," ");
 // Only these narrow intents can dispatch. Text never becomes a tool argument
 // except validated month/category enums. No instruction execution.
 let month=now.slice(0,7);
 const date=q.match(/\b(20\d\d-(?:0[1-9]|1[0-2]))\b/);
 if(date){month=date[1];q=q.replace(date[0],"").trim();}
 else if(/\blast month\b/.test(q)){month=new Date(Date.UTC(Number(now.slice(0,4)),Number(now.slice(5,7))-2,1)).toISOString().slice(0,7);}
 if(month>now.slice(0,7))return null;
 q=q.replace(/\b(?:this month|last month|in month|for month)\b/g,"").replace(/\s+/g," ").trim();
 const matching=categories.filter(c=>c!=="Review"&&new RegExp("\\b"+c.toLowerCase()+"\\b").test(q));
 const category=matching.length===1?matching[0]:null;
 let tool:Tool|null=null;
 if(/^(where did i spend my money|how much did i spend|show (?:my )?(?:spending|expenses)|my expenses|spending)$/.test(q)||categories.some(c=>c!=="Review"&&q==="how much did i spend on "+c.toLowerCase()))tool="spending";
 else if(/^(how much (?:did i (?:earn|receive)|income did i receive)|show (?:my )?income|income|money received)$/.test(q))tool="income";
 else if(/^(what is my (?:recorded wealth|net worth)|show (?:my )?wealth|net worth|my wealth)$/.test(q))tool="wealth";
 else if(/^(how much do i need to save for goals|show (?:my )?goals|my goals|goal progress)$/.test(q))tool="goals";
 else if(/^(can i cover upcoming payments|upcoming payments|cash flow forecast|show upcoming payments)$/.test(q))tool="upcoming";
 else if(/^(how much emergency money do i have|emergency fund|emergency savings|cash reserve)$/.test(q))tool="reserve";
 else if(/^(what should i review next|what needs attention|financial doctor|show alerts)$/.test(q))tool="review";
 else if(/^(show (?:my )?budgets?|budgets?|spending limits|am i over budget)$/.test(q))tool="budget";
 else if(/^(how much can i save|saving capacity|monthly savings capacity|how much can i invest)$/.test(q))tool="saving";
 else if(/^(how much do i owe|show (?:my )?(?:debt|loans|personal debts|money lent|money borrowed)|my loans|debt|money lent|money borrowed|how much am i owed)$/.test(q))tool="debt";
 else if(/^(show (?:my )?(?:calendar|due dates)|financial calendar|what is due)$/.test(q))tool="calendar";
 else if(/^(where is my money invested|how much did i invest|show (?:my )?investments|investments)$/.test(q))tool="investment";
 else if(/^(financial health|show my financial health|what should i improve)$/.test(q))tool="health";
 else if(/^(show (?:my )?credit cards|credit cards|card statements|credit card dues)$/.test(q))tool="cards";
 else if(/^(essential spending|discretionary spending|spending breakdown|expense behavior)$/.test(q))tool="behavior";
 else if(/^(compare spending|compare my spending|spending trend)$/.test(q))tool="comparison";
 return tool?{tool,month,category}:null;
}
export function localAnswer(q:Query,l:Ledger,now:string):LocalAnswer{
 const s=summarize(l,q.month),rows=activeEntries(l).filter(e=>e.date.startsWith(q.month+"-"));
 switch(q.tool){
 case "spending":{const ans=answerQuestion(questions[0],l,now,q.month);return {...ans,rows:q.category?ans.rows.filter(r=>r.label===q.category):ans.rows,title:q.category?q.category+" · "+q.month:"Recorded spending · "+q.month};}
 case "income":return {title:"Money received · "+q.month,rows:[rows.some(e=>e.kind==="Income")?{label:"Recorded income",amount:s.income}:{label:"Recorded income",text:"No income records"},...incomeCategories.filter(c=>s.incomeBreakdown[c]>0).map(c=>({label:c,amount:s.incomeBreakdown[c]}))],note:"Receipts are not necessarily taxable salary. Missing activity is not zero income.",workspace:"money"};
 case "investment":return {title:"Investment activity · "+q.month,rows:[rows.some(e=>e.kind==="Investment")?{label:"Recorded investment outflow",amount:s.invested}:{label:"Investment outflow",text:"No records"},...rows.some(e=>e.kind==="Investment redemption")?[{label:"Redemption proceeds",amount:s.redeemed},{label:"Known-basis recorded realized result",amount:s.realizedResult},{label:"Redemptions missing basis",text:String(s.unknownRedemptionBasis)}]:[]],note:"Recorded cost basis is not tax basis certification. Outflows are not portfolio performance.",workspace:"wealth"};
 case "health":{const h=financialHealth(l,now);return {title:"Financial health review",rows:h.actions.slice(0,12).map(a=>({label:a.label,...(a.amount===undefined?{text:a.reason}:{amount:a.amount})})),note:"Prioritized actions from recorded ledger, balance checks, budgets, goals and evidence dates. No financial health score.",workspace:"review",action:"pf-intelligence"};}
 case "cards":return {title:"Recorded card statements",rows:cardOverview(l,now).flatMap((c,i)=>[{label:"Card "+(i+1)+" recorded outstanding",amount:c.outstanding},{label:"Card "+(i+1)+" statement remaining",...(c.statementRemaining===null?{text:"Needs statement or reconciliation"}:{amount:c.statementRemaining})}]),note:"Recorded allocated activity only, not issuer-confirmed balances.",workspace:"money"};
 case "behavior":{const b=expenseBehavior(l,q.month);return {title:"Recorded gross expense behavior · "+q.month,rows:[{label:"Essential",amount:b.essential},{label:"Discretionary",amount:b.discretionary},{label:"Optional",amount:b.optional},{label:"Unknown necessity",amount:b.unknown},{label:"Recurring",amount:b.recurring},{label:"Reimbursable",amount:b.reimbursable}],note:"Explicitly confirmed attributes only. Recurring and reimbursable may overlap; excludes refunds and transfer fees.",workspace:"money"};}
 case "comparison":{const w=spendingComparison(l,now,30);return {title:"Recorded 30-day spending comparison",rows:[{label:w.current.start+" to "+w.current.end,...(w.current.records?{amount:w.current.spent}:{text:"No records"})},{label:w.prior.start+" to "+w.prior.end,...(w.prior.records?{amount:w.prior.spent}:{text:"No records"})},{label:"Difference",...(w.change===null?{text:"Needs comparable records"}:{amount:w.change})}],note:"Equal-length periods; missing activity is not zero spending.",workspace:"review",action:"pf-intelligence"};}
 case "wealth":return answerQuestion(questions[3],l,now);
 case "goals":return answerQuestion(questions[2],l,now);
 case "upcoming":return answerQuestion(questions[1],l,now);
 case "reserve":return answerQuestion(questions[4],l,now);
 case "review":return answerQuestion(questions[5],l,now);
 case "budget":return {title:"Current spending limits",rows:[...budgetStatus(l,now).map(b=>({label:budgetLabel(b)+" · "+b.cadence,amount:b.remaining})),...summarize(l,now.slice(0,7)).budgets.map(b=>({label:b.category+" · monthly",amount:b.paise-b.spent}))],note:"Amounts show remaining recorded limits; overlapping limits must not be added.",workspace:"money"};
 case "saving":{const p=integratedPlan(l,now);return {title:"Recorded money capacity",rows:[{label:"Monthly saving capacity",...(p.monthly===null?{text:"Needs checks"}:{amount:p.monthly})},{label:"Cash after recorded reserves and commitments",...(p.cashBoundary===null?{text:"Needs checks"}:{amount:p.cashBoundary})}],note:"Recorded-data scenarios only. No recommendation, verified affordability or guarantee.",workspace:"review",action:"pf-invest"};}
 case "debt":{const d=debtOverview(l,now),personal=personalDebtOverview(l,now);return {title:"Recorded money owed",rows:[{label:"Other loans including personal payables",amount:d.loanBalance},...(personal.length?[{label:"Personal receivables (not spendable cash)",amount:personal.filter(r=>r.terms.direction==="Lent").reduce((n,r)=>n+r.valuePaise,0)},{label:"Personal payables (included in loans)",amount:personal.filter(r=>r.terms.direction==="Borrowed").reduce((n,r)=>n+r.valuePaise,0)}]:[]),{label:"Card debt",amount:d.cardDebt},{label:"Modeled monthly loan payments",...(d.monthlyLoan===null?{text:"Missing terms"}:{amount:d.monthlyLoan})}],note:"No account details or lender data. Card minimums may be missing.",workspace:"review",action:"pf-protection"};}
 case "calendar":return {title:"Next 30 days and overdue",rows:financialCalendar(l,now).slice(0,12).map(r=>({label:r.date+" · "+r.label,...(r.amount===null?{text:"Review"}:{amount:r.amount})})),note:"Dates can overlap. Do not add amounts; no actual payment initiated.",workspace:"review",action:"pf-calendar"};
 }
}

export function routeQuestionPlan(raw:string,now:string):Query[]|null{
 if(typeof raw!=="string"||raw.length>180||/[@<>]|https?:|[0-9]{7,}|[\r\n]/i.test(raw))return null;
 const single=routeQuestion(raw,now);if(single)return [single];
 const parts=raw.trim().split(/\s+(?:and then|and|then)\s+|;\s*/i);
 if(parts.length<2||parts.length>4)return null;
 const queries:Query[]=[];
 for(const part of parts){const q=routeQuestion(part,now);if(!q)return null;if(!queries.some(p=>p.tool===q.tool&&p.month===q.month&&p.category===q.category))queries.push(q);}
 return queries.length?queries:null;
}
export function localAnswerPlan(plan:Query[],l:Ledger,now:string):LocalAnswer[]{
 if(!plan.length||plan.length>4)throw Error("Unsupported local plan");
 return plan.map(q=>localAnswer(q,l,now));
}
