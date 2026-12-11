import {useId} from "react";

/** CO-01 growth line. Public NAV values only, indexed to 100, drawn inside "See the numbers".
 * ObservationChart keeps only the last 30 points of one series, so a two-line picture needs its own small SVG.
 * It reuses the research chart styles, never draws an estimate, and shows nothing for a missing line. */
export type GrowthLineData={status:"AVAILABLE";label:string;start_date:string;end_date:string;years:number;dates:string[];fund:number[];similar_median?:number[];similar_count?:number;similar_median_note?:string}
 |{status:"NOT_ENOUGH_HISTORY";label:string;text:string};

export const GROWTH_TEXT={
 title:"Growth of 100",
 pastOnly:"Past results only",
 notEnough:"Not enough history yet",
 fund:"This fund",
 similar:"Similar funds, middle",
 lead:(years:number,end:number)=>`100 became ${end} over ${years} ${years===1?"year":"years"}.`,
 compare:(median:number)=>`Similar funds, middle: ${median}.`
};

const ok=(v:unknown):v is number=>typeof v==="number"&&Number.isFinite(v);

export default function GrowthLine({line}:{line?:GrowthLineData}){
 const id=useId();
 if(!line)return null;
 if(line.status!=="AVAILABLE"){
  return <figure className="research-observation-chart coach-growth" aria-label={GROWTH_TEXT.title}><figcaption>{GROWTH_TEXT.title}: {GROWTH_TEXT.pastOnly}</figcaption><p className="muted tiny">{GROWTH_TEXT.notEnough}</p></figure>;
 }
 const n=line.dates?.length??0;
 if(n<2||!Array.isArray(line.fund)||line.fund.length!==n||!line.fund.every(ok))return null;
 const median=Array.isArray(line.similar_median)&&line.similar_median.length===n&&line.similar_median.every(ok)?line.similar_median:undefined;
 const all=[...line.fund,...(median??[])];
 const lo=Math.min(...all),hi=Math.max(...all),span=hi-lo||1;
 const x=(i:number)=>18+i*264/(n-1),y=(v:number)=>10+(hi-v)/span*94;
 const path=(a:number[])=>a.map((v,i)=>(i===0?"M":"L")+x(i).toFixed(1)+" "+y(v).toFixed(1)).join(" ");
 const endFund=line.fund[n-1],endMedian=median?median[n-1]:undefined;
 const label=`${GROWTH_TEXT.title}, ${GROWTH_TEXT.pastOnly.toLowerCase()}. ${GROWTH_TEXT.lead(line.years,endFund)}${endMedian!==undefined?" "+GROWTH_TEXT.compare(endMedian):""}`;
 return <figure className="research-observation-chart coach-growth" aria-label={GROWTH_TEXT.title}>
  <figcaption>{GROWTH_TEXT.title}: {GROWTH_TEXT.pastOnly}</figcaption>
  <p className="coach-growth-sentence">{GROWTH_TEXT.lead(line.years,endFund)}{endMedian!==undefined&&" "+GROWTH_TEXT.compare(endMedian)}</p>
  <svg viewBox="0 0 300 116" role="img" aria-label={label} id={id}>
   {[10,41,72,104].map(v=><line key={v} x1="18" x2="282" y1={v} y2={v} stroke="var(--row-line)" strokeDasharray="3 4"/>)}
   {median&&<path d={path(median)} stroke="currentColor" opacity=".6" fill="none" strokeWidth="2" strokeDasharray="5 4" vectorEffect="non-scaling-stroke"/>}
   <path d={path(line.fund)} stroke="var(--accent)" fill="none" strokeWidth="2.3" strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>
  </svg>
  <ul className="coach-growth-key muted tiny"><li>━ {GROWTH_TEXT.fund}</li>{median&&<li>╌ {GROWTH_TEXT.similar}</li>}</ul>
  <div className="research-chart-axis"><span>{line.start_date}</span><span>{line.end_date}</span></div>
  {!median&&<small className="muted tiny">{line.similar_median_note??"No middle line for similar funds."}</small>}
 </figure>;
}
