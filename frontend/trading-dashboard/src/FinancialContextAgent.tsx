import {useEffect,useRef,useState} from "react";
import AtlasAssistantMark from "./AtlasAssistantMark";
import {day,type Ledger} from "./privateFinance/ledger";
import {financePlan,planTitle,type FinanceStep} from "./financePlan";
import {modelEnabled,modelFinancePlan,safePlannerWords} from "./financeModel";
import {combinedReview,combinedAnswers,combinedTax} from "./unifiedFinanceReview";
import {checkedSips,checkedResearchContext,sipContext,type ResearchContext,type FinanceIntent,type Source,type SipPlan,type PortfolioContext} from "./financialContext";
const money=(p:number|null)=>p===null?"Unavailable":new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"}).format(p/100);
const suggestions=[["review","Review my finances"],["investments","Review my investments"],["sip","Review my SIPs"],["tax","Review my taxes"],["expenses","Review my expenses"],["goals","Plan my goals"]] as const;
export default function FinancialContextAgent({portfolio,onLegacy,active,ledger,onOpen,show}:{portfolio:Source<PortfolioContext>;onLegacy:()=>void;active:boolean;ledger?:Ledger;onOpen?:(id:string)=>void;show?:(paise:number)=>string}){
 const [sips,setSips]=useState<Source<SipPlan[]>>({state:"loading"});
 const [input,setInput]=useState(""),[steps,setSteps]=useState<FinanceStep[]>([]),[notice,setNotice]=useState("");
 const has=(intent:FinanceIntent)=>steps.some(s=>s.kind==="intent"&&s.intent===intent);
 const topic=(name:string)=>steps.some(s=>s.kind==="tool"&&s.request.kind==="guidance"&&s.request.topic===name);
 const request=steps.length===1&&steps[0].kind==="tool"?steps[0].request:null;
 const [research,setResearch]=useState<ResearchContext|null>(null);
 const [planner,setPlanner]=useState(false),[plannerConsent,setPlannerConsent]=useState(false),[planning,setPlanning]=useState(false);
 const planAbort=useRef<AbortController|null>(null);
 useEffect(()=>{if(!active||!ledger){setPlanner(false);setPlannerConsent(false);setPlanning(false);return;}const abort=new AbortController();void modelEnabled(abort.signal).then(v=>{if(!abort.signal.aborted)setPlanner(v);},()=>{if(!abort.signal.aborted)setPlanner(false);});return()=>{abort.abort();planAbort.current?.abort();};},[active,!!ledger]);
 const format=(p:number|null)=>p===null?"Unavailable":show?show(p):money(p);
 useEffect(()=>{
  if(!active){setSips({state:"loading"});setInput("");setSteps([]);setNotice("");return;}
  let closed=false;const controller=new AbortController();let pending=false;
  async function load(){if(pending||closed)return;pending=true;try{
   const response=await fetch("/api/v1/research-workspace/sip-plans",{signal:controller.signal,credentials:"same-origin",cache:"no-store",redirect:"error"});
   if(!response.ok)throw Error("Unavailable");
   const plans=checkedSips(await response.json());if(!closed)setSips({state:"ready",value:plans});
  }catch{if(!closed)setSips({state:"unavailable"});}finally{pending=false;}}
  void load();const timer=window.setInterval(()=>void load(),30000);
  return()=>{closed=true;controller.abort();window.clearInterval(timer);};
 },[active]);
 const p=portfolio.state==="ready"?portfolio.value:null,s=sipContext(sips);
 const showResearch=has("review")||has("investments")||has("tax")||topic("invest")||topic("tax");
 const holdingCount=p?.holdings.length??null;
 const holdingIds=p?p.holdings.map(h=>h.id).sort((a,b)=>a-b).join(","):null;
 useEffect(()=>{
  setResearch(null);
  if(!active||!showResearch||holdingIds===null)return;
  const expected=holdingIds?holdingIds.split(",").map(Number):[];
  let closed=false,pending=false;const controller=new AbortController();
  async function load(){if(closed||pending)return;pending=true;try{
   const response=await fetch("/api/v1/portfolio/review",{signal:controller.signal,credentials:"same-origin",cache:"no-store",redirect:"error"});
   if(!response.ok)throw Error("Unavailable");const raw=await response.json();
   if(!closed)setResearch(checkedResearchContext(raw,expected));
  }catch{if(!closed)setResearch(null);}finally{pending=false;}}
  void load();const interval=window.setInterval(()=>void load(),60000);
  return()=>{closed=true;controller.abort();window.clearInterval(interval);};
 },[active,showResearch,holdingIds]);
 const currentResearch=research&&holdingCount===research.holdingCount&&holdingIds===research.holdingIds&&Date.now()-Date.parse(research.generatedAt)<=300000?research:null;
 const showTax=has("tax")||topic("tax");
 const showPortfolio=showResearch;
 const showSip=has("review")||has("sip")||has("investments")||has("goals");
 function select(value:FinanceIntent){planAbort.current?.abort();setPlanning(false);setSteps([{kind:"intent",intent:value}]);setNotice("");setInput("");}
 async function ask(){
  if(!active||planning)return;
  const raw=input,plan=financePlan(raw,day(),request);setInput("");setNotice("");
  if(plan){if(!ledger&&plan.some(s=>s.kind==="tool")){setNotice("Unlock your financial records to use those calculations.");return;}setSteps(plan);return;}
  if(!ledger||!planner||!plannerConsent||!safePlannerWords(raw)){setNotice("I could not safely map every part of that question to a supported financial tool. Try a review, an expense question, tax, or goal planning.");return;}
  planAbort.current?.abort();const abort=new AbortController();planAbort.current=abort;setPlanning(true);
  try{const result=await modelFinancePlan(raw,abort.signal);if(abort.signal.aborted)return;if(result.length)setSteps(result);else setNotice("The isolated planner could not identify a supported financial calculation.");}
  catch{if(!abort.signal.aborted)setNotice("The isolated model is unavailable or rejected the plan. Your existing financial tools remain available.");}
  finally{if(planAbort.current===abort)setPlanning(false);}
 }
 const month=day().slice(0,7);
 const rawAnswers=ledger?steps.flatMap(s=>{
  if(s.kind==="tool")return combinedAnswers(s.request,ledger,portfolio,sips,day(),currentResearch?.realized??null);
  switch(s.intent){
   case "review":return [...combinedReview(ledger,portfolio,sips),...combinedAnswers({kind:"tools",queries:[{tool:"health",month,category:null}]},ledger,portfolio,sips)];
   case "tax":return combinedTax(ledger,day(),currentResearch?.realized??null);
   case "expenses":return combinedAnswers({kind:"tools",queries:[{tool:"spending",month,category:null},{tool:"comparison",month,category:null}]},ledger,portfolio,sips);
   case "goals":return combinedAnswers({kind:"tools",queries:[{tool:"goals",month,category:null},{tool:"saving",month,category:null}]},ledger,portfolio,sips);
   case "investments":return combinedReview(ledger,portfolio,sips);
   default:return [];
  }
 }):[];
 const answers=rawAnswers.filter((a,i)=>rawAnswers.findIndex(b=>JSON.stringify(b)===JSON.stringify(a))===i);
 return <section className="atlas-context-agent" aria-label="Unified financial intelligence">
  <div className="atlas-context-intro"><AtlasAssistantMark/><h2>How can I help with your financial life?</h2><p>Your existing ATLAS holdings and saved SIP plans are available directly, without a file transfer.</p></div>
  <form className="atlas-context-composer" onSubmit={e=>{e.preventDefault();void ask();}}><input aria-label="Ask about your financial life" value={input} onChange={e=>setInput(e.target.value)} placeholder="Ask about your finances…" maxLength={180} autoComplete="off"/><button type="submit" disabled={!input.trim()||planning}>{planning?"Planning…":"Ask ↑"}</button></form>
  <div className="atlas-context-prompts">{suggestions.map(([id,label])=><button type="button" key={id} aria-pressed={has(id)} onClick={()=>select(id)}>{label}</button>)}</div>
  {planner&&ledger&&<label className="pf-inline"><input type="checkbox" checked={plannerConsent} onChange={e=>{setPlannerConsent(e.target.checked);if(!e.target.checked){planAbort.current?.abort();setPlanning(false);}}}/> Allow isolated model to interpret supported financial wording. No balances, holdings, identifiers or arbitrary private prompts are sent.</label>}
  {notice&&<p role="status">{notice}</p>}
  {steps.length>0&&<div className="atlas-context-response" aria-live="polite"><h3>{planTitle(steps)}</h3>
   {showPortfolio&&<section><h4>Existing ATLAS investments</h4>{p?<><dl><div><dt>Recorded positions</dt><dd>{p.holdings.length}</dd></div><div><dt>Recorded invested amount</dt><dd>{format(p.costPaise)}</dd></div><div><dt>Recorded portfolio value</dt><dd>{format(p.marketPaise)}</dd></div><div><dt>Unrealized P&amp;L (not taxable realized gains)</dt><dd>{format(p.unrealizedPaise)}</dd></div></dl>{p.freshness!=="dated"&&<p>Some valuations are stale or undated. Do not treat this as live value.</p>}{p.unpriced>0&&<p>{p.unpriced} positions lack a valuation. Total market value is withheld.</p>}{p.allocation&&<p>Equity {format(p.allocation.equity)} · Mutual funds {format(p.allocation.fund)}</p>}{has("investments")&&<details><summary>Recorded holdings</summary><ul>{p.holdings.map(h=><li key={h.id}>{h.symbol} · {format(h.market_value===null?null:Math.round(h.market_value*100))}</li>)}</ul></details>}</>:<p>{portfolio.state==="loading"?"Loading existing portfolio…":"Portfolio unavailable or inconsistent. No totals inferred."}</p>}</section>}
   {showResearch&&<section><h4>Existing Portfolio Doctor research</h4>{research&&holdingCount===research.holdingCount&&holdingIds===research.holdingIds&&Date.now()-Date.parse(research.generatedAt)<=300000?<><dl><div><dt>Holdings requiring attention</dt><dd>{research.attentionCount}</dd></div><div><dt>Holdings with evidence gaps</dt><dd>{research.dataGapCount}</dd></div><div><dt>Reassessment candidates</dt><dd>{research.reassessCount??"Unavailable"}</dd></div></dl><p>Opportunity qualification: {research.opportunityStatus?.toLowerCase().replace(/_/g," ")??"Not available"}. As of {new Date(research.generatedAt).toLocaleString("en-IN")}. These are existing research findings, not new trade instructions.</p><p>Journal evidence: {research.journalReconciled===null?"Unavailable":research.journalReconciled+" of "+research.holdingCount+" current holdings provisionally reconciled"}. This is not verified taxable capital gains.</p></>:<p>Current research evidence unavailable or still loading; no recommendation is inferred.</p>}</section>}
   {showResearch&&<section><h4>Lifetime recorded investment P&amp;L</h4>{currentResearch?.realized?.lifetime?<><dl><div><dt>Gross realized gains</dt><dd>{format(currentResearch.realized.lifetime.gainsPaise)}</dd></div><div><dt>Gross realized losses</dt><dd>{format(currentResearch.realized.lifetime.lossesPaise)}</dd></div><div><dt>Recorded realized net</dt><dd>{format(currentResearch.realized.lifetime.netPaise)}</dd></div><div><dt>Current unrealized P&amp;L</dt><dd>{format(p?.unrealizedPaise??null)}</dd></div></dl><p>{currentResearch.realized.covered} of {currentResearch.realized.recorded} recorded journal identities covered, including {currentResearch.realized.closed} closed positions.</p><details><summary>All recorded financial years</summary><dl>{currentResearch.realized.periods.map(row=><div key={row.year}><dt>FY {row.year}–{String(row.year+1).slice(-2)}</dt><dd>{format(row.netPaise)}</dd></div>)}</dl></details><p>Provisional gross FIFO results for reconciled recorded sales only. Corporate actions and unrecorded broker history are not included; no verified lifetime net return or taxable gain is implied.</p>{currentResearch.journalCash&&<><dl><div><dt>Separately recorded dividends</dt><dd>{format(currentResearch.journalCash.dividendsPaise)}</dd></div><div><dt>Separately recorded fees</dt><dd>{format(currentResearch.journalCash.feesPaise)}</dd></div><div><dt>Cash-adjusted recorded sales result</dt><dd>{format(currentResearch.journalCash.adjustedPaise)}</dd></div></dl><p>{currentResearch.journalCash.excluded} of {currentResearch.journalCash.recorded} journal cash rows excluded. Only separate attributable recorded cash rows are included; do not add private ledger receipts or charges again. Missing rows do not establish completeness.</p></>}</>:<p>Lifetime evidence unavailable; missing trades do not mean zero gains or losses.</p>}</section>}
   {showSip&&<section><h4>Saved SIP commitments</h4>{s?<><dl><div><dt>Active plans</dt><dd>{s.active.length}</dd></div><div><dt>Planned monthly contribution</dt><dd>{format(s.monthlyPaise)}</dd></div><div><dt>Earliest saved installment</dt><dd>{s.next??"None recorded"}</dd></div></dl><p>Saved plans are not proof of executed payments; they are not added to current wealth.</p>{has("sip")&&<details><summary>Active SIP plans</summary><ul>{s.active.map(plan=><li key={plan.id}>{plan.scheme_name} · {format(Math.round(plan.monthly_amount*100))}/month</li>)}</ul></details>}</>:<p>{sips.state==="loading"?"Loading saved SIPs…":"Saved SIPs unavailable. Monthly commitments unknown."}</p>}</section>}
   {showTax&&<section><h4>Recorded investment sales · tax evidence</h4>{currentResearch?.realized?<><p>{currentResearch.realized.covered} of {currentResearch.realized.recorded} recorded journal identities covered, including {currentResearch.realized.closed} fully sold positions. Provisional journal evidence, not certified tax lots.</p>{currentResearch.realized.periods.slice(-2).map(p=><div key={p.year}><h5>Financial year {p.year}–{String(p.year+1).slice(-2)}</h5><dl><div><dt>Recorded sale proceeds</dt><dd>{format(p.proceedsPaise)}</dd></div><div><dt>Recorded FIFO cost</dt><dd>{format(p.costPaise)}</dd></div><div><dt>Gross realized gains</dt><dd>{format(p.gainsPaise)}</dd></div><div><dt>Gross realized losses</dt><dd>{format(p.lossesPaise)}</dd></div><div><dt>Recorded net result</dt><dd>{format(p.netPaise)}</dd></div></dl></div>)}</>:<p>Current realized journal evidence unavailable. No gain or tax inferred.</p>}<p>Do not add these results to separately recorded redemptions: the same sale may appear in both. Verify adjustments, charges, statutory cost basis, applicable sections and loss eligibility before filing. Unrealized P&amp;L is not realized gain.</p>{onOpen&&<button type="button" onClick={()=>onOpen("pf-guidance")}>Review taxable income and filing steps</button>}</section>}
   {answers.map((a,i)=><section key={i}><h4>{a.title}</h4><dl>{a.rows.map((row,j)=><div key={j}><dt>{row.label}</dt><dd>{row.amount===undefined?row.text:format(row.amount)}</dd></div>)}</dl><p>{a.note}</p>{onOpen&&<button type="button" onClick={()=>onOpen(a.action??(a.workspace==="wealth"?"pf-wealth":a.workspace==="money"?"pf-money":"pf-intelligence"))}>Explore details</button>}</section>)}
   {!ledger&&<section><h4>Connect your financial records</h4><p>Unlock or migrate the existing encrypted ledger to combine expenses, other assets, liabilities, tax facts and goals with this portfolio. A full financial assessment is unavailable until then.</p><button type="button" onClick={onLegacy}>Open financial records (test data only)</button></section>}
  </div>}
  <small>Integrated preview · verified tool contracts · optional isolated model · no external AI or financial execution. New finance records are synthetic only.</small>
  {ledger&&onOpen?<div className="atlas-context-prompts">{([["pf-money","Money activity"],["pf-wealth","Other assets & goals"],["pf-guidance","Tax & guidance"],["pf-capture","Payment sources"],["pf-invest","Investment planning"],["pf-notifications","Notifications"]] as const).map(([id,label])=><button type="button" key={id} onClick={()=>onOpen(id)}>{label}</button>)}</div>:<button type="button" className="secondary" onClick={onLegacy}>Connect financial records</button>}
 </section>;
}
