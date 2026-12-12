import {CatalogSearchDialog,financialTone} from "./WorkspaceUI";
import {useEffect,useRef,useState} from "react";
import type {ReactNode} from "react";
import ExchangePicker from "./ExchangePicker";

type Holding={id:number;symbol:string;asset_type:string;quantity:number;average_cost:number;last_price:number|null;invested:number;market_value:number|null;unrealized_pnl:number|null};
type ScreenerRow={id:number;symbol:string;exchange:string;as_of:string;close:number;change_1d_percent:number;momentum_20d_percent:number|null;relative_volume_20:number|null;rsi_14:number|null};
type ScreenerResult={eligible_count:number;universe_size:number;top_gainers:ScreenerRow[];momentum_leaders:ScreenerRow[];skipped?:Record<string,number>;notice:string};
type Instrument={id:number;symbol:string;exchange:string;security_name:string|null};
type TechnicalSummary={status?:string;research:null|{trend:string;momentum:string;volatility_annualized?:number|null;relative_volume?:number|null;support_resistance?:{support:number[];resistance:number[]};bullish_evidence:string[];bearish_evidence:string[];risk_observations:string[];missing_data:string[];source_freshness:{latest_verified_date:string;is_live:boolean}};notice:string};
type CommitteeProvider={provider:string;status:string;reason?:string;verdict?:{action:string;confidence_pct:number;holding_horizon:string;target_1?:number|null;target_2?:number|null;stop_loss?:number|null;pros:string[];cons:string[]}};
type CommitteeReport={providers:CommitteeProvider[];consensus:{majority_action:string|null;agreement_pct:number;conflict:boolean;valid_verdict_count:number};notice:string};
type SearchInstrument={instrument_key:string;exchange_code:string;isin:string|null;trading_symbol:string;instrument_type:string|null;display_name?:string|null};
type View="holdings"|"discover"|"compare"|"ai";

const money=(value:number|null|undefined)=>value==null?"—":new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(value);
const pct=(value:number|null|undefined)=>value==null?"—":`${value>=0?"+":""}${value.toFixed(2)}%`;

export default function ResearchHome({holdings,onReviewHoldings,onOpenExplorer,onOpenDataHealth,revision=0}:{holdings:Holding[];onReviewHoldings:()=>void;onOpenExplorer:()=>void;onOpenDataHealth:()=>void;revision?:number}){
 const [view,setView]=useState<View>("holdings");
 const [symbol,setSymbol]=useState(holdings[0]?.symbol||"");
 const [exchange,setExchange]=useState<""|"NSE"|"BSE">("NSE");
 const [left,setLeft]=useState(holdings[0]?.symbol||"");
 const [right,setRight]=useState(holdings[1]?.symbol||"");
 const [opportunities,setOpportunities]=useState<ScreenerResult|null>(null);
 const [comparison,setComparison]=useState<{left:{instrument:Instrument;summary:TechnicalSummary};right:{instrument:Instrument;summary:TechnicalSummary}}|null>(null);
 const [committee,setCommittee]=useState<CommitteeReport|null>(null);
 const [suggestions,setSuggestions]=useState<SearchInstrument[]>([]);
 const [selectedSearch,setSelectedSearch]=useState<SearchInstrument|null>(null);
 const [selectedRegistryId,setSelectedRegistryId]=useState<number|null>(null);
 const [selectedModel,setSelectedModel]=useState<CommitteeProvider|null>(null);
 const [selectedOpportunity,setSelectedOpportunity]=useState<ScreenerRow|null>(null);
 const [opportunitySummary,setOpportunitySummary]=useState<TechnicalSummary|null>(null);
 const [loading,setLoading]=useState(false);
 const [error,setError]=useState("");
 const searchSequence=useRef(0);
 useEffect(()=>{
   const term=symbol.trim();
   if(term.length<1||selectedSearch?.trading_symbol===term.toUpperCase()){setSuggestions([]);return;}
   const current=++searchSequence.current;
   const timer=window.setTimeout(async()=>{try{const response=await fetch("/api/v1/instruments/search?q="+encodeURIComponent(term));if(!response.ok)throw Error();const rows:SearchInstrument[]=await response.json();if(current===searchSequence.current)setSuggestions(rows.filter(row=>!exchange||row.exchange_code===exchange).slice(0,8));}catch{if(current===searchSequence.current)setSuggestions([]);}},180);
   return()=>window.clearTimeout(timer);
 },[symbol,exchange,selectedSearch?.trading_symbol]);
 function choose(next:View){setView(next);setError("");}
 async function discover(){setLoading(true);setError("");try{const params=new URLSearchParams({limit:"20",max_age_days:"7"});if(exchange)params.set("exchange",exchange);const response=await fetch("/intelligence/api/v1/intelligence/screener/daily?"+params);const body=await response.json().catch(()=>null);if(!response.ok)throw Error(body?.detail||"The market scanner could not reach validated daily data.");setOpportunities(body);}catch(e){setError(e instanceof Error?e.message:String(e));}finally{setLoading(false);}}
 useEffect(()=>{void discover();},[revision]);
 async function research(raw:string){
   const ticker=raw.trim().toUpperCase();if(!ticker)throw Error("Enter both symbols to compare.");
   const params=new URLSearchParams({q:ticker,limit:"50"});if(exchange)params.set("exchange",exchange);
   const instruments:Instrument[]=await fetch("/api/v1/instruments?"+params).then(r=>{if(!r.ok)throw Error("Instrument registry is unavailable.");return r.json();});
   const instrument=instruments.find(item=>item.symbol.toUpperCase()===ticker&&(exchange?item.exchange===exchange:true));
   if(!instrument)throw Error(`${ticker} is not available in the validated instrument registry.`);
   const response=await fetch(`/intelligence/api/v1/intelligence/technical/${instrument.id}/summary`);if(!response.ok)throw Error(`Validated research is unavailable for ${ticker}.`);
   return {instrument,summary:await response.json() as TechnicalSummary};
 }
 async function compare(){setLoading(true);setError("");setComparison(null);try{const [a,b]=await Promise.all([research(left),research(right)]);setComparison({left:a,right:b});}catch(e){setError(e instanceof Error?e.message:String(e));}finally{setLoading(false);}}
 async function analyze(){const ticker=symbol.trim().toUpperCase();if(!/^[A-Z0-9._&-]{1,40}$/.test(ticker)){setError("Choose a stock from the symbol or company-name suggestions first.");return;}setLoading(true);setError("");setCommittee(null);try{
   let evidence:TechnicalSummary;
   if(selectedRegistryId){const response=await fetch(`/intelligence/api/v1/intelligence/technical/${selectedRegistryId}/summary`);if(!response.ok)throw Error("Validated price history is unavailable for this stock.");evidence=await response.json();}
   else evidence=(await research(ticker)).summary;
   const facts=evidence.research;if(!facts||evidence.status==="INSUFFICIENT_HISTORY")throw Error("AI analysis was stopped because this stock has insufficient validated daily history. Import or sync at least 21 daily candles first.");
   const technicalSummary=[`As of ${facts.source_freshness.latest_verified_date}.`,`Trend ${facts.trend}.`,`Momentum ${facts.momentum}.`,facts.relative_volume==null?"":`Relative volume ${facts.relative_volume}.`,...facts.bullish_evidence,...facts.bearish_evidence,...facts.risk_observations,...facts.missing_data.map(x=>`Missing: ${x}.`)].filter(Boolean).join(" ").slice(0,600);
   const response=await fetch(`/api/v1/ai/analyze/${encodeURIComponent(ticker)}`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({symbol:ticker,market:exchange||"NSE",technical_summary:technicalSummary})});const body=await response.json().catch(()=>null);if(!response.ok)throw Error(body?.detail||"AI committee is unavailable. Check provider health in Data Health.");
   const valid=(body as CommitteeReport).providers.filter(item=>item.status==="VALID"&&item.verdict);if(!valid.length)throw Error("No configured AI model returned a valid evidence-based response. Unavailable models are hidden; check AI provider health for details.");setCommittee(body);
 }catch(e){setError(e instanceof Error?e.message:String(e));}finally{setLoading(false);}}
 function chooseSearch(item:SearchInstrument){setSelectedSearch(item);setSelectedRegistryId(null);setSymbol(item.trading_symbol);setExchange(item.exchange_code==="BSE"?"BSE":"NSE");setSuggestions([]);}
 async function openOpportunity(row:ScreenerRow){setSelectedOpportunity(row);setOpportunitySummary(null);try{const response=await fetch(`/intelligence/api/v1/intelligence/technical/${row.id}/summary`);if(response.ok)setOpportunitySummary(await response.json());}catch{/* The candidate facts remain available even if detail loading fails. */}}

 return <section className="research-home" aria-label="Research home">
  <div className="research-hero glass">
   <div><small className="section-kicker">TODAY'S RESEARCH DESK</small><h2>What do you want to decide?</h2><p>Review your portfolio, discover validated candidates, compare evidence, or ask all connected AI models.</p></div>
   <div className="research-search"><ExchangePicker value={exchange} onChange={value=>{setExchange(value);setSelectedSearch(null);}}/>
    <CatalogSearchDialog title="Choose research stock" inputLabel="Research symbol" value={symbol} selection={symbol} onChange={value=>{searchSequence.current++;setSuggestions([]);setSymbol(value);setSelectedSearch(null);setSelectedRegistryId(null);}} placeholder="Search symbol or company name"
     results={suggestions.map(item=><button type="button" data-atlas-close-report key={item.instrument_key} onClick={()=>chooseSearch(item)}><strong>{item.trading_symbol}</strong><span>{item.exchange_code}</span><small>{item.display_name||item.isin||"Listed equity"}</small></button>)}
     footer={/^[A-Z0-9._&-]{1,40}$/i.test(symbol.trim())&&<button type="button" className="secondary" data-atlas-close-report>Use symbol {symbol.trim().toUpperCase()}</button>}/>
    <button className="primary" onClick={()=>{choose("ai");void analyze();}} disabled={loading}>Analyze now <span>→</span></button></div>
  </div>
  <div className="research-actions" role="tablist" aria-label="Research actions">
   <button role="tab" aria-selected={view==="holdings"} className={view==="holdings"?"active":""} onClick={()=>{choose("holdings");onReviewHoldings();}}><i>01</i><strong>Review holdings</strong><span>Risks and recorded performance</span></button>
   <button role="tab" aria-selected={view==="discover"} className={view==="discover"?"active":""} onClick={()=>choose("discover")}><i>02</i><strong>Find opportunities</strong><span>Daily-history market screen</span></button>
   <button role="tab" aria-selected={view==="compare"} className={view==="compare"?"active":""} onClick={()=>choose("compare")}><i>03</i><strong>Compare stocks</strong><span>Evidence side by side</span></button>
   <button role="tab" aria-selected={view==="ai"} className={view==="ai"?"active":""} onClick={()=>choose("ai")}><i>04</i><strong>AI committee</strong><span>Collaborative model review</span></button>
  </div>
  {error&&<div className="research-error" role="alert"><span>!</span><div><strong>Research unavailable</strong><p>{error}</p></div><button className="secondary" onClick={onOpenDataHealth}>Check data health</button></div>}

  {view==="discover"&&<div className="research-view">
   <div className="research-view-head"><div><small className="section-kicker">OPPORTUNITY DISCOVERY</small><h2>Validated market candidates</h2></div><button className="primary" onClick={discover} disabled={loading}>{loading?"Screening…":"Run market scan"}</button></div>
   {!opportunities?<div className="research-empty"><strong>Ready when you are</strong><p>Run an on-demand scan of validated daily NSE/BSE history. ATLAS excludes stale, incomplete, and unmapped instruments.</p></div>:opportunities.eligible_count===0?<div className="research-empty opportunity-empty"><strong>No eligible daily history yet</strong><p>The scanner needs at least 21 recent, validated daily candles for each stock. A live quote alone is not enough to calculate momentum and RSI safely.</p><div className="opportunity-reasons">{Object.entries(opportunities.skipped||{}).filter(([,count])=>count>0).map(([reason,count])=><span key={reason}>{reason.split("_").join(" ").toLowerCase()}: {count}</span>)}</div><div className="opportunity-empty-actions"><button className="secondary" onClick={onOpenDataHealth}>Open Data Health</button><button className="secondary" onClick={onOpenExplorer}>Open Stock Explorer</button></div></div>:<><div className="opportunity-meta"><strong>{opportunities.eligible_count}</strong><span>eligible instruments from a {opportunities.universe_size}-instrument sample</span></div><div className="opportunity-grid">{[...opportunities.momentum_leaders,...opportunities.top_gainers].filter((row,index,all)=>all.findIndex(x=>x.id===row.id)===index).slice(0,6).map(row=><article key={row.id}><div><span>{row.exchange}</span><small>{row.as_of}</small></div><h3>{row.symbol}</h3><dl><div><dt>Close</dt><dd>{money(row.close)}</dd></div><div><dt>1 day</dt><dd className={financialTone(row.change_1d_percent)}>{pct(row.change_1d_percent)}</dd></div><div><dt>20 day</dt><dd>{pct(row.momentum_20d_percent)}</dd></div><div><dt>RSI</dt><dd>{row.rsi_14?.toFixed(1)||"—"}</dd></div></dl><button className="text-action" onClick={()=>void openOpportunity(row)}>Why is this ranked? →</button><button className="text-action" onClick={()=>{setSymbol(row.symbol);setSelectedRegistryId(row.id);setSelectedSearch(null);choose("ai");}}>Analyze with AI →</button></article>)}</div><p className="research-disclaimer">Candidates are ranked observations from a bounded sample, not market-wide recommendations.</p></>}
  </div>}

  {view==="compare"&&<div className="research-view">
   <div className="research-view-head"><div><small className="section-kicker">SIDE-BY-SIDE RESEARCH</small><h2>Compare two stocks</h2></div></div>
   <div className="compare-controls"><label><span>First symbol</span><input aria-label="First comparison symbol" value={left} onChange={e=>setLeft(e.target.value.toUpperCase())} placeholder="TCS"/></label><span className="versus">VS</span><label><span>Second symbol</span><input aria-label="Second comparison symbol" value={right} onChange={e=>setRight(e.target.value.toUpperCase())} placeholder="INFY"/></label><button className="primary" onClick={compare} disabled={loading}>{loading?"Comparing…":"Compare evidence"}</button></div>
   {comparison?<div className="comparison-grid"><ResearchColumn value={comparison.left}/><ResearchColumn value={comparison.right}/></div>:<div className="research-empty"><strong>One view, same evidence standard</strong><p>ATLAS compares trend, momentum, bullish evidence, risks, and the latest validated date.</p></div>}
  </div>}

  {view==="ai"&&<div className="research-view">
   <div className="research-view-head"><div><small className="section-kicker">MULTI-MODEL REVIEW</small><h2>AI committee analysis</h2></div><button className="primary" onClick={analyze} disabled={loading||!symbol.trim()}>{loading?"Models are reviewing…":"Run all available models"}</button></div>
   {!committee?<div className="research-empty"><strong>Evidence first, models second</strong><p>ATLAS now runs only configured models and only after validated daily history is available. Empty evidence can no longer produce a random AVOID result.</p></div>:<><div className="consensus-strip"><div><span>Committee result</span><strong>{committee.consensus.majority_action||"NO CONSENSUS"}</strong></div><div><span>Agreement</span><strong>{committee.consensus.agreement_pct.toFixed(0)}%</strong></div><div><span>Valid responses</span><strong>{committee.consensus.valid_verdict_count}</strong></div><div><span>Conflict</span><strong>{committee.consensus.conflict?"YES":"NO"}</strong></div></div><div className="model-grid">{committee.providers.filter(item=>item.status==="VALID"&&item.verdict).map(item=><button type="button" key={item.provider} className="model-card valid" onClick={()=>setSelectedModel(item)}><div><strong>{item.provider}</strong><span>AVAILABLE</span></div><h3>{item.verdict!.action}</h3><p>{item.verdict!.confidence_pct.toFixed(0)}% model confidence · {item.verdict!.holding_horizon.replace("_"," ")}</p><p className="model-open">Open evidence and reasoning →</p></button>)}</div><p className="research-disclaimer">Unavailable or unconfigured models are hidden. AI outputs are uncalibrated opinions, not verified facts or investment recommendations.</p></>}
  </div>}
  {selectedModel?.verdict&&<DetailModal title={`${selectedModel.provider} evidence review`} onClose={()=>setSelectedModel(null)}><div className="detail-summary"><span>Model conclusion</span><strong>{selectedModel.verdict.action}</strong><small>{selectedModel.verdict.confidence_pct.toFixed(0)}% model confidence · {selectedModel.verdict.holding_horizon.replace("_"," ")}</small></div><Evidence title="Factors supporting the conclusion" items={selectedModel.verdict.pros}/><Evidence title="Risks and missing evidence" items={selectedModel.verdict.cons}/><LevelSummary verdict={selectedModel.verdict}/><p className="research-disclaimer">This explains the model response; it does not make the response a verified recommendation.</p></DetailModal>}
  {selectedOpportunity&&<DetailModal title={`${selectedOpportunity.symbol} ranking evidence`} onClose={()=>{setSelectedOpportunity(null);setOpportunitySummary(null);}}><div className="detail-factors"><div><span>As of</span><strong>{selectedOpportunity.as_of}</strong></div><div><span>Latest close</span><strong>{money(selectedOpportunity.close)}</strong></div><div><span>1-day move</span><strong>{pct(selectedOpportunity.change_1d_percent)}</strong></div><div><span>20-day momentum</span><strong>{pct(selectedOpportunity.momentum_20d_percent)}</strong></div><div><span>Relative volume</span><strong>{selectedOpportunity.relative_volume_20?.toFixed(2)||"—"}</strong></div><div><span>RSI 14</span><strong>{selectedOpportunity.rsi_14?.toFixed(1)||"—"}</strong></div></div><Evidence title="Why it appeared" items={[selectedOpportunity.momentum_20d_percent!=null?`20-day momentum is ${pct(selectedOpportunity.momentum_20d_percent)}.`:"20-day momentum is unavailable.",`The latest daily move is ${pct(selectedOpportunity.change_1d_percent)}.`,selectedOpportunity.relative_volume_20==null?"Relative volume is unavailable.":`Relative volume is ${selectedOpportunity.relative_volume_20.toFixed(2)} times its 20-day average.`,...(opportunitySummary?.research?.bullish_evidence||[])]}/><Evidence title="Risks and limitations" items={[...(opportunitySummary?.research?.bearish_evidence||[]),...(opportunitySummary?.research?.risk_observations||[]),...(opportunitySummary?.research?.missing_data||[])]}/><div className="scenario-levels"><strong>Time period and price levels</strong><p>Ranking window: daily data with 20-session momentum. ATLAS does not publish a target or stop-loss until a validated strategy and risk model supports those levels.</p>{opportunitySummary?.research?.support_resistance&&<p>Observed support: {opportunitySummary.research.support_resistance.support.map(money).join(", ")||"—"} · observed resistance: {opportunitySummary.research.support_resistance.resistance.map(money).join(", ")||"—"}</p>}</div></DetailModal>}
  <div className="research-footer-actions"><button className="secondary" onClick={onOpenExplorer}>Open full stock explorer</button><button className="secondary" onClick={onOpenDataHealth}>Data sources &amp; provider health</button><span>News discovery appears here only after a licensed news provider is connected.</span></div>
 </section>;
}

function ResearchColumn({value}:{value:{instrument:Instrument;summary:TechnicalSummary}}){const research=value.summary.research;return <article className="comparison-column"><div><span>{value.instrument.exchange}</span><small>{research?.source_freshness.latest_verified_date||"No validated date"}</small></div><h3>{value.instrument.symbol}</h3><p>{value.instrument.security_name||"Security name unavailable"}</p>{research?<><dl><div><dt>Trend</dt><dd>{research.trend}</dd></div><div><dt>Momentum</dt><dd>{research.momentum}</dd></div></dl><Evidence title="Bullish" items={research.bullish_evidence}/><Evidence title="Risks" items={[...research.bearish_evidence,...research.risk_observations,...research.missing_data]}/></>:<div className="research-empty"><p>{value.summary.notice}</p></div>}</article>}
function Evidence({title,items}:{title:string;items:string[]}){return <div className="comparison-evidence"><strong>{title}</strong>{items.length?<ul>{items.slice(0,4).map((item,index)=><li key={index}>{item.replace(/_/g," ")}</li>)}</ul>:<p>No supported observation.</p>}</div>}
function LevelSummary({verdict}:{verdict:NonNullable<CommitteeProvider["verdict"]>}){const levels=[verdict.target_1,verdict.target_2,verdict.stop_loss];return <div className="scenario-levels"><strong>Model price levels</strong>{levels.some(value=>value!=null)?<p>Target 1: {money(verdict.target_1)} · Target 2: {money(verdict.target_2)} · Stop: {money(verdict.stop_loss)}</p>:<p>No target or stop was produced because this conclusion is non-actionable or the supplied evidence did not support price levels.</p>}</div>}
function DetailModal({title,onClose,children}:{title:string;onClose:()=>void;children:ReactNode}){useEffect(()=>{const previous=document.body.style.overflow;document.body.style.overflow="hidden";const escape=(event:KeyboardEvent)=>{if(event.key==="Escape")onClose();};window.addEventListener("keydown",escape);return()=>{document.body.style.overflow=previous;window.removeEventListener("keydown",escape);};},[onClose]);return <div className="research-modal-backdrop" role="presentation" onMouseDown={event=>{if(event.target===event.currentTarget)onClose();}}><section className="research-modal" role="dialog" aria-modal="true" aria-label={title}><header><div><small className="section-kicker">VERIFIED CONTEXT</small><h2>{title}</h2></div><button type="button" onClick={onClose} aria-label="Close details">×</button></header><div className="research-modal-body">{children}</div></section></div>}
