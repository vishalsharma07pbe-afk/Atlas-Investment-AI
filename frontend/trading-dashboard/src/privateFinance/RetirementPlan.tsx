import {useState} from "react";
import {day,toPaise,type Ledger} from "./ledger";
import {integratedPlan} from "./integratedPlan";
import {protection} from "./reports";
import {retirementStress} from "./longTermFinance";
const money=(s:string)=>/^0(?:\.0{1,2})?$/.test(s)?0:toPaise(s);
function percent(s:string){if(!/^-?\d{1,2}(\.\d{1,2})?$/.test(s))throw Error();return Math.round(Number(s)*100);}
function count(s:string){if(!/^\d{1,3}$/.test(s))throw Error();return Number(s);}
export default function RetirementPlan({ledger,show}:{ledger:Ledger;show:(n:number)=>string}){
 const now=day(),p=integratedPlan(ledger,now),essential=protection(ledger,now).monthlyEssential;
 const assets=ledger.assets.filter(a=>["PPF","EPF","NPS"].includes(a.kind)&&a.valuePaise>0);
 // Existing assets committed to nonretirement goals cannot be counted twice.
 const starting=assets.reduce((n,a)=>{const other=ledger.goals.filter(g=>g.kind!=="Retirement").flatMap(g=>g.links??[]).filter(l=>l.assetId===a.id).reduce((s,l)=>s+l.shareBps,0);return n+Math.floor(a.valuePaise*(10000-other)/10000);},0);
 const [fields,setFields]=useState<Record<string,string>>({}),[accepted,setAccepted]=useState(false),[input,setInput]=useState<Omit<Parameters<typeof retirementStress>[0],"starting">|null>(null),[error,setError]=useState("");
 const v=(k:string)=>fields[k]??"",change=(k:string,val:string)=>{setFields(f=>({...f,[k]:val}));setInput(null);setError("");};
 let result:ReturnType<typeof retirementStress>|null=null;
 if(input&&accepted){try{result=retirementStress({...input,starting});}catch{/* changed balances outside supported range */}}
 const fieldsList=[["monthly","Monthly retirement savings (₹)"],["spending","Monthly spending in today's money (₹)"],["pension","Expected inflation-linked monthly pension at retirement (₹)"],["until","Years until retirement"],["duration","Years in retirement"],["inflation","Assumed yearly inflation (%)"],["growth","Assumed yearly net savings return (%)"],["real","Assumed yearly real return in retirement (%)"]];
 return <section className="pf-panel"><h2>Retirement outlook</h2><div className="pf-review"><span>Recorded PPF, EPF and NPS available for retirement</span><strong>{assets.length?show(starting):"No records"}</strong></div><small>Excludes shares assigned to other goals. Recorded amounts are not verified or guaranteed accessible.</small>
 <details><summary>Plan retirement income</summary><form onSubmit={e=>{e.preventDefault();try{if(fieldsList.some(([k])=>!v(k))||!accepted)throw Error();const x={monthly:money(v("monthly")),spendingToday:money(v("spending")),pensionAtRetirement:money(v("pension")),monthsToRetirement:count(v("until"))*12,retirementMonths:count(v("duration"))*12,inflationBps:percent(v("inflation")),accumulationBps:percent(v("growth")),retirementRealBps:percent(v("real"))};retirementStress({...x,starting});setInput(x);setError("");}catch{setInput(null);setError("Check your assumptions, amounts and periods.");}}}>
 {p.monthly!==null&&<button type="button" onClick={()=>change("monthly",String(p.monthly!/100))}>Use recorded monthly saving capacity</button>}
 {essential!==null&&<button type="button" onClick={()=>change("spending",String(essential/100))}>Start with recorded essential spending</button>}
 <div className="pf-columns">{fieldsList.map(([k,label])=><label key={k}>{label}<input required inputMode="decimal" value={v(k)} onChange={e=>change(k,e.target.value)}/></label>)}</div>
 <label className="pf-inline"><input type="checkbox" checked={accepted} onChange={e=>{setAccepted(e.target.checked);setInput(null);}}/> I checked access to these retirement assets, expected pension, other goal commitments, taxes and fees in my assumptions.</label><button disabled={!accepted}>Compare retirement scenarios</button></form></details>
 {result&&<>{([["Entered assumptions",result.base],["Lower returns & longer life",result.adverse]] as const).map(([label,row])=><div className="pf-panel" key={label}><h3>{label}</h3><div className="pf-review"><span>Modeled retirement balance</span><strong>{show(row.projected)}</strong></div><div className="pf-review"><span>Capital needed at retirement</span><strong>{show(row.required)}</strong></div><div className="pf-track" aria-label="Modeled funding progress"><i style={{width:Math.min(100,row.projected/Math.max(1,row.required)*100)+"%"}}/></div><div className="pf-review"><span>Monthly spending not covered by pension</span><strong>{show(row.gap)}</strong></div><div className="pf-review"><span>Modeled funding shortfall</span><strong>{show(row.shortfall)}</strong></div></div>)}</>}
 <small>Monthly end-period contributions and withdrawals; retirement values in retirement-start rupees. Pension must rise with inflation for this model. Stress lowers saving return by 3 percentage points and real retirement return by 2, adds five years (within supported range). No probability, guaranteed withdrawal, statutory EPF/PPF/NPS calculation or pension entitlement.</small>{error&&<p role="alert">{error}</p>}</section>;
}
