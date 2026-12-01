import {activeEntries,day,summarize,type Ledger} from "./privateFinance/ledger";
import {wealth,type Asset} from "./privateFinance/planning";
import {integratedPlan} from "./privateFinance/integratedPlan";
import {agentAnswers,type AgentRequest} from "./privateFinance/financialAgent";
import {taxReview} from "./privateFinance/taxPreparation";
import {protectionOverview} from "./privateFinance/protection";
import {personalDebtOverview} from "./privateFinance/personalDebts";
import {financialCalendar} from "./privateFinance/financialInsights";
import type {LocalAnswer} from "./privateFinance/localQuestions";
import {sipContext,type PortfolioContext,type SipPlan,type Source,type RealizedJournal} from "./financialContext";

const virtualId="00000000-0000-4000-8000-000000000000";
// A read-only projection only: replace (never add to) the old portfolio
// aggregate. Never persist the projection or alter historical observations.
export function portfolioProjection(ledger:Ledger,source:Source<PortfolioContext>):Ledger|null{
 if(source.state!=="ready"||source.value.marketPaise===null||source.value.freshness!=="dated")return null;
 const p=source.value,market=p.marketPaise;if(market===null)return null;
 const old=ledger.assets.find(a=>a.kind==="Existing stocks & funds (total)");
 if(!old&&ledger.assets.some(a=>a.id===virtualId))return null;
 const dates=p.holdings.map(h=>h.price_as_of).filter((s):s is string=>!!s);
 const valuedOn=dates.length?day(new Date(Math.min(...dates.map(s=>Date.parse(s))))):day();
 const next:Asset={id:old?.id??virtualId,kind:"Existing stocks & funds (total)",valuePaise:market,valuedOn,maturityOn:null};
 return {...ledger,assets:[...ledger.assets.filter(a=>a.kind!==next.kind),next]};
}
export function combinedReview(ledger:Ledger,portfolio:Source<PortfolioContext>,sips:Source<SipPlan[]>,now=day()):LocalAnswer[]{
 const s=summarize(ledger,now.slice(0,7)),projected=portfolioProjection(ledger,portfolio),sip=sipContext(sips);
 const w=projected?wealth(projected.assets,s.balances,s.moneyInTransit):null;
 const rows=activeEntries(ledger).filter(e=>e.date.startsWith(now.slice(0,7)+"-"));
 return [{
  title:"Combined recorded financial position",
  rows:[{label:"Recorded monthly income",...(rows.some(e=>e.kind==="Income")?{amount:s.income}:{text:"No income records"})},{label:"Recorded monthly expenses",...(rows.some(e=>e.kind==="Expense"||e.kind==="Refund")?{amount:s.expenses}:{text:"No expense records"})},{label:"Recorded investment outflows (not added to wealth)",...(rows.some(e=>e.kind==="Investment")?{amount:s.invested}:{text:"No investment records"})},{label:"Saved SIP plans (not necessarily paid)",...(sip?{amount:sip.monthlyPaise}:{text:"Unavailable"})},{label:"Combined recorded net value",...(w?{amount:w.recordedNet}:{text:"Needs current portfolio evidence"})},{label:"Unclassified movements",text:String(s.unclassifiedCount)}],
  note:"Includes existing ATLAS portfolio once, other dated assets and recorded balances. Source coverage is incomplete until reconciled. SIP plans may overlap recorded investment outflows and are not subtracted twice.",workspace:"review",action:"pf-intelligence"
 }];
}
export function combinedAnswers(request:AgentRequest,ledger:Ledger,portfolio:Source<PortfolioContext>,sips:Source<SipPlan[]>,now=day(),journal:RealizedJournal|null=null):LocalAnswer[]{
 if(request.kind==="guidance"&&request.topic==="tax")return combinedTax(ledger,now,journal);
 const projected=portfolioProjection(ledger,portfolio),sip=sipContext(sips);
 const missing:LocalAnswer={title:"Current portfolio evidence required",rows:[],note:"The existing portfolio is unavailable or stale. Update its recorded prices before relying on combined wealth, affordability or goal calculations. You can still review expenses, income and recorded transactions.",workspace:"review"};
 const capacity=(answers:LocalAnswer[])=>!sip||sip.active.length?answers.map(a=>({...a,rows:a.rows.map(row=>row.label==="Purchase amount"?row:row.amount!==undefined?{label:row.label,text:"Needs SIP and cash-flow reconciliation"}:row),note:a.note+" Saved SIP commitments must be reconciled before using this capacity."})):answers;
 if(request.kind==="tools"){
  return request.queries.flatMap(q=>{
   if(["wealth","goals","saving","health","reserve"].includes(q.tool)&&!projected)return [missing];
   const result=agentAnswers({kind:"tools",queries:[q]},projected??ledger,now);
   return q.tool==="saving"?[...capacity(result),...commitmentScenario(projected??ledger,sips,now)]:result;
  });
 }
 if(!projected)return [missing];
 const result=agentAnswers(request,projected,now);
 return request.kind==="afford"?[...capacity(result),affordabilityContext(ledger,sips,now)]:result;
}
export function affordabilityContext(l:Ledger,sips:Source<SipPlan[]>,now=day()):LocalAnswer{
 const p=protectionOverview(l,now),sip=sipContext(sips),debts=personalDebtOverview(l,now),calendar=financialCalendar(l,now,30),loans=calendar.filter(r=>r.type==="Loan"),unknown=loans.some(r=>r.amount===null);
 const personal=debts.filter(r=>r.terms.direction==="Borrowed"&&r.valuePaise>0);
 return {title:"EMI, personal debt and SIP commitments",rows:[
  {label:"Recorded loan and personal payable balance",...(l.assets.some(a=>a.kind==="Other debt")?{amount:p.debt}:{text:"No recorded loan balances"})},
  {label:"Modeled monthly loan payment",...(p.monthlyLoan===null||!p.loans.length?{text:"Needs verified terms"}:{amount:p.monthlyLoan})},
  {label:"Unpaid modeled loan obligations through next 30 days",...(unknown||!loans.length?{text:"Needs verified schedule"}:{amount:loans.reduce((n,r)=>n+(r.amount??0),0)})},
  {label:"Open personal payables",...(personal.length?{amount:personal.reduce((n,r)=>n+r.valuePaise,0)}:{text:"No recorded personal payables"})},
  {label:"Saved monthly SIP commitments",...(sip?{amount:sip.monthlyPaise}:{text:"Unavailable"})}
 ],note:"These are separate recorded obligations, not an additive total. Check that SIPs and EMIs already in expenses or recurring commitments are not reserved twice. Personal receivables are not spendable cash. No affordability approval while cash or commitment evidence is incomplete.",workspace:"review",action:"pf-protection"};
}
// The scenario treats every saved SIP as additional to the historical
// net cash flow. It is conservative and may reserve the same SIP twice;
// it is not the user's actual disposable or recommended investment amount.
export function commitmentScenario(ledger:Ledger,sips:Source<SipPlan[]>,now=day()):LocalAnswer[]{
 const p=integratedPlan(ledger,now),sip=sipContext(sips);
 if(!sip||p.uncommittedMonthly===null||p.reserve===null||!p.checked||p.unsettled||!p.earmarksCovered)return [];
 if(p.liquid<p.reserve||p.cardDebt>0||ledger.assets.some(a=>a.kind==="Other debt"&&a.valuePaise>0))return [];
 const after=p.uncommittedMonthly-sip.monthlyPaise;
 return [{title:"Goal and SIP stress scenario",rows:[{label:"Historical uncommitted monthly capacity after recorded goals",amount:p.uncommittedMonthly},{label:"All saved SIPs treated as additional commitments",amount:sip.monthlyPaise},{label:after>=0?"Modeled monthly buffer":"Modeled monthly shortfall",amount:Math.abs(after)}],
 note:"Conservative what-if only: existing SIPs may already be included in observed outflows or commitments. This deliberately assumes every SIP is incremental, not a verified free-cash or investment recommendation. Reconcile before allocating money.",workspace:"review",action:"pf-invest"}];
}
export function combinedTax(ledger:Ledger,now=day(),journal:RealizedJournal|null=null):LocalAnswer[]{
 if(!ledger.taxFacts.length)return [{title:"Tax preparation",rows:[],note:"No confirmed annual tax facts. Review salary, interest, dividends, realized gains, deductions and tax credits before calculating tax.",workspace:"review",action:"pf-guidance"}];
 return ledger.taxFacts.map<LocalAnswer>(f=>{
  const t=taxReview(ledger,f,now);
  const fy=Number(t.receipts.start.slice(0,4)),sales=journal?.periods.find(p=>p.year===fy);
  const saleEvidence=!!sales&&sales.lotCount>0;
  // A sale can have special-rate income even if the journal net is zero.
  // Preserve the saved tax facts; do not silently certify an ordinary-only scope.
  const estimate=saleEvidence?null:t.estimate;
  return {title:"Tax preparation · "+f.period,rows:[{label:"Recorded income receipts (not taxable income)",amount:t.receipts.recorded},{label:"Pending or unclassified annual movements",text:String(t.evidence.pending+t.evidence.unclassified)},{label:"Recorded redemptions without basis",text:String(t.evidence.unknownBasis)},...(estimate?[{label:"Old regime ordinary-income scenario",amount:estimate.old.tax},{label:"New regime ordinary-income scenario",amount:estimate.modern.tax},{label:"Remaining ordinary-income scenario after entered credits",amount:estimate.lower==="Old"?estimate.old.remaining:estimate.modern.remaining}]:[])],note:saleEvidence?"Recorded investment sales exist in this period. The ordinary-only estimate is withheld until taxable gains, losses, statutory basis and applicable sections are reviewed.":estimate?"Scoped ordinary-income scenario · "+estimate.ruleVersion+". This is not verified total tax payable; complete investment-sale and filing eligibility review separately.":t.reason,workspace:"review",action:"pf-guidance"};
 });
}
