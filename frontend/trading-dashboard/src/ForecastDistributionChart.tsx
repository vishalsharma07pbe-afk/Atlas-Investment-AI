type Point={horizon:string;p10_price?:number;p50_price?:number;p90_price?:number};
export default function ForecastDistributionChart({points,label,anchor}:{points:Point[];label:string;anchor?:number}){
 const valid=points.filter((p):p is Point&{p10_price:number;p50_price:number;p90_price:number}=>[p.p10_price,p.p50_price,p.p90_price].every(v=>typeof v==="number"&&Number.isFinite(v)&&v>0)&&p.p10_price!<=p.p50_price!&&p.p50_price!<=p.p90_price!);
 if(!valid.length)return null;
 const all=valid.flatMap(p=>[p.p10_price,p.p50_price,p.p90_price]);if(typeof anchor==="number"&&Number.isFinite(anchor)&&anchor>0)all.push(anchor);
 const lo=Math.log(Math.min(...all)),hi=Math.log(Math.max(...all)),span=Math.max(.01,hi-lo);
 const y=(v:number)=>125-100*(Math.log(v)-lo)/span;
 const x=(i:number)=>52+i*272/Math.max(1,valid.length-1);
 const fmt=(v:number)=>new Intl.NumberFormat("en-IN",{maximumFractionDigits:1,notation:"compact"}).format(v);
 return <figure style={{margin:"12px 0"}}><figcaption>{label} · observed model quantiles, logarithmic price scale</figcaption>
 <svg viewBox="0 0 350 152" style={{width:"100%",maxHeight:220}} role="img" aria-label={label+" 10th, 50th and 90th percentile distribution by horizon"}>
 {[0,.5,1].map(f=>{const value=Math.exp(lo+f*span);return <g key={f}><line x1="48" x2="330" y1={y(value)} y2={y(value)} stroke="currentColor" opacity=".15"/><text x="43" y={y(value)+3} textAnchor="end" fontSize="9" fill="currentColor">{fmt(value)}</text></g>})}
 {typeof anchor==="number"&&anchor>0&&Number.isFinite(anchor)&&<line x1="48" x2="330" y1={y(anchor)} y2={y(anchor)} stroke="currentColor" opacity=".45" strokeDasharray="3 3"/>}
 {valid.map((p,i)=><g key={p.horizon}><line x1={x(i)} x2={x(i)} y1={y(p.p90_price)} y2={y(p.p10_price)} stroke="var(--accent,#6486b9)" strokeWidth="5" opacity=".65"/><circle cx={x(i)} cy={y(p.p50_price)} r="4" fill="currentColor"/><text x={x(i)} y="145" textAnchor="middle" fill="currentColor" fontSize="10">{p.horizon}</text><title>{p.horizon}: {fmt(p.p10_price)} / {fmt(p.p50_price)} / {fmt(p.p90_price)}</title></g>)}
 </svg><small>Bars: 10th–90th percentiles. Dots: medians. Dashed line: dated reference close, when available. Not a confidence interval for a real future price.</small></figure>;
}
