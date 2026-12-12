import {WorkspaceChoicePicker} from "./WorkspaceUI";
import {useEffect,useState,type ReactNode} from "react";
import {finite,fmt,ObservationChart} from "./ResearchVisuals";
import {
 ACTIONS,DECISION_ROUTE,DECISION_SCOPE, dateLabel,domain,evidenceStatus,exactPercent,money,object,
 percent,pnl,request,rows,sourceLink,strings,text,usable,verifiedMark,words,
 type Data,type Evidence,type Holding,type Plan,type Revision,
} from "./heldStockCoach";

function Source({url,label}:{url:unknown;label:string}){
 const href=sourceLink(url);
 return href?<a href={href} target="_blank" rel="noreferrer">{label}</a>:null;
}
function Facts({items}:{items:[string,ReactNode][]}){
 return <dl className="stock-coach-facts">{items.map(([label,value])=><div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}
function EvidenceBlock({label,evidence,children}:{label:string;evidence?:Evidence;children:ReactNode}){
 const date=dateLabel(evidence?.as_of);
 return <section className="stock-coach-evidence">
  <header><h4>{label}</h4><small>{evidenceStatus(evidence?.status)}{date&&" · "+date}</small></header>
  {usable(evidence)?children:<p>{evidence?.status==="STALE"?"This evidence needs a refresh.":evidence?.status==="WITHHELD"?
   "The source evidence needs reconciliation or validation.":"No current verified observations are available."}</p>}
  <Source url={evidence?.source} label="Open source"/>
 </section>;
}
const positiveNumber=(n:unknown):n is number=>finite(n)&&n>0;
function reportedValue(value:unknown,unit:unknown){
 if(!finite(value))return "Unavailable";
 if(unit==="PERCENT")return exactPercent(value);
 if(unit==="RATIO")return fmt(value)+"×";
 if(unit==="INR_CRORE")return money(value)+" cr";
 return fmt(value);
}
function band(value:unknown){
 const b=object(value);
 return positiveNumber(b.lower_inr)&&positiveNumber(b.upper_inr)&&b.upper_inr>=b.lower_inr&&text(b.method)
  ?[b.lower_inr,b.upper_inr] as const:undefined;
}
const bandLabel=(b:readonly number[]|undefined)=>b?money(b[0])+" to "+money(b[1]):"Withheld";

export function StockPriceRoadmap({holding,plan}:{holding:Holding;plan?:Plan}){
 const history=domain(holding,"history"),technical=domain(holding,"technical");
 const pricePlan=object(plan?.price_plan),outlook=object(plan?.outlook);
 const freshTiming=history?.status==="FRESH"&&technical?.status==="FRESH"&&holding.price_evidence?.status==="FRESH";
 const observations=object(pricePlan.technical_observations);
 const current=verifiedMark(holding);
 const monitoring=freshTiming&&observations.kind==="MONITORING_ONLY";
 const support=monitoring?observations.support_inr:undefined;
 const resistance=monitoring?observations.resistance_inr:undefined;
 const reviewedValue=outlook.status==="REVIEWED_CONDITIONAL_SCENARIOS"&&outlook.model_agreement===true;
 const entry=freshTiming&&reviewedValue&&pricePlan.status==="CONDITIONAL_ENTRY_RANGE"?band(pricePlan.entry):undefined;
 const target=freshTiming&&reviewedValue&&["CONDITIONAL_PROFIT_REVIEW","COST_RECOVERY_OR_EXPOSURE_REVIEW"].includes(String(pricePlan.target_review_kind))
  ?band(pricePlan.target):undefined;
 const watched=monitoring?observations.threshold_inr:undefined;
 const marks=[
  {name:"Purchase average",lo:holding.average_cost,hi:holding.average_cost,kind:"reference"},
  {name:"Current price",lo:current,hi:current,kind:"current"},
  {name:"Observed support",lo:support,hi:support,kind:"observed"},
  {name:"Observed resistance",lo:resistance,hi:resistance,kind:"observed"},
  {name:"Qualified entry range",lo:entry?.[0],hi:entry?.[1],kind:"conditional"},
  {name:pricePlan.target_review_kind==="COST_RECOVERY_OR_EXPOSURE_REVIEW"?"Cost recovery or exposure review range":"Conditional target range",lo:target?.[0],hi:target?.[1],kind:"conditional"},
 ];
 const prices=marks.flatMap(m=>[m.lo,m.hi]).filter(positiveNumber);
 const low=Math.min(...prices),span=Math.max(...prices)-low;
 return <>
  {prices.length>1&&span>0&&<ul className="stock-coach-roadmap" aria-label="Relative positions of available price levels">
   {marks.filter(m=>positiveNumber(m.lo)&&positiveNumber(m.hi)).map(m=><li key={m.name}>
    <span>{m.name}</span><div className="stock-coach-roadmap-track" aria-hidden="true"><i className={m.kind}
     style={{left:((m.lo as number)-low)/span*100+"%",width:((m.hi as number)-(m.lo as number))/span*100+"%"}}/></div>
    <strong>{m.lo===m.hi?money(m.lo):bandLabel([m.lo as number,m.hi as number])}</strong>
   </li>)}
  </ul>}
  <Facts items={[
   ["Observed support",money(support)],["Observed resistance",money(resistance)],
   ["Price level to monitor",money(watched)],["Qualified entry range",bandLabel(entry)],
   [pricePlan.target_review_kind==="COST_RECOVERY_OR_EXPOSURE_REVIEW"?"Cost recovery or exposure review range":"Conditional target range",bandLabel(target)],
   ["Actionable stop-loss","Withheld"],
  ]}/>
  <p>Support and resistance are observed levels to monitor. Prices can move through either level.</p>
  {positiveNumber(watched)&&<p>{text(pricePlan.risk_condition)} {finite(pricePlan.downside_at_review_inr)&&
   "Modeled downside from the current mark: "+money(pricePlan.downside_at_review_inr)+"."}</p>}
  {dateLabel(pricePlan.price_date)&&<small>Levels reviewed {dateLabel(pricePlan.price_date)}.</small>}
  <EvidenceBlock label="Technical evidence" evidence={technical}>
   <Facts items={[[ "Observed sessions",finite(technical?.data?.session_count)?fmt(technical?.data?.session_count):"Unavailable" ],
    ["Typical daily price movement",money(object(technical?.data?.indicators).atr_14)]]}/>
  </EvidenceBlock>
 </>;
}

export function StockOutlook({holding,plan}:{holding:Holding;plan?:Plan}){
 const outlook=object(plan?.outlook);
 const cases=outlook.status==="REVIEWED_CONDITIONAL_SCENARIOS"?rows(outlook.cases).filter(c=>
  ["BEAR","BASE","BULL"].includes(String(c.case))&&finite(c.value_per_share_inr)&&c.value_per_share_inr>=0):[];
 const [choice,setChoice]=useState("BASE");
 const selected=cases.find(c=>c.case===choice)??cases[0];
 return <>
  {selected?<><div className="stock-coach-chips" role="group" aria-label="Valuation scenarios">
   {cases.map(c=><button type="button" key={String(c.case)} aria-pressed={selected===c} onClick={()=>setChoice(String(c.case))}>
    {c.case==="BEAR"?"Bear":c.case==="BASE"?"Base":"Bull"}</button>)}
  </div>
  <p>Conditional model outcomes as of {dateLabel(outlook.price_date)??"an unavailable date"}.</p>
  <Facts items={[
   ["Modeled value per share",money(selected.value_per_share_inr)],["Change from reviewed mark",percent(selected.return_from_current_mark_pct)],
   ["Gross position P&L",pnl(selected.gross_position_pl_inr)],["Downside from reviewed mark",money(selected.downside_from_mark_inr)],
   ...Object.entries(object(selected.assumptions)).filter(([,value])=>finite(value)).map(([label,value]):[string,string]=>[words(label).replace(/ percent$/,""),exactPercent(value)]),
  ]}/>
  {outlook.model_agreement===false&&<p>Reviewed models disagree. Treat these outcomes as conditional.</p>}
  <p>Reassess on a financial restatement, a change in share count or balance-sheet assumptions, or a withdrawn review.</p>
  </>:<p>Bear, base and bull values are withheld until current per-share scenarios pass review.</p>}
  <EvidenceBlock label="Valuation evidence" evidence={domain(holding,"valuation")}>
   <p>Company financial and comparative valuation evidence is available for review.</p>
  </EvidenceBlock>
 </>;
}

function reportedNumbers(evidence:Evidence|undefined,quarter:boolean){
 if(!usable(evidence))return [];
 const data=object(evidence?.data),filed=object(data[quarter?"quarter":"year_to_date"]);
 const available=rows(data.items);
 return ["revenue","net_profit"].flatMap(metric=>{
  const point=available.find(r=>text(r.metric)?.toLowerCase()===metric);
  const value=filed[metric]??point?.latest_value;
  const period=dateLabel(point?.latest_period??evidence?.as_of);
  return finite(value)&&period?[{metric,value,period,change:quarter?point?.year_over_year_growth_percent:point?.change_percent}]:[];
 });
}
export function StockFinancials({holding,plan}:{holding:Holding;plan?:Plan}){
 const observations=rows(plan?.coaching?.observations);
 const annual=domain(holding,"annual"),quarter=domain(holding,"quarterly");
 const finance=domain(holding,"financial_health"),business=domain(holding,"business_quality");
 const health=object(finance?.data),cash=object(health.cash_flow_ytd),balance=object(health.annual_balance_sheet);
 const provider=health.provider_trends?object(health.provider_trends):health;
 const facts=(evidence:Evidence|undefined,yearly:boolean)=>{
  const points=observations.filter(r=>r.frequency===(yearly?"ANNUAL":"QUARTER")&&finite(r.value_inr_crore));
  if(points.length)return points.map(r=>({metric:words(r.metric).replace(/ /g,"_"),
   value:r.value_inr_crore as number,period:dateLabel(r.period)??"Period unavailable",change:r.year_over_year_change_pct}));
  return reportedNumbers(evidence,!yearly);
 };
 const accounts=(evidence:Evidence|undefined,yearly:boolean)=>{
  const latest=facts(evidence,yearly);
  return latest.length?<dl className="stock-coach-facts">{latest.map(point=><div key={point.metric}>
   <dt>{point.metric==="revenue"?"Revenue":"Net profit"}</dt>
   <dd>{money(point.value)} cr</dd>
   <small>{point.period}{finite(point.change)?" · "+percent(point.change)+" vs prior year":" · Prior-year comparison unavailable"}</small>
  </div>)}</dl>:<p>No comparable revenue or profit figures are available.</p>;
 };
 const flow=rows(provider.cash_flows).slice(-1)[0];
 const loans=rows(provider.long_term_borrowings).slice(-1)[0];
 const liquid=rows(provider.liquidity).slice(-1)[0];
 const profile=object(business?.data?.profile),quality=object(business?.data?.quality);
 const ratios=rows(quality.sector_comparisons);
 const crores=(n:unknown)=>finite(n)?money(n)+" cr":"Unavailable";
 const financialHistory=rows(annual?.data?.items).find(r=>r.metric==="REVENUE");
 const points=rows(financialHistory?.annual_observations).flatMap(r=>text(r.period)&&finite(r.value)?
  [{date:String(r.period),value:r.value}]:[]);
 return <>
  <EvidenceBlock label="Annual results" evidence={annual}>{accounts(annual,true)}
   {String(financialHistory?.unit).toLowerCase()==="crore"&&<ObservationChart title="Reported annual revenue" points={points} unit=" cr" neutral/>}
  </EvidenceBlock>
  <EvidenceBlock label="Quarterly results" evidence={quarter}>{accounts(quarter,false)}</EvidenceBlock>
  <EvidenceBlock label="Financial health" evidence={finance}>
   <Facts items={[
    ["Operating cash flow",crores(cash.operating_cash_flow_cr??flow?.operating)],
    ["Reported borrowings",crores(balance.borrowings_plus_leases_cr??loans?.reported_long_term_borrowings)],
    ["Current assets to current liabilities",finite(liquid?.current_ratio)?fmt(liquid?.current_ratio)+"×":"Unavailable"],
   ]}/>
   {(dateLabel(flow?.period)||dateLabel(loans?.period)||dateLabel(liquid?.period))&&<small>Provider series dates {[
    dateLabel(flow?.period),dateLabel(loans?.period),dateLabel(liquid?.period)].filter(Boolean).filter((d,i,a)=>a.indexOf(d)===i).join(", ")}.</small>}
  </EvidenceBlock>
  <EvidenceBlock label="Business quality" evidence={business}>
   {text(profile.company_profile)&&<p>{String(profile.company_profile).slice(0,380)}</p>}
   {ratios.length>0?<Facts items={ratios.slice(0,4).map(r=>[words(r.metric),reportedValue(r.company,r.unit)])}/>
    :<p>Comparable profitability and quality ratios are unavailable.</p>}
  </EvidenceBlock>
 </>;
}

export function StockOwnership({holding}:{holding:Holding}){
 const ownership=domain(holding,"ownership"),governance=domain(holding,"governance");
 const categories=rows(ownership?.data?.categories);
 const findings=strings(governance?.data?.findings);
 const pledge=object(governance?.data?.independent_pledge_evidence);
 const declarations=object(pledge.reported_declarations);
 const declared=(v:unknown)=>v===true?"Reported":v===false?"None declared":"Unavailable";
 const governanceDocs=rows(governance?.data?.official_disclosures);
 return <>
  <EvidenceBlock label="Reported ownership" evidence={ownership}>
   {categories.length?<Facts items={categories.slice(0,7).map(r=>[words(r.category),exactPercent(r.latest_percent)])}/>:<p>Ownership percentages are unavailable.</p>}
  </EvidenceBlock>
  <EvidenceBlock label="Governance and pledging" evidence={governance}>
   {findings.length?<ul>{findings.map(f=><li key={f}>{words(f)}</li>)}</ul>:<p>No result has been published for governance review.</p>}
   {pledge.status==="REPORTED_QUARTERLY_AGGREGATE"?<Facts items={[
    ["Pledged share of promoter holdings",exactPercent(pledge.pledged_percent_of_promoter_shares)],
    ["Total promoter holdings subject to restrictions",exactPercent(pledge.total_encumbered_percent_of_promoter_shares)],
   ]}/>:pledge.status==="REPORTED_QUARTERLY_DECLARATIONS"?<Facts items={[
    ["Promoter pledging declaration",declared(declarations.pledged)],
    ["Other restrictions on promoter shares",declared(declarations.other_encumbrance)],
   ]}/>:<p>Independently verified pledging data is unavailable.</p>}
   {dateLabel(pledge.period)&&<small>Promoter filing for {dateLabel(pledge.period)}. <Source url={pledge.source_url} label="Open filing"/></small>}
   {governanceDocs.length>0&&<ul className="stock-coach-event-list">{governanceDocs.slice(0,4).map((d,i)=><li key={i}>
    <strong>{text(d.subject)??"Governance filing"}</strong><small>{dateLabel(d.document_date)??"Date unavailable"}</small>
    <Source url={d.source_url} label="Open filing"/>
   </li>)}</ul>}
  </EvidenceBlock>
 </>;
}

export function StockPeers({holding,plan}:{holding:Holding;plan?:Plan}){
 const peers=domain(holding,"sector_peers");
 const bench=(key:string)=>object(plan?.evidence_references?.find(r=>r.id===key)?.window);
 const sector=bench("sector_comparison"),market=bench("market_comparison");
 const comps=rows(peers?.data?.sector_comparisons);
 const peerRows=rows(object(peers?.data?.peers).metrics);
 return <>
  <EvidenceBlock label="Sector and peers" evidence={peers}>
   <Facts items={[["Sector",text(peers?.data?.sector)??"Unavailable"],["Industry",text(peers?.data?.industry)??"Unavailable"]]}/>
   {comps.length>0&&<>
    <p>Provider ratios for this stock and the sector. The observation periods are unverified.</p>
    <Facts items={comps.slice(0,5).map(r=>[words(r.metric),
     reportedValue(r.company,r.unit)+" vs "+reportedValue(r.sector,r.unit)])}/>
   </>}
   {peerRows.length>0?<div className="stock-coach-evidence">
    <h4>Stock and peer median</h4>
    <dl className="stock-coach-facts">{peerRows.slice(0,6).map((r,i)=><div key={i}>
     <dt>{words(r.metric)}</dt><dd>{reportedValue(r.company_value,r.unit)} vs {reportedValue(r.peer_median,r.unit)}</dd>
     <small>{text(r.period)?.split(" / ").map(d=>dateLabel(d)??d).join(" to ")??"Period unavailable"}
      {finite(r.peer_count)&&" · "+r.peer_count+" matched peers"}</small>
    </div>)}</dl>
   </div>:<p>No matched company peer figures are available.</p>}
  </EvidenceBlock>
  {[["Sector index",sector],["Broad market",market]].map(([label,info])=>{
   const window=info as Data;
   return <section className="stock-coach-evidence" key={String(label)}><h4>{String(label)}</h4>
    {finite(window.stock_return_percent)&&finite(window.index_return_percent)?<Facts items={[
     ["Stock over matched sessions",percent(window.stock_return_percent)],["Index over matched sessions",percent(window.index_return_percent)],
     ["Through",dateLabel(window.last_date)??"Unavailable"],
    ]}/>:<p>No matched comparison is available.</p>}
   </section>;
  })}
 </>;
}

export function StockEvents({holding,plan}:{holding:Holding;plan?:Plan}){
 const announcements=domain(holding,"announcements"),news=domain(holding,"news"),actions=domain(holding,"corporate_actions");
 const priorEvents=rows(plan?.checkpoint?.dated_company_events);
 const releases=[...rows(announcements?.data?.official),...rows(object(announcements?.data?.leads).events)];
 const articles=rows(news?.data?.articles);
 const events=(items:Data[],label:string)=>items.length?<ul className="stock-coach-event-list">{items.slice(0,6).map((r,i)=><li key={i}>
  <strong>{text(r.headline??r.subject??r.title)??(r.kind==="ISSUER_RESULTS_BOARD_APPROVAL"?"Issuer approved results":label)}</strong>
  <small>{dateLabel(r.event_date??r.published_at??r.document_date??r.ex_date)??"Date unavailable"}</small>
  <Source url={r.url??r.source_url??r.source??r.attachment} label="Read source"/>
 </li>)}</ul>:<p>No current records in this source.</p>;
 return <>
  {priorEvents.length>0&&<section className="stock-coach-evidence"><h4>Dated company checkpoints</h4>{events(priorEvents,"Company filing")}</section>}
  <EvidenceBlock label="Exchange announcements" evidence={announcements}>{events(releases,"Exchange announcement")}</EvidenceBlock>
  <EvidenceBlock label="Reported news" evidence={news}>{events(articles,"Reported news")}</EvidenceBlock>
  <EvidenceBlock label="Recorded corporate actions" evidence={actions}>{events(rows(actions?.data?.recorded_actions),"Corporate action")}</EvidenceBlock>
 </>;
}

export function StockEvidence({holding,plan}:{holding:Holding;plan?:Plan}){
 const challenge=object(plan?.local_independent_challenge);
 const causes=rows(plan?.root_causes);
 const triggers=strings(plan?.coaching?.what_would_change_our_view);
 const domains=Object.entries(holding.research?.domains??{});
 const confidence=object(plan?.confidence);
 return <>
  {causes.length>0&&<section className="stock-coach-evidence"><h4>What may be driving this</h4><ul>{causes.map((c,i)=><li key={i}>
   <strong>{words(c.support)}</strong> · {text(c.reason)??"Explanation unavailable"}</li>)}</ul></section>}
  {plan&&<Facts items={[
   ["Business quality",words(confidence.business_quality)],["Evidence quality",words(confidence.evidence_reliability)],
   ["Valuation confidence",words(confidence.valuation)],["Entry timing",words(confidence.entry_timing)],["Confidence in the action",words(confidence.action)],
  ]}/>}
  {triggers.length>0&&<section className="stock-coach-evidence"><h4>What would change the view</h4><ul>{triggers.map(t=><li key={t}>{t}</li>)}</ul></section>}
  {plan?.coaching?.do_nothing&&typeof plan.coaching.do_nothing==="string"?<p><strong>If you do nothing</strong> · {plan.coaching.do_nothing}</p>:null}
  <section className="stock-coach-evidence"><h4>Local AI evidence review</h4>
   {challenge.status==="LOCAL_EVIDENCE_CHALLENGE_AVAILABLE"&&challenge.provider==="OLLAMA"?
    <><p>Ollama selected these source observations for review.</p><ul>{rows(challenge.findings).map((f,i)=><li key={i}>{text(f.statement)}</li>)}</ul></>:
    <p>No grounded local model review is available.</p>}
  </section>
  <section className="stock-coach-evidence"><h4>Sources and freshness</h4>
   {!domains.length?<p>No source records available.</p>:<ul className="stock-coach-event-list">{domains.map(([key,d])=><li key={key}>
    <strong>{words(key)}</strong><small>{evidenceStatus(d.status)}{dateLabel(d.as_of)&&" · "+dateLabel(d.as_of)}</small>
    <Source url={d.source} label="Open source"/>
   </li>)}</ul>}
  </section>
 </>;
}

export function StockRevisions({holding,revisions}:{holding:Holding;revisions:Revision[]}){
 const [selected,setSelected]=useState<number|null>(null);
 const [snapshot,setSnapshot]=useState<{revision:number;plan?:Plan;failed?:boolean}|null>(null);
 useEffect(()=>{
  if(!selected)return;
  const controller=new AbortController();
  request<{scope?:string;status?:string;revision?:number;plan?:{holdings?:Plan[]}}>(DECISION_ROUTE+"/"+selected,controller.signal)
   .then(answer=>{
    if(controller.signal.aborted)return;
    if(answer.scope!==DECISION_SCOPE||answer.status!=="HISTORICAL_RESEARCH_ONLY"||answer.revision!==selected)throw Error();
    const plan=answer.plan?.holdings?.find(p=>p.holding_id===holding.id&&p.instrument_id===holding.instrument_id&&p.isin===holding.isin&&p.exchange===holding.exchange);
    setSnapshot({revision:selected,plan});
   }).catch(()=>{if(!controller.signal.aborted)setSnapshot({revision:selected,failed:true});});
  return ()=>controller.abort();
 },[selected,holding.id,holding.instrument_id,holding.isin,holding.exchange]);
 const view=snapshot?.revision===selected?snapshot:null;
 const historical=view?.plan;
 return <>
  {revisions.length?<label className="stock-coach-picker">Saved decision
   <WorkspaceChoicePicker label="Saved decision" value={selected==null?"":String(selected)} placeholder="Choose a revision" options={revisions.map(r=>({id:String(r.revision),label:(dateLabel(r.generated_at)??"Date unavailable")+" · revision "+r.revision}))} onChange={v=>setSelected(Number(v))} forceDialog/></label>:<p>No saved revisions are available.</p>}
  {selected&&!view&&<p role="status">Loading saved decision…</p>}
  {view?.failed&&<p role="alert">This saved decision is unavailable.</p>}
  {view&&!view.failed&&!historical&&<p>This holding was outside that saved decision.</p>}
  {historical&&<div className="stock-coach-evidence" role="status">
   <h4>Historical decision</h4><p>Saved for reference. Use the current plan for today’s assessment.</p>
   <Facts items={[["Recorded action",ACTIONS[historical.primary_action??""]??"Unavailable"],["Recorded business thesis",words(historical.thesis?.state)]]}/>
   {historical.conditions?.[0]&&<p>{historical.conditions[0]}</p>}
  </div>}
 </>;
}
