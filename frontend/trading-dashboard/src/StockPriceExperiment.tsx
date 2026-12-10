import {useEffect,useRef,useState} from "react";

type SourceComparison={status:string;local_missing_sessions?:string[];alternative_gap_candidates?:string[];overlap_count?:number;comparisons?:{date:string;local_close:string;local_adjustment_status:string;local_source:string;alternate_close:string;numeric_difference_percent:number}[];notice:string};
type Review={status:string;windows:number;interval_coverage_percent?:number;median_error_pp?:number;unchanged_baseline_error_pp?:number;loss_brier?:number};
type Model={model:string;status:string;paths?:number;p10_price?:number;p50_price?:number;p90_price?:number;negative_path_percent?:number;historical_review?:Review};
type Multiple={status:string;qualified:false;as_of?:string;current_multiple?:number;half_life_months?:number;horizons:{months:number;p10_multiple:number;p50_multiple:number;p90_multiple:number;historical_review:Review}[];notice:string};
type Report={valuation_multiple_experiment?:Multiple;instrument_id:number;isin?:string;exchange?:string;status:string;qualified:false;as_of?:string;reference_close?:number;history_count?:number;source?:string;training_sessions?:number;horizons:{horizon:string;approximate_sessions:number;models:Model[]}[];blockers?:string[];notice:string};
const names=(s:string)=>s.replace(/_/g," ").toLowerCase();
const money=(v?:number)=>typeof v==="number"&&Number.isFinite(v)?new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(v):"—";
export default function StockPriceExperiment({instrumentId,isin,exchange}:{instrumentId:number;isin:string|null;exchange:string}){
 const [report,setReport]=useState<Report|null>(null),[loading,setLoading]=useState(false),[error,setError]=useState(""),[horizon,setHorizon]=useState("3M");
 const request=useRef<AbortController|null>(null);
 const sourceRequest=useRef<AbortController|null>(null);
 const [start,setStart]=useState(""),[end,setEnd]=useState(""),[source,setSource]=useState<SourceComparison|null>(null),[sourceLoading,setSourceLoading]=useState(false),[sourceError,setSourceError]=useState("");
 useEffect(()=>()=>{request.current?.abort();sourceRequest.current?.abort()},[]);
 async function compareHistory(){
  sourceRequest.current?.abort();const c=new AbortController();sourceRequest.current=c;setSourceLoading(true);setSource(null);setSourceError("");
  try{const params=new URLSearchParams({instrument_id:String(instrumentId),from_date:start,to_date:end});const response=await fetch("/intelligence/api/v1/intelligence/data-hub/groww/daily-preview?"+params,{signal:c.signal,cache:"no-store"});if(!response.ok)throw Error();const body=await response.json();if(body.isin!==isin||body.exchange!==exchange||body.qualified!==false||body.reconciliation?.canonical_write!==false)throw Error();if(!c.signal.aborted)setSource(body.reconciliation)}catch{if(!c.signal.aborted)setSourceError("Authorized alternate history unavailable; no local bars changed.")}finally{if(!c.signal.aborted)setSourceLoading(false)}
 }
 async function load(){
  request.current?.abort();const c=new AbortController();request.current=c;
  setLoading(true);setError("");setReport(null);
  try{
   const response=await fetch("/intelligence/api/v1/intelligence/technical/"+instrumentId+"/price-experiment",{signal:c.signal,cache:"no-store"});
   if(!response.ok)throw Error();
   const body:Report=await response.json();
   if(body.instrument_id!==instrumentId||body.qualified!==false||body.isin&&body.isin!==isin||body.exchange&&body.exchange!==exchange||!Array.isArray(body.horizons))throw Error();
   if(!c.signal.aborted)setReport(body);
  }catch{if(!c.signal.aborted)setError("Price experiment unavailable. No estimates substituted.");}
  finally{if(!c.signal.aborted)setLoading(false);}
 }
 const selected=report?.horizons.find(x=>x.horizon===horizon);
 return <section className="panel glass" aria-label="Conditional stock price experiments"><div className="sectionhead"><div><small className="section-kicker">QUANTITATIVE RESEARCH</small><h2>Conditional price distributions</h2><p>Historical statistical experiments, not price targets or investment qualification.</p></div><button type="button" className="secondary" disabled={loading} onClick={()=>void load()}>{loading?"Calculating…":report?"Refresh experiment":"Run experiment"}</button></div>
 {error&&<p role="alert">{error}</p>}
 {report&&<><p role="status">{names(report.status)}</p>{report.reference_close!=null&&<p>{report.as_of} · {money(report.reference_close)} adjusted close · {report.source} · {report.history_count} observations</p>}
 {report.horizons.length>0&&<><div role="group" aria-label="Projection horizon" className="indicator-toggles">{report.horizons.map(x=><button type="button" key={x.horizon} aria-pressed={horizon===x.horizon} onClick={()=>setHorizon(x.horizon)}>{x.horizon}</button>)}</div>
 <p>{selected?.approximate_sessions} approximate trading sessions; long horizons are extrapolations.</p><div className="tablewrap"><table><thead><tr><th>Model</th><th>10th percentile</th><th>Median</th><th>90th percentile</th><th>Negative simulated paths</th></tr></thead><tbody>{selected?.models.map(m=><tr key={m.model}><td>{names(m.model)}</td>{m.status==="CONDITIONAL_EXPERIMENT"?<><td>{money(m.p10_price)}</td><td>{money(m.p50_price)}</td><td>{money(m.p90_price)}</td><td>{m.negative_path_percent?.toFixed(1)}%</td></>:<td colSpan={4}>Insufficient model evidence</td>}</tr>)}</tbody></table></div>
 <details><summary>Historical holdout diagnostics</summary>{selected?.models.map(m=><p key={m.model}>{names(m.model)}: {m.historical_review?m.historical_review.windows+" nonoverlapping windows"+(m.historical_review.interval_coverage_percent!=null?" · observed interval coverage "+m.historical_review.interval_coverage_percent+"% · error "+m.historical_review.median_error_pp+" pp vs unchanged "+m.historical_review.unchanged_baseline_error_pp+" pp":""):" unavailable"}</p>)}</details></>}
 {report.valuation_multiple_experiment&&<details><summary>Valuation multiple mean reversion</summary><p>{names(report.valuation_multiple_experiment.status)}</p>{report.valuation_multiple_experiment.status==="CONDITIONAL_MULTIPLE_EXPERIMENT"&&<><p>{report.valuation_multiple_experiment.as_of} · reviewed P/E {report.valuation_multiple_experiment.current_multiple} · model half-life {report.valuation_multiple_experiment.half_life_months} months</p><div className="tablewrap"><table><thead><tr><th>Months</th><th>P/E 10th</th><th>Median</th><th>90th</th><th>Holdout windows</th></tr></thead><tbody>{report.valuation_multiple_experiment.horizons.map(h=><tr key={h.months}><td>{h.months}</td><td>{h.p10_multiple}</td><td>{h.p50_multiple}</td><td>{h.p90_multiple}</td><td>{h.historical_review.windows}</td></tr>)}</tbody></table></div></>}<p className="muted tiny">{report.valuation_multiple_experiment.notice}</p></details>}
 {report.blockers?.length?<p className="muted tiny">Remaining evidence: {report.blockers.map(names).join(" · ")}</p>:null}<p className="muted tiny">{report.notice}</p></>}
 <details><summary>Optional alternate-source history comparison</summary><p>Uses authorized Groww access only, up to 180 calendar days. Does not import or adjust prices.</p><div className="control-grid"><label className="field">From<input type="date" value={start} onChange={e=>{setStart(e.target.value);setSource(null)}}/></label><label className="field">To<input type="date" value={end} onChange={e=>{setEnd(e.target.value);setSource(null)}}/></label><button type="button" className="secondary" disabled={sourceLoading||!start||!end||start>end} onClick={()=>void compareHistory()}>{sourceLoading?"Comparing…":"Compare authorized history"}</button></div>{sourceError&&<p role="alert">{sourceError}</p>}{source&&<><p role="status">{names(source.status)} · {source.overlap_count??0} overlaps · {source.local_missing_sessions?.length??0} missing local sessions · {source.alternative_gap_candidates?.length??0} alternate gap candidates</p><p className="muted tiny">{source.notice}</p>{!!source.comparisons?.length&&<div className="tablewrap"><table><thead><tr><th>Date</th><th>Local close / basis</th><th>Alternate close (unverified basis)</th><th>Numerical difference</th></tr></thead><tbody>{source.comparisons.map(row=><tr key={row.date}><td>{row.date}</td><td>{row.local_close} · {row.local_source} · {row.local_adjustment_status}</td><td>{row.alternate_close}</td><td>{row.numeric_difference_percent}%</td></tr>)}</tbody></table></div>}</>}</details>
 </section>;
}
