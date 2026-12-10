type Criterion={criterion:string;status:string;observed:number|null;basis:string};
export type QuantReview={status:string;qualified:false;total_score:null;domains:{domain:string;weight:number;observed_criteria:number;required_criteria:number;points:number|null;criteria:Criterion[]}[];venue_technical_criteria:{exchange:string;id:number;as_of:string;criteria:Criterion[]}[];review_findings:string[];growth_shrinkage:{status:string;conditional_growth_percent?:number;company_mean_percent?:number;peer_mean_percent?:number;company_weight?:number;peer_count?:number;notice?:string};notice:string};
const words=(v:string)=>v.replace(/_/g," ").toLowerCase();
const fmt=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?v.toFixed(2):"—";
export default function QuantStockReview({review}:{review:QuantReview}){
 if(review.qualified!==false)return null;
 return <details className="company-evidence"><summary>Quantitative factor review · evidence only</summary><p>Individual domain points are withheld until all criteria in that domain are observed. No overall investment score.</p>
 <div className="tablewrap"><table><thead><tr><th>Domain</th><th>Observed criteria</th><th>Conditional points</th></tr></thead><tbody>{review.domains.map(d=><tr key={d.domain}><td>{words(d.domain)}</td><td>{d.observed_criteria}/{d.required_criteria}</td><td>{d.points==null?"Withheld":fmt(d.points)+" / "+d.weight}</td></tr>)}</tbody></table></div>
 {review.domains.map(d=><details key={d.domain}><summary>{words(d.domain)} criteria</summary>{d.criteria.map(c=><p key={c.criterion}>{words(c.criterion)} · {words(c.status)} · {fmt(c.observed)} · {words(c.basis)}</p>)}</details>)}
 {review.venue_technical_criteria.map((v,i)=><div key={v.id+":"+v.as_of+":"+i}><h4>{v.exchange} · {v.as_of} technical evidence</h4>{v.criteria.map(c=><p key={c.criterion}>{words(c.criterion)} · {words(c.status)} · {fmt(c.observed)}</p>)}</div>)}
 {!!review.review_findings.length&&<p role="note">{review.review_findings.map(words).join(" · ")}</p>}
 <h4>Conditional empirical growth adjustment</h4>{review.growth_shrinkage.status==="CONDITIONAL_EMPIRICAL_SHRINKAGE"?<p>Historical company mean {fmt(review.growth_shrinkage.company_mean_percent)}% · peer sample mean {fmt(review.growth_shrinkage.peer_mean_percent)}% · adjusted illustration {fmt(review.growth_shrinkage.conditional_growth_percent)}% ({review.growth_shrinkage.peer_count} peers). {review.growth_shrinkage.notice}</p>:<p>Insufficient matched historical and peer growth evidence.</p>}
 <p className="muted tiny">{review.notice}</p></details>;
}
