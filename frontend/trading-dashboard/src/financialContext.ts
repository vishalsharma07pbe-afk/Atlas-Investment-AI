// Owner-session financial context. This module has no network, persistence or AI egress.
// The existing portfolio is authoritative; planned SIPs are not executed investments.
// No private vault migration or cross-origin messages are performed here.
export type HoldingInput={id:number;symbol:string;asset_type:string;invested:number;market_value:number|null;unrealized_pnl:number|null;price_as_of:string|null};
export type PortfolioInput={holdingCount:number;invested:number;pricedMarketValue:number;pricedUnrealizedPnl:number;unpricedHoldings:number;valuationComplete:boolean};
export type SipPlan={id:string;scheme_code:number;scheme_name:string;monthly_amount:number;next_installment_date:string;active:boolean};
export type Source<T>={state:"ready";value:T}|{state:"unavailable"|"loading"};
export type PortfolioContext={holdings:HoldingInput[];marketPaise:number|null;costPaise:number|null;unrealizedPaise:number|null;unpriced:number;freshness:"dated"|"stale_or_missing";allocation:{equity:number;fund:number}|null};
const MAX=100000000000;
function money(n:unknown,signed=false):number|null{
 if(typeof n!=="number"||!Number.isFinite(n)||(!signed&&n<0))return null;
 const p=Math.round(n*100);return Number.isSafeInteger(p)&&Math.abs(p)<=MAX?p:null;
}
function dateOnly(s:unknown):s is string{
 if(typeof s!=="string"||!/^20\d\d-\d\d-\d\d$/.test(s))return false;
 const t=new Date(s+"T00:00:00Z");return Number.isFinite(+t)&&t.toISOString().slice(0,10)===s;
}
export function checkedSips(raw:unknown):SipPlan[]{
 if(!Array.isArray(raw)||raw.length>10000)throw Error("Invalid SIP response");
 const ids=new Set<string>();
 return raw.map(v=>{
  if(!v||typeof v!=="object"||typeof v.id!=="string"||!v.id||v.id.length>100||ids.has(v.id)||!Number.isSafeInteger(v.scheme_code)||v.scheme_code<=0||typeof v.scheme_name!=="string"||!v.scheme_name.trim()||v.scheme_name.length>300||money(v.monthly_amount)===null||v.monthly_amount<=0||!dateOnly(v.next_installment_date)||typeof v.active!=="boolean")throw Error("Invalid SIP record");
  ids.add(v.id);return {id:v.id,scheme_code:v.scheme_code,scheme_name:v.scheme_name,monthly_amount:v.monthly_amount,next_installment_date:v.next_installment_date,active:v.active};
 });
}
export function portfolioContext(holdings:HoldingInput[],summary:PortfolioInput|null,connectionFailed:boolean,now=new Date()):Source<PortfolioContext>{
 if(connectionFailed)return {state:"unavailable"};
 if(!summary)return {state:"loading"};
 if(!Array.isArray(holdings)||holdings.length>10000||summary.holdingCount!==holdings.length||new Set(holdings.map(h=>h.id)).size!==holdings.length)return {state:"unavailable"};
 let cost=0,market=0,pnl=0,unpriced=0,equity=0,fund=0,dated=true,pnlComplete=true;
 const rows:HoldingInput[]=[];
 for(const h of holdings){
  const c=money(h.invested),v=money(h.market_value),p=money(h.unrealized_pnl,true);
  if(!Number.isSafeInteger(h.id)||typeof h.symbol!=="string"||!h.symbol.trim()||h.symbol.length>300||!["EQUITY","MUTUAL_FUND"].includes(h.asset_type)||c===null||(h.market_value!==null&&v===null)||(h.unrealized_pnl!==null&&p===null))return {state:"unavailable"};
  cost+=c;
  if(v===null)unpriced++;else{market+=v;if(h.asset_type==="EQUITY")equity+=v;else fund+=v;}
  if(p===null)pnlComplete=false;else pnl+=p;
  const t=h.price_as_of?Date.parse(h.price_as_of):NaN;
  if(!Number.isFinite(t)||t>+now||t<+now-(h.asset_type==="EQUITY"?5:7)*86400000)dated=false;
  rows.push({id:h.id,symbol:h.symbol,asset_type:h.asset_type,invested:h.invested,market_value:h.market_value,unrealized_pnl:h.unrealized_pnl,price_as_of:h.price_as_of});
 }
 const consistent=(p:number,n:unknown,signed=false)=>{const a=money(n,signed);return a!==null&&Math.abs(a-p)<=holdings.length;};
 if(!consistent(cost,summary.invested)||!consistent(market,summary.pricedMarketValue)||summary.unpricedHoldings!==unpriced||[cost,market,Math.abs(pnl)].some(n=>n>MAX||!Number.isSafeInteger(n)))return {state:"unavailable"};
 const complete=summary.valuationComplete===true&&unpriced===0;
 return {state:"ready",value:{holdings:rows,marketPaise:complete?market:null,costPaise:cost,unrealizedPaise:complete&&pnlComplete&&consistent(pnl,summary.pricedUnrealizedPnl,true)?pnl:null,unpriced,freshness:dated?"dated":"stale_or_missing",allocation:complete?{equity,fund}:null}};
}
export function sipContext(source:Source<SipPlan[]>){
 if(source.state!=="ready")return null;
 const active=source.value.filter(p=>p.active),monthlyPaise=active.reduce((n,p)=>n+(money(p.monthly_amount)??0),0);
 if(!Number.isSafeInteger(monthlyPaise)||monthlyPaise>MAX)return null;
 return {active,monthlyPaise,next:active.slice().sort((a,b)=>a.next_installment_date.localeCompare(b.next_installment_date))[0]?.next_installment_date??null};
}
export type FinanceIntent="review"|"investments"|"sip"|"tax"|"expenses"|"goals";
export function financeIntent(raw:string):FinanceIntent|null{
 if(typeof raw!=="string"||raw.length>180||/[@<>]|https?:|[0-9]{7,}|[\r\n]/i.test(raw))return null;
 const q=raw.trim().toLowerCase().replace(/[?!.]+$/,"");
 if(/^(review my finances|how am i doing financially|financial review)$/.test(q))return "review";
 if(/^(review my investments|review my portfolio|show my holdings|how is my portfolio doing|grow my wealth)$/.test(q))return "investments";
 if(/^(review my sips|show my sips|how much do i invest monthly|monthly investments)$/.test(q))return "sip";
 if(/^(review my taxes|do i need to pay tax|help me file my itr|tax planning)$/.test(q))return "tax";
 if(/^(review my expenses|where did my money go|review my spending)$/.test(q))return "expenses";
 if(/^(plan my goals|plan my future|how much can i save)$/.test(q))return "goals";
 return null;
}

export type ResearchContext={generatedAt:string;holdingCount:number;attentionCount:number;dataGapCount:number;reassessCount:number|null;evidenceNeeded:number|null;opportunityStatus:string|null;journalStatus:string|null;journalReconciled:number|null;realized:RealizedJournal|null;journalCash?:JournalCash|null;holdingIds:string};
export function checkedResearchContext(raw:unknown,expectedIds:readonly number[],now=new Date()):ResearchContext|null{
 if(!raw||typeof raw!=="object")return null;
 const p=raw as Record<string,unknown>,expected=expectedIds.length,count=(n:unknown):n is number=>typeof n==="number"&&Number.isSafeInteger(n)&&n>=0&&n<=expected;
 const holdingIds=expectedIds.slice().sort((a,b)=>a-b).join(",");
 if(!Array.isArray(p.holdings)||p.holdings.length!==expected||p.holdings.some(h=>!h||typeof h!=="object"||!Number.isSafeInteger(h.id))||p.holdings.map(h=>h.id).sort((a,b)=>a-b).join(",")!==holdingIds)return null;
 if(new Set(expectedIds).size!==expected||p.holding_count!==expected||!count(p.attention_count)||!count(p.data_gap_count)||typeof p.generated_at!=="string")return null;
 const t=Date.parse(p.generated_at);
 if(!Number.isFinite(t)||t>+now+5000||t<+now-300000)return null;
 const synthesis=p.portfolio_reassessment&&typeof p.portfolio_reassessment==="object"?p.portfolio_reassessment as Record<string,unknown>:null;
 const opportunities=p.opportunity_context&&typeof p.opportunity_context==="object"?p.opportunity_context as Record<string,unknown>:null;
 const status=opportunities?.status;
 const lots=p.journal_lot_reconciliation&&typeof p.journal_lot_reconciliation==="object"?p.journal_lot_reconciliation as Record<string,unknown>:null;
 const lotStatus=lots?.status;
 return {generatedAt:p.generated_at,holdingCount:expected,attentionCount:p.attention_count,dataGapCount:p.data_gap_count,reassessCount:synthesis&&count(synthesis.reassess_count)?synthesis.reassess_count:null,evidenceNeeded:synthesis&&count(synthesis.evidence_needed_count)?synthesis.evidence_needed_count:null,opportunityStatus:typeof status==="string"&&/^[A-Z_]{1,80}$/.test(status)?status:null,journalStatus:typeof lotStatus==="string"&&/^[A-Z_]{1,80}$/.test(lotStatus)?lotStatus:null,journalReconciled:lots&&count(lots.reconciled_count)?lots.reconciled_count:null,realized:checkedRealizedJournal(lots?.realized_journal,now),journalCash:checkedJournalCash(lots?.cash_journal,checkedRealizedJournal(lots?.realized_journal,now)),holdingIds};
}

export type RealizedPeriod={year:number;lotCount:number;costPaise:number|null;proceedsPaise:number|null;gainsPaise:number|null;lossesPaise:number|null;netPaise:number|null};
export type RealizedLifetime=Omit<RealizedPeriod,"year">;
export type RealizedJournal={status:"PROVISIONAL_RECORDED_JOURNAL"|"PARTIAL_RECORDED_JOURNAL"|"NO_RECONCILED_JOURNAL";covered:number;recorded:number;closed:number;periods:RealizedPeriod[];lifetime?:RealizedLifetime|null};
export function checkedRealizedJournal(raw:unknown,now=new Date()):RealizedJournal|null{
 if(!raw||typeof raw!=="object")return null;
 const x=raw as Record<string,unknown>,count=(n:unknown):n is number=>typeof n==="number"&&Number.isSafeInteger(n)&&n>=0&&n<=5000;
 if(x.status!=="PROVISIONAL_RECORDED_JOURNAL"&&x.status!=="PARTIAL_RECORDED_JOURNAL"&&x.status!=="NO_RECONCILED_JOURNAL"||!count(x.covered_identities)||!count(x.recorded_identities)||!count(x.closed_identities)||x.closed_identities>x.covered_identities||x.covered_identities>x.recorded_identities||!Array.isArray(x.periods)||(x.periods.length<2||x.periods.length>100))return null;
 if(x.status!==(x.covered_identities===0?"NO_RECONCILED_JOURNAL":x.covered_identities===x.recorded_identities?"PROVISIONAL_RECORDED_JOURNAL":"PARTIAL_RECORDED_JOURNAL"))return null;
 const date=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit"}).formatToParts(now);
 const year=Number(date.find(p=>p.type==="year")?.value)-(Number(date.find(p=>p.type==="month")?.value)<4?1:0);
 const periods:RealizedPeriod[]=[];
 const first=year-x.periods.length+1;if(first<1969)return null;
 for(const [index,v] of x.periods.entries()){
  if(!v||typeof v!=="object"||v.year!==first+index||!count(v.lot_count))return null;
  const cost=money(v.cost),proceeds=money(v.proceeds),gains=money(v.gains),losses=money(v.losses),net=money(v.net,true);
  if(v.lot_count===0){if([v.cost,v.proceeds,v.gains,v.losses,v.net].some(n=>n!==null))return null;}
  else if(!x.covered_identities||cost===null||proceeds===null||gains===null||losses===null||net===null||Math.abs(proceeds-cost-net)>1||Math.abs(gains-losses-net)>1)return null;
  periods.push({year:v.year,lotCount:v.lot_count,costPaise:cost,proceedsPaise:proceeds,gainsPaise:gains,lossesPaise:losses,netPaise:net});
 }
 let lifetime:RealizedLifetime|null=null;
 if(x.lifetime!==undefined){
  if(!x.lifetime||typeof x.lifetime!=="object")return null;
  const v=x.lifetime as Record<string,unknown>;
  if(!count(v.lot_count)||v.lot_count!==periods.reduce((n,p)=>n+p.lotCount,0))return null;
  const cost=money(v.cost),proceeds=money(v.proceeds),gains=money(v.gains),losses=money(v.losses),net=money(v.net,true);
  if(v.lot_count===0){if([v.cost,v.proceeds,v.gains,v.losses,v.net].some(n=>n!==null))return null;}
  else if(cost===null||proceeds===null||gains===null||losses===null||net===null||Math.abs(proceeds-cost-net)>1||Math.abs(gains-losses-net)>1)return null;
  lifetime={lotCount:v.lot_count,costPaise:cost,proceedsPaise:proceeds,gainsPaise:gains,lossesPaise:losses,netPaise:net};
  // The backend rounds each FY independently, so bound rounding drift rather
  // than requiring equal rounded totals or reconstructing from incomplete FYs.
  for(const key of ["costPaise","proceedsPaise","gainsPaise","lossesPaise","netPaise"] as const){
   if(Math.abs((lifetime[key]??0)-periods.reduce((n,p)=>n+(p[key]??0),0))>periods.length)return null;
  }
 }
 return {status:x.status,covered:x.covered_identities,recorded:x.recorded_identities,closed:x.closed_identities,periods,lifetime};
}

export type JournalCash={recorded:number;excluded:number;dividendRows:number;feeRows:number;dividendsPaise:number|null;feesPaise:number|null;adjustedPaise:number|null};
export function checkedJournalCash(raw:unknown,realized:RealizedJournal|null):JournalCash|null{
 if(!raw||typeof raw!=="object")return null;
 const x=raw as Record<string,unknown>,count=(v:unknown):v is number=>typeof v==="number"&&Number.isInteger(v)&&v>=0&&v<=5000;
 const r=x.recorded_rows,e=x.excluded_rows,d=x.dividend_rows,f=x.fee_rows;
 if(!count(r)||!count(e)||!count(d)||!count(f)||e+d+f!==r)return null;
 const dividends=money(x.dividends),fees=money(x.fees),adjusted=money(x.cash_adjusted_recorded_result,true);
 if(d===0?x.dividends!==null:dividends===null)return null;
 if(f===0?x.fees!==null:fees===null)return null;
 if(x.cash_adjusted_recorded_result!==null){
  const net=realized?.lifetime?.netPaise;
  if(adjusted===null||!r||e||realized?.status!=="PROVISIONAL_RECORDED_JOURNAL"||net===null||net===undefined||Math.abs(adjusted-net-(dividends??0)+(fees??0))>2)return null;
 }
 return {recorded:r,excluded:e,dividendRows:d,feeRows:f,dividendsPaise:dividends,feesPaise:fees,adjustedPaise:adjusted};
}
