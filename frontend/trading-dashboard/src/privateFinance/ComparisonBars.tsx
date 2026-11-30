// Same-unit signed comparisons. Null is unavailable, not zero.
export type ComparisonRow={label:string;value:number|null};
export default function ComparisonBars({title,rows,show}:{title:string;rows:readonly ComparisonRow[];show:(v:number)=>string}){
 const max=Math.max(1,...rows.flatMap(r=>r.value===null?[]:[Math.abs(r.value)]));
 return <section className="pf-comparison" aria-label={title}><h3>{title}</h3>{rows.map(r=><div className="pf-comparison-row" key={r.label}><span>{r.label}</span><strong>{r.value===null?"Not available":show(r.value)}</strong>{r.value!==null&&<div className="pf-signed-track" aria-hidden="true"><i className={r.value<0?"pf-negative":"pf-positive"} style={{width:Math.abs(r.value)/max*50+"%"}}/></div>}</div>)}<small>Shared scale · center is zero · labels give the actual modeled values.</small></section>;
}
