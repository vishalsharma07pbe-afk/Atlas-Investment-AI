import {useId,useState} from "react";
import {dateLabel,domain,evidenceStatus,money,rows,text,type Holding} from "./heldStockCoach";
import {finite} from "./ResearchVisuals";

const DAY=86_400_000;
const PERIODS=[{days:30,label:"1M"},{days:90,label:"3M"},{days:365,label:"1Y"}];
export default function StockPriceHistory({holding}:{holding:Holding}){
 const id=useId();
 const [period,setPeriod]=useState(90);
 const [day,setDay]=useState<string>();
 const evidence=domain(holding,"history");
 const history=evidence?.status==="WITHHELD"?[]:rows(evidence?.data?.bars);
 const stored=history.flatMap(bar=>{
  const date=text(bar.trade_date);
  if(!date||!/^\d{4}-\d{2}-\d{2}$/.test(date)||!Number.isFinite(Date.parse(date))||!finite(bar.close)||bar.close<=0)return [];
  return [{date,time:Date.parse(date),close:bar.close,basis:text(bar.adjustment_status)}];
 });
 const ordered=[...new Map(stored.map(p=>[p.date,p])).values()].sort((a,b)=>a.time-b.time);
 const last=ordered[ordered.length-1];
 const points=last?ordered.filter(p=>p.time>=last.time-period*DAY):[];
 const selected=points.find(p=>p.date===day)??last;
 const first=points[0];
 const lower=Math.min(...points.map(p=>p.close)),upper=Math.max(...points.map(p=>p.close));
 const max=upper+(upper-lower||upper*.04)*.12,min=lower-(upper-lower||upper*.04)*.12;
 const x=(t:number)=>8+(t-first.time)/Math.max(DAY,last.time-first.time)*604;
 const y=(v:number)=>8+(max-v)/(max-min)*132;
 const start=(i:number)=>i===0||points[i].basis!==points[i-1].basis||points[i].time-points[i-1].time>7*DAY;
 const line=points.map((p,i)=>(start(i)?"M":"L")+x(p.time)+" "+y(p.close)).join(" ");
 const selectedIndex=points.findIndex(p=>p===selected);
 const adjusted=(selected?.basis??evidence?.basis)==="ADJUSTED";
 return <figure className="stock-coach-chart" aria-label="Historical closing prices">
  <figcaption><div><strong>Price history</strong><small>{evidenceStatus(evidence?.status)}</small></div>
   <div role="group" aria-label="Price history period" className="stock-coach-chips">
    {PERIODS.map(p=><button key={p.days} type="button" disabled={!last}
     aria-pressed={period===p.days} onClick={()=>{setPeriod(p.days);setDay(undefined)}}>{p.label}</button>)}
   </div>
  </figcaption>
  {points.length>=2?<><div className="stock-coach-chart-readout">
   <strong>{money(selected.close)}</strong><small>{dateLabel(selected.date)} · {adjusted?"Adjusted close":"Reported close"}</small>
  </div>
  <svg viewBox="0 0 620 148" role="img" aria-label="Observed daily stock closing prices">
   {[8,41,74,107,140].map(v=><line key={v} x1="8" x2="612" y1={v} y2={v} stroke="var(--row-line)" strokeDasharray="3 5"/>)}
   <path d={line} className="stock-coach-series" vectorEffect="non-scaling-stroke"/>
   <line x1={x(selected.time)} x2={x(selected.time)} y1="8" y2="140" className="stock-coach-crosshair"/>
   <circle cx={x(selected.time)} cy={y(selected.close)} r="4" className="stock-coach-series-dot"/>
   {points.map(p=><circle key={p.date} cx={x(p.time)} cy={y(p.close)} r={8} fill="transparent" onPointerEnter={()=>setDay(p.date)}>
    <title>{dateLabel(p.date)} · {money(p.close)}</title></circle>)}
  </svg>
  <div className="stock-coach-chart-axis"><span>{dateLabel(first.date)}</span><span>{dateLabel(last.date)}</span></div>
  <label className="stock-coach-chart-slider" htmlFor={id}>Inspect a trading day
   <input id={id} type="range" min={0} max={points.length-1} value={selectedIndex}
    aria-valuetext={(dateLabel(selected.date)??selected.date)+" "+money(selected.close)}
    onChange={e=>setDay(points[Number(e.target.value)].date)}/>
  </label>
  </>:<p className="stock-coach-chart-empty">{last?money(last.close)+" · "+dateLabel(last.date):"Verified price history is unavailable."}</p>}
  {evidence?.status==="STALE"&&last&&<small>Last available history through {dateLabel(last.date)}.</small>}
 </figure>;
}
