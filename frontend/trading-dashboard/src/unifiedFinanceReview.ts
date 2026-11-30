import {activeEntries,day,summarize,type Ledger} from "./privateFinance/ledger";
import {wealth,type Asset} from "./privateFinance/planning";
import {agentAnswers,type AgentRequest} from "./privateFinance/financialAgent";
import {taxReview} from "./privateFinance/taxPreparation";
import type {LocalAnswer} from "./privateFinance/localQuestions";
import {sipContext,type PortfolioContext,type SipPlan,type Source} from "./financialContext";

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
export function combinedAnswers(request:AgentRequest,ledger:Ledger,portfolio:Source<PortfolioContext>,sips:Source<SipPlan[]>,now=day()):LocalAnswer[]{
 const projected=portfolioProjection(ledger,portfolio);
 // Tools relying on net worth, earmarked assets, or whole-finance capacity
 // cannot silently use a stale legacy portfolio aggregate.
 const dependent=request.kind!=="tools"||request.queries.some(q=>["wealth","goals","saving","health","reserve"].includes(q.tool));
 if(dependent&&!projected)return [{title:"Current portfolio evidence required",rows:[],note:"The existing portfolio is unavailable or stale. Update its recorded prices before relying on combined wealth, affordability or goal calculations. You can still review expenses, income and recorded transactions.",workspace:"review"}];
 const results=agentAnswers(request,projected??ledger,now);
 if(request.kind==="afford"||request.kind==="tools"&&request.queries.some(q=>q.tool==="saving")){
  // Do not publish surplus as uncommitted when plans cannot be matched
  // against the ledger's executed investment and recurring commitment records.
  const sip=sipContext(sips);
  if(!sip||sip.active.length) return results.map(a=>({...a,rows:a.rows.map(row=>row.label==="Purchase amount"?row:row.amount!==undefined?{label:row.label,text:"Needs SIP and cash-flow reconciliation"}:row),note:a.note+" Saved SIP commitments must be reconciled before using this capacity."}));
 }
 return results;
}
export function combinedTax(ledger:Ledger,now=day()):LocalAnswer[]{
 if(!ledger.taxFacts.length)return [{title:"Tax preparation",rows:[],note:"No confirmed annual tax facts. Review salary, interest, dividends, realized gains, deductions and tax credits before calculating tax.",workspace:"review",action:"pf-guidance"}];
 return ledger.taxFacts.map<LocalAnswer>(f=>{
  const t=taxReview(ledger,f,now);
  return {title:"Tax preparation · "+f.period,rows:[{label:"Recorded income receipts (not taxable income)",amount:t.receipts.recorded},...(t.estimate?[{label:"Old regime estimated tax",amount:t.estimate.old.tax},{label:"New regime estimated tax",amount:t.estimate.modern.tax},{label:"Remaining under lower estimate",amount:t.estimate.lower==="Old"?t.estimate.old.remaining:t.estimate.modern.remaining}]:[])],note:t.estimate?"Scoped ordinary-income estimate · "+t.estimate.ruleVersion+". Realized special-rate gains and filing eligibility require separate review.":t.reason,workspace:"review",action:"pf-guidance"};
 });
}
