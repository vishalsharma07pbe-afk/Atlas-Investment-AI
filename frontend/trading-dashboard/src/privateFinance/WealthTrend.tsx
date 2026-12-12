import {ChoiceField,ChoiceOption} from "../WorkspaceUI";
import {useState} from "react";
import {day,type Ledger} from "./ledger";
import {historyWindow,recordWealth} from "./wealthHistory";
export default function WealthTrend({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(l:Ledger)=>void}){
 const [range,setRange]=useState(90),[selected,setSelected]=useState<string|null>(null);
 const now=day(),rows=historyWindow(ledger,now,range),point=rows.find(p=>p.date===selected)??rows[rows.length-1];
 const min=Math.min(...rows.map(p=>p.net),0),max=Math.max(...rows.map(p=>p.net),1);
 const x=(date:string)=>14+332*(Date.parse(date+"T00:00:00Z")-Date.parse(now+"T00:00:00Z")+(range-1)*86400000)/Math.max(86400000,(range-1)*86400000);
 const y=(n:number)=>102-88*(n-min)/Math.max(1,max-min);
 return <section className="pf-panel"><h2>Recorded wealth over time</h2><div className="pf-category-chips">{[30,90,365,3660].map(n=><button type="button" key={n} aria-pressed={range===n} onClick={()=>{setRange(n);setSelected(null);}}>{n===3660?"All":n===365?"1 year":n+" days"}</button>)}</div>
 {rows.length>0?<><svg role="img" aria-label={rows.length+" dated recorded wealth observations; not market returns"} viewBox="0 0 360 116" className="pf-wealth-trend"><path d="M14 14H346 M14 58H346 M14 102H346" stroke="currentColor" opacity=".16" fill="none"/><polyline points={rows.map(p=>x(p.date)+","+y(p.net)).join(" ")} stroke="#20a58c" strokeWidth="2.5" strokeDasharray="4 3" fill="none"/>{rows.map(p=><circle key={p.date} cx={x(p.date)} cy={y(p.net)} r={point?.date===p.date?4:2} fill="#20a58c"/>)}</svg>
 <div className="atlas-choice-wrapper"><ChoiceField label="Recorded date" value={point?.date??""} onChange={choice=>setSelected(choice)}>{rows.map(p=><ChoiceOption key={p.date}>{p.date}</ChoiceOption>)}</ChoiceField></div>{point&&<div className="pf-review"><span>Recorded wealth<small>{point.oldestAssetDate?"Oldest asset value: "+point.oldestAssetDate:"No asset valuation date"}</small></span><strong>{show(point.net)}</strong></div>}</>:<small>No dated wealth observations in this period.</small>}
 <button type="button" onClick={()=>onChange(recordWealth(ledger))}>Record today's value</button><small>One observation per day, captured on changes. Missing dates are not reconstructed; changes include deposits, withdrawals, corrections and manually recorded prices. Not investment performance.</small></section>;
}
