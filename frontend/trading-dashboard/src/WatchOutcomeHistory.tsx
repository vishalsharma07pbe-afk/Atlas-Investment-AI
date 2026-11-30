import {useEffect,useState} from "react";
type Item={symbol:string;exchange:string;observed_date:string;published_at:string;maturity_date:string;status:string;outcome:{entry_date:string;exit_date:string;observed_price_return_pct:number;source_code:string;evidence_version?:string;calendar_status?:string;corporate_action_status?:string;observations?:number;risk_path?:{version:string;worst_close_from_entry_percent:number;best_close_from_entry_percent:number;peak_to_trough_close_drawdown_percent:number;notice:string}|null}|null};
type Result={horizon:string;counts:Record<string,number>;items:Item[];notice:string};
function currentReturns(items:Item[]){
 return items.filter(i=>i.status==="OBSERVED"&&i.outcome?.evidence_version==="WATCH-SESSION-EVIDENCE-2"&&i.outcome.calendar_status==="STORED_SESSIONS_MATCHED"&&i.outcome.corporate_action_status==="NO_RECORDED_CROSSING_ACTION"&&Number.isFinite(i.outcome.observed_price_return_pct)).map(i=>i.outcome!.observed_price_return_pct).sort((a,b)=>a-b);
}
function OutcomeSummary({items}:{items:Item[]}){
 const returns=currentReturns(items),n=returns.length;
 if(!n)return <p className="muted tiny">No current-evidence observed returns in this displayed sample.</p>;
 const mid=Math.floor(n/2),median=n%2?returns[mid]:(returns[mid-1]+returns[mid])/2;
 return <div aria-label="Displayed current-evidence outcome summary"><div className="research-visual-grid"><div className="research-kpi"><small>Current-evidence observations</small><strong>{n}</strong></div><div className="research-kpi"><small>Positive / flat / negative</small><strong>{returns.filter(v=>v>0).length} / {returns.filter(v=>v===0).length} / {returns.filter(v=>v<0).length}</strong></div><div className="research-kpi"><small>Median observed change</small><strong>{median.toFixed(2)}%</strong></div></div><p className="muted tiny">Displayed sample only · gross closing-price observations, not trade returns, win rate or validated recommendation effectiveness.</p></div>;
}
export default function WatchOutcomeHistory({horizon}:{horizon:"SWING"|"SHORT_TERM"|"LONG_TERM"}){
 const [data,setData]=useState<Result|null>(null),[error,setError]=useState(false);
 useEffect(()=>{
  let active=true,pending=false;const controller=new AbortController();setData(null);setError(false);
  async function load(){if(pending)return;pending=true;try{const r=await fetch("/intelligence/api/v1/intelligence/research/watch-outcomes?horizon="+horizon,{cache:"no-store",signal:controller.signal});if(!r.ok)throw Error();const body:Result=await r.json();if(body.horizon!==horizon||!Array.isArray(body.items))throw Error();if(active){setData(body);setError(false);}}catch{if(active){setData(null);setError(true);}}finally{pending=false;}}
  void load();const timer=window.setInterval(load,60000);return()=>{active=false;controller.abort();window.clearInterval(timer);};
 },[horizon]);
 return <section className="panel glass" aria-label="Automatic watch outcome history"><div className="sectionhead"><div><small className="section-kicker">CONTINUOUS EVALUATION</small><h3>Research history and observed outcomes</h3></div></div>
 {error?<p role="alert">Research history unavailable.</p>:!data?<p role="status">Loading watch history…</p>:<><p className="muted tiny">{Object.entries(data.counts).map(([status,n])=>n+" "+status.toLowerCase().replace(/_/g," ")).join(" · ")||"No published observations yet."}</p>
 <OutcomeSummary items={data.items}/>
 {data.items.length>0&&<div className="tablewrap"><table><thead><tr><th>Stock</th><th>Observed</th><th>Review date</th><th>Status</th><th>Observed change</th><th>Observed close-path downside</th></tr></thead><tbody>{data.items.map(item=><tr key={item.exchange+":"+item.symbol+":"+item.observed_date}><td>{item.exchange}:{item.symbol}</td><td>{item.observed_date}</td><td>{item.maturity_date}</td><td>{item.status.replace(/_/g," ")}</td><td>{item.outcome?<>{item.outcome.observed_price_return_pct.toFixed(2)+"% · "+item.outcome.entry_date+" – "+item.outcome.exit_date+" · "+item.outcome.source_code}<small className="muted">{item.outcome.evidence_version==="WATCH-SESSION-EVIDENCE-2"&&item.outcome.calendar_status==="STORED_SESSIONS_MATCHED"&&item.outcome.corporate_action_status==="NO_RECORDED_CROSSING_ACTION"?" · Stored sessions matched ("+item.outcome.observations+" observations); no recorded crossing action":" · Legacy evidence — excluded from current reliability metrics"}</small></>:"—"}</td><td>{item.outcome?.risk_path?.version==="WATCH-CLOSE-PATH-1"?<>{item.outcome.risk_path.worst_close_from_entry_percent.toFixed(2)}% from entry · {item.outcome.risk_path.peak_to_trough_close_drawdown_percent.toFixed(2)}% peak-to-trough<small className="muted"> Gross close marks only</small></>:"—"}</td></tr>)}</tbody></table></div>}
 <p className="muted tiny">{data.notice}</p></>}
 </section>;
}
