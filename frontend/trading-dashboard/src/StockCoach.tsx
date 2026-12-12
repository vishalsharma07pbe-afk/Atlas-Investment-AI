import {WorkspaceFilters,ReportDialog} from "./WorkspaceUI";
import {useEffect,useId,useRef,useState} from "react";
import {OPEN_STOCK_EVENT,takePendingStock} from "./stockLink";
import {CoverageMeter,finite,fmt} from "./ResearchVisuals";
import {MixBar} from "./PortfolioMixMap";
import {MANDATE_ENDPOINT} from "./coachSession";
import {recoveringPolling} from "./visiblePolling";
import OwnerCapitalPlan from "./OwnerCapitalPlan";
import StockPriceHistory from "./StockPriceHistory";
import StockAveraging from "./StockAveraging";
import {StockEvents,StockEvidence,StockFinancials,StockOutlook,StockOwnership,StockPeers,StockPriceRoadmap,StockRevisions} from "./StockResearchPanels";
import {
 CHECKPOINTS,DECISION_ROUTE,DECISION_SCOPE,RESEARCH_ROUTE,actionLabel,activeDecision,dateLabel,
 exactPercent,matchesPlan,money,object,percent,pnl,reason,request,rows,supportedAction,text,title,verifiedMark,words,
 type Data,type Decisions,type Holding,type MandateSummary,type Plan,type Research,
} from "./heldStockCoach";
import "./stock-coach.css";

const TOOLS=[
 ["prices","Price roadmap"],["average","Averaging"],["outlook","Outlook"],
 ["financials","Financials and business"],["ownership","Ownership and governance"],["peers","Sector and peers"],
 ["events","Announcements and news"],["evidence","Reasoning and sources"],["history","Previous decisions"],
] as const;
type Tool=typeof TOOLS[number][0];
type Load<T>=T|null|undefined;
const isWait=(p?:Plan)=>!supportedAction(p)||supportedAction(p)==="INSUFFICIENT_EVIDENCE";
const tone=(p?:Plan)=>!isWait(p)&&p?.primary_action==="HOLD_MONITOR"?"steady":"review";
const delta=(n:unknown)=>finite(n)&&n!==0?n>0?"positive":"negative":"";
const thesisText:Record<string,string>={
 IMPROVING:"Improving",STABLE:"Stable",WEAKENING:"Weakening",INVALIDATED:"Thesis under review",
 INSUFFICIENT_EVIDENCE:"Insufficient evidence",
};
function EquityMetrics({report}:{report:Research}){
 const s=report.summary;
 return <dl className="stock-coach-metrics" aria-label="Equity portfolio totals">
  {([
   ["Invested",money(s.invested_inr),s.costed_count,"with recorded costs"],
   ["Current value",money(s.verified_market_value_inr),s.priced_count,"with verified prices"],
   ["Unrealized P&L",pnl(s.covered_unrealized_pl_inr),s.pnl_count,"with covered P&L",delta(s.covered_unrealized_pl_inr)],
   ["Day change",pnl(s.covered_day_change_inr),s.day_change_count,"with comparable closes",delta(s.covered_day_change_inr)],
  ] as const).map(([label,value,count,context,color])=><div key={label}>
   <dt>{label}</dt><dd className={color}>{value}</dd>
   {finite(count)&&<small>{count} of {report.holdings.length} {context}</small>}
  </div>)}
 </dl>;
}

function StockCapital({current,mandate}:{current?:Data;mandate:Load<MandateSummary>}){
 const [editor,setEditor]=useState(false);
 const eligible=mandate?.active===true&&mandate.availability!=="MANDATE_INVALID_OR_EXPIRED";
 const missing=current?.cash_status==="OWNER_MANDATE_REQUIRED"||mandate?.active===false||mandate?.availability==="MANDATE_INVALID_OR_EXPIRED";
 return <ReportDialog className="stock-coach-capital" title={<><span>Cash and risk limits</span><small>{missing?"Mandate needed":finite(current?.spendable_cash_inr)?"Review available capital":"Funding status unavailable"}</small></>}>
  <dl className="stock-coach-facts">
   {([
    ["Recorded cash",eligible?mandate?.mandate?.cash:undefined],["Cash reserve",eligible?mandate?.mandate?.reserve:undefined],
    ["Available after reserves and commitments",current?.spendable_cash_inr],["Allocated to equity plans",current?.allocated_cash_inr],
    ["Still unallocated",current?.unallocated_cash_inr],["Modeled downside limit",current?.modeled_incremental_risk_budget_inr],
    ["Modeled downside used",current?.allocated_risk_inr],
   ] as const).map(([label,value])=><div key={label}><dt>{label}</dt><dd>{money(value)}</dd></div>)}
  </dl>
  {missing&&<p>A cash and risk mandate is optional. Set one to make portfolio-wide allocation checks possible.</p>}
  {!missing&&text(current?.cash_status)&&<p>{words(current?.cash_status)}</p>}
  <button type="button" className="stock-coach-secondary" aria-expanded={editor} onClick={()=>setEditor(!editor)}>
   {editor?"Close mandate settings":missing?"Configure capital mandate":"Open capital mandate"}
  </button>
  {editor&&<OwnerCapitalPlan/>}
 </ReportDialog>;
}

function StockOverview({report,plans,priorities,select,decisions,mandate}:{report:Research;plans:Map<number,Plan>;priorities:Holding[];select:(id:number)=>void;decisions:Load<Decisions>;mandate:Load<MandateSummary>}){
 const all=report.holdings;
 const count=all.length;
 const coverage=all.filter(h=>supportedAction(plans.get(h.id))&&!isWait(plans.get(h.id))).length;
 const pending=all.filter(h=>!supportedAction(plans.get(h.id))).length;
 const wait=all.filter(h=>supportedAction(plans.get(h.id))==="INSUFFICIENT_EVIDENCE").length;
 const hold=all.filter(h=>supportedAction(plans.get(h.id))==="HOLD_MONITOR").length;
 const fiscal=report.coverage?.annual;
 const groups=([
  ["Needs review",coverage-hold,"#aa692a"],["Hold and monitor",hold,"var(--accent)"],
  ["Needs evidence",wait,"#68718c"],["Plan unavailable",pending,"#9aa3ab"],
 ] as const).filter(([,n])=>n>0);
 const largest=all.reduce<Holding|undefined>((top,h)=>finite(h.equity_weight_pct)&&
  (!top||(finite(top.equity_weight_pct)&&h.equity_weight_pct>top.equity_weight_pct))?h:top,undefined);
 const active=activeDecision(decisions)?decisions?.portfolio:undefined;
 const sectors=rows(active?.sector_exposures).slice(0,3);
 return <div className="stock-coach-overview" aria-label="Equity portfolio health">
  <div className="stock-coach-overview-columns">
   <section><h3>Portfolio health</h3>
    {count>0&&<MixBar title="Holdings by assessment" showPercent={false} colors={groups.map(([, ,color])=>color)} slices={groups.map(([label,n])=>({
     label:label+" · "+n,percent:n/count*100,known:label!=="Plan unavailable",
    }))}/>}
    <div className="stock-coach-coverage">
     <CoverageMeter label="Verified prices" value={Number(report.summary.priced_count)} total={count}/>
     {fiscal&&<CoverageMeter label="Annual financial evidence" value={(fiscal.FRESH??0)+(fiscal.PARTIAL??0)} total={count}/>}
     <CoverageMeter label="Supported assessments" value={coverage} total={count}/>
    </div>
   </section>
   <section><h3>What needs attention</h3>
    {priorities.length?<ol className="stock-coach-priorities">{priorities.slice(0,3).map(h=><li key={h.id}>
     <button type="button" onClick={()=>select(h.id)}><strong>{title(h)}</strong><small>{actionLabel(h,plans.get(h.id))}</small><span aria-hidden="true">›</span></button>
    </li>)}</ol>:<p>{pending?"Some stock plans are unavailable.":"No urgent stock review is currently supported."}</p>}
    {wait>0&&<small>{wait} {wait===1?"holding needs":"holdings need"} more evidence for a decision.</small>}
   </section>
  </div>
  <div className="stock-coach-concentration">
   <strong>Largest holding</strong>
   {largest?<span>{title(largest)} · {exactPercent(largest.equity_weight_pct)} of priced equity</span>:<span>Concentration unavailable</span>}
   {sectors.map((s,i)=><small key={i}>{text(s.sector)??"Unclassified sector"} · {exactPercent(s.weight_of_priced_equities_pct)}</small>)}
  </div>
  <StockCapital current={active} mandate={mandate}/>
 </div>;
}

function StockDetail({holding,plan,revisions,goBack,focusRef}:{holding:Holding;plan?:Plan;revisions:NonNullable<Decisions["previous_revisions"]>;goBack:()=>void;focusRef:React.RefObject<HTMLHeadingElement|null>}){
 const [tool,setTool]=useState<Tool|null>(null);
 const selection=useRef<HTMLButtonElement|null>(null);
 const panelRef=useRef<HTMLElement>(null);
 const panelId=useId();
 useEffect(()=>{
  if(tool){panelRef.current?.focus({preventScroll:true});panelRef.current?.scrollIntoView?.({block:"nearest"});}
 },[tool]);
 const a=supportedAction(plan);
 const checkpoint=text(plan?.checkpoint?.next_event);
 const confidence=text(plan?.confidence?.business_quality);
 const priceDate=dateLabel(holding.price_evidence?.as_of);
 const thesis=plan?.thesis?.state;
 const priceName=holding.price_evidence?.basis==="LIVE_QUOTE"?"Live quote":holding.price_evidence?.basis==="RECENT_PROVIDER_LAST_TRADE"?"Recent trade":"Verified close";
 function closePanel(){
  setTool(null);
  selection.current?.focus();
 }
 const panel=tool==="prices"?<StockPriceRoadmap holding={holding} plan={plan}/>:
  tool==="average"?<StockAveraging holding={holding} baseline={object(plan?.averaging?.no_addition_baseline)}/>:
  tool==="outlook"?<StockOutlook holding={holding} plan={plan}/>:
  tool==="financials"?<StockFinancials holding={holding} plan={plan}/>:
  tool==="ownership"?<StockOwnership holding={holding}/>:
  tool==="peers"?<StockPeers holding={holding} plan={plan}/>:
  tool==="events"?<StockEvents holding={holding} plan={plan}/>:
  tool==="evidence"?<StockEvidence holding={holding} plan={plan}/>:
  tool==="history"?<StockRevisions holding={holding} revisions={revisions}/>:null;
 return <article className="stock-coach-detail" aria-label="Selected stock">
  <button className="stock-coach-back stock-coach-secondary" type="button" onClick={goBack}>‹ Back to holdings</button>
  <header className="stock-coach-stock-head">
   <div><h3 ref={focusRef} tabIndex={-1}>{title(holding)}</h3><small>{holding.recorded_symbol}{holding.exchange&&" · "+holding.exchange}</small></div>
   <div><strong>{money(verifiedMark(holding))}</strong><small>{finite(verifiedMark(holding))?priceName+(priceDate?" · "+priceDate:""):"Current price unavailable"}</small></div>
  </header>
  <section className="stock-coach-action" aria-label="Next best move">
   <small>Next best move</small>
   <h4>{actionLabel(holding,plan)}</h4>
   <p className="coach-why">{a&&plan?reason(plan):holding.instrument_id==null?
    "Confirm the exact listing before relying on company research.":"A current verified decision is unavailable."}</p>
   <div className="stock-coach-action-foot">
    <span><strong>Business</strong> {thesisText[thesis??""]??"Unavailable"}{confidence&&" · "+words(confidence)+" confidence"}</span>
    <span><strong>Next check</strong> {(checkpoint&&CHECKPOINTS[checkpoint])||"After verified evidence refreshes"}</span>
   </div>
  </section>
  <dl className="stock-coach-position" aria-label="Your stock position">
   <div><dt>Quantity</dt><dd>{fmt(holding.quantity,4)}</dd></div>
   <div><dt>Average purchase price</dt><dd>{finite(holding.average_cost)&&holding.average_cost>0?money(holding.average_cost):"Unavailable"}</dd></div>
   <div><dt>Unrealized P&L</dt><dd className={delta(holding.unrealized_pl_inr)}><span>{pnl(holding.unrealized_pl_inr)}</span>{finite(holding.unrealized_return_pct)&&<small>{percent(holding.unrealized_return_pct)}</small>}</dd></div>
  </dl>
  <StockPriceHistory holding={holding}/>
  <section className="stock-coach-tools" aria-label="Stock research tools">
   <h4>Explore this stock</h4>
   <div className="stock-coach-tool-buttons">
    {TOOLS.map(([key,label])=><button key={key} className="stock-coach-secondary" type="button"
     aria-expanded={tool===key} aria-controls={tool===key?panelId:undefined}
     onClick={e=>{selection.current=e.currentTarget;setTool(tool===key?null:key);}}>{label}</button>)}
   </div>
   {tool&&<section key={tool} ref={panelRef} tabIndex={-1} className="stock-coach-tool" id={panelId} aria-labelledby={panelId+"-title"} onKeyDown={e=>{if(e.key==="Escape"){e.stopPropagation();closePanel()}}}>
    <header><h4 id={panelId+"-title"}>{TOOLS.find(([k])=>k===tool)?.[1]}</h4><button type="button" className="stock-coach-secondary" onClick={closePanel}>Close</button></header>
    {panel}
   </section>}
  </section>
 </article>;
}

export default function StockCoach({revision}:{revision:number}){
 const [research,setResearch]=useState<Load<Research>>();
 const [decisions,setDecisions]=useState<Load<Decisions>>();
 const [mandate,setMandate]=useState<Load<MandateSummary>>();
 const [retry,setRetry]=useState(0);
 const [search,setSearch]=useState("");
 const [sort,setSort]=useState("name");
 const [selectedId,setSelectedId]=useState<number|null>(null);
 const [now,setNow]=useState(()=>Date.now());
 const detailHead=useRef<HTMLHeadingElement>(null);
 const listSearch=useRef<HTMLInputElement>(null);
 const focus=useRef<"detail"|"list"|null>(null);
 const refresh=revision+":"+retry;
 const [loaded,setLoaded]=useState("");
 useEffect(()=>recoveringPolling(async signal=>{
  const amounts=request<Research>(RESEARCH_ROUTE,signal).catch(()=>null).then(result=>{
   const available=result?.scope==="OWNER_LOCAL_HELD_EQUITY_ONLY"&&Array.isArray(result.holdings);
   if(!signal.aborted)setResearch(available?result:null);
   return available;
  });
  const decision=request<Decisions>(DECISION_ROUTE,signal).catch(()=>null).then(result=>{
   const available=result?.scope===DECISION_SCOPE;
   if(!signal.aborted){setDecisions(available?result:null);setLoaded(refresh);setNow(Date.now());}
   return available;
  });
  return (await Promise.all([amounts,decision])).every(Boolean);
 },60_000),[refresh]);
 useEffect(()=>recoveringPolling(async signal=>{
  const result=await request<MandateSummary>(MANDATE_ENDPOINT,signal).catch(()=>null);
  if(!signal.aborted)setMandate(result);
  return result!==null;
 },60_000),[refresh]);
 useEffect(()=>{
  const expires=Date.parse(decisions?.expires_at??"");
  if(!Number.isFinite(expires)||expires<=Date.now())return;
  const timer=window.setTimeout(()=>setNow(Date.now()),Math.min(2_147_483_647,expires-Date.now()+10));
  return ()=>window.clearTimeout(timer);
 },[decisions]);
 const holdings=research?.holdings??[];
 const selected=holdings.find(h=>h.id===selectedId);
 const planCurrent=loaded===refresh&&activeDecision(decisions,now);
 const candidates=planCurrent?decisions?.holdings??[]:[];
 const byId=new Map(candidates.map(p=>[p.holding_id,p]));
 const plans=new Map<number,Plan>();
 for(const h of holdings){
  const p=byId.get(h.id);
  if(p&&matchesPlan(h,p)&&supportedAction(p))plans.set(h.id,p);
 }
 const holdingsById=new Map(holdings.map(h=>[h.id,h]));
 const priorities=candidates.flatMap(p=>{
  const h=holdingsById.get(p.holding_id);
  return h&&plans.has(h.id)&&!isWait(p)&&p.primary_action!=="HOLD_MONITOR"?[h]:[];
 });
 const priority=new Map(candidates.map((p,i)=>[p.holding_id,i]));
 const ordered=holdings.filter(h=>(title(h)+" "+h.recorded_symbol).toLowerCase().includes(search.trim().toLowerCase())).sort((a,b)=>{
  const measure=sort==="return"?"unrealized_return_pct":"equity_weight_pct";
  return (sort==="attention"?(priority.get(a.id)??Infinity)-(priority.get(b.id)??Infinity):
   sort==="name"?0:(b[measure]??-Infinity)-(a[measure]??-Infinity))||title(a).localeCompare(title(b));
 });
 useEffect(()=>{
  if(focus.current==="detail"&&selected){
   detailHead.current?.focus({preventScroll:true});
   detailHead.current?.scrollIntoView?.({block:"nearest"});
  }else if(focus.current==="list"){
   listSearch.current?.focus({preventScroll:true});
   listSearch.current?.scrollIntoView?.({block:"nearest"});
  }
  focus.current=null;
 },[selectedId,selected]);
 function select(id:number){if(id!==selectedId)focus.current="detail";setSelectedId(id)}
 useEffect(()=>{
  const open=()=>{
   if(!research)return;                                       // keep the request until holdings exist
   const symbol=takePendingStock();
   const match=symbol?holdings.find(h=>(h.recorded_symbol||"").toUpperCase()===symbol):undefined;
   if(match){focus.current="detail";setSelectedId(match.id);}
  };
  open();                                                    // a notification may have asked before this panel finished loading
  window.addEventListener(OPEN_STOCK_EVENT,open);
  return ()=>window.removeEventListener(OPEN_STOCK_EVENT,open);
 },[research]);
 function back(){focus.current="list";setSelectedId(null)}
 return <section className="panel glass stock-coach" aria-label="Stock Coach" data-selection={selected?"stock":"portfolio"}>
  <header className="stock-coach-header">
   <div><h2>Stock Coach</h2><p>Understand the shares you own and what to watch next.</p></div>
   {research&&<span className="stock-coach-stock-count">{holdings.length} {holdings.length===1?"stock":"stocks"}</span>}
  </header>
  {!research&&research!==null&&<p role="status">Loading your equity portfolio…</p>}
  {research===null&&<p role="alert">Equity research is unavailable. <button type="button" className="stock-coach-secondary" onClick={()=>setRetry(x=>x+1)}>Retry</button></p>}
  {research&&<>
   <div className="stock-coach-top"><EquityMetrics report={research}/><small>Unrealized P&L excludes dividends, fees and tax.</small></div>
   {holdings.length===0?<p>There are no equity holdings in your portfolio yet.</p>:<div className="stock-coach-workspace">
    <aside className="stock-coach-sidebar" aria-label="Equity holdings">
     <h3>Your holdings</h3>
     <div className="stock-coach-search">
      <input type="search" ref={listSearch} aria-label="Search stock holdings" placeholder="Search stocks" value={search} onChange={e=>setSearch(e.target.value)}/>
      <WorkspaceFilters label="Sort stock holdings" options={[{id:"name",label:"Name"},{id:"attention",label:"Attention"},{id:"weight",label:"Weight"},{id:"return",label:"Return"}]} value={sort} onChange={setSort}/>
     </div>
     {ordered.length===0&&<p>No stocks match your search.</p>}
     <ul className="stock-coach-holdings">
      {ordered.map(h=><li key={h.id}><button type="button" aria-current={h.id===selected?.id?"true":undefined} onClick={()=>select(h.id)}>
       <span className="stock-coach-holding-title"><strong>{title(h)}</strong><small>{h.recorded_symbol}</small></span>
       <span className="stock-coach-holding-price"><strong>{money(verifiedMark(h))}</strong><small className={delta(h.unrealized_return_pct)}>{percent(h.unrealized_return_pct)}</small></span>
       <span className={"stock-coach-holding-status "+tone(plans.get(h.id))}>● {actionLabel(h,plans.get(h.id))}</span>
      </button></li>)}
     </ul>
    </aside>
    <div className="stock-coach-content">
     {!selected&&<StockOverview report={research} plans={plans} priorities={priorities} select={select} decisions={planCurrent?decisions:null} mandate={mandate}/>}
     {selected&&<StockDetail key={[selected.id,selected.instrument_id,selected.quantity,selected.average_cost].join(":")} holding={selected} plan={plans.get(selected.id)} revisions={decisions?.previous_revisions??[]} goBack={back} focusRef={detailHead}/>}
    </div>
   </div>}
   {!planCurrent&&holdings.length>0&&<p className="stock-coach-status" role="status">{loaded!==refresh||decisions===undefined?"Checking the latest decisions…":
    decisions===null?"Current decisions are unavailable. Your verified position data is shown separately.":
    "Decision plans are out of date or being refreshed. Only current verified plans show an action."}</p>}
  </>}
 </section>;
}
