import {ReportDialog} from "./WorkspaceUI";
import {useState} from "react";

type Scenario="careful"|"middle"|"hopeful";
type Variant={variant:"current"|"raised"|"lowered";monthly:string;monthly_change:string;contributed:string;contributed_change:string;
 projected_value:Record<Scenario,string>;projected_value_change:Record<Scenario,string>};
export type WhatIfResult={years:number;assumed_annual_returns_pct:Record<Scenario,string>;variants:Variant[];summary:{raise:string;lower:string};notice:string};

const NAMES:Record<Variant["variant"],string>={current:"As it is",raised:"If you raise it",lowered:"If you lower it"};
const rupees=(v:string)=>"₹"+Number(v).toLocaleString("en-IN",{maximumFractionDigits:0});

/** Raise or lower a SIP, side by side. A picture first; the three return cases sit one tap away. */
export function WhatIfView({result}:{result:WhatIfResult}){
 const top=Math.max(...result.variants.map(v=>Number(v.projected_value.middle)),1);
 return <div role="status" className="sip-whatif">
  <ul className="sip-whatif-bars" aria-label="Projected value in the middle case">
   {result.variants.map(v=><li key={v.variant}>
    <span>{NAMES[v.variant]}</span>
    <span className="sip-whatif-track" role="img" aria-label={NAMES[v.variant]+": "+rupees(v.projected_value.middle)}><i style={{width:Math.max(2,Number(v.projected_value.middle)/top*100)+"%"}}/></span>
    <span><strong>{rupees(v.monthly)}</strong> a month · about {rupees(v.projected_value.middle)} after {result.years} years</span>
   </li>)}
  </ul>
  <p>{result.summary.raise}</p>
  <p>{result.summary.lower}</p>
  <ReportDialog title="See all three cases" retainContent>
   <div className="tablewrap"><table><thead><tr><th>Monthly SIP</th>{(["careful","middle","hopeful"] as const).map(s=><th key={s}>{s[0].toUpperCase()+s.slice(1)} ({result.assumed_annual_returns_pct[s]}% a year)</th>)}</tr></thead>
    <tbody>{result.variants.map(v=><tr key={v.variant}><td>{rupees(v.monthly)}</td>{(["careful","middle","hopeful"] as const).map(s=><td key={s}>{rupees(v.projected_value[s])}</td>)}</tr>)}</tbody></table></div>
  </ReportDialog>
  <p className="muted tiny">{result.notice}</p>
 </div>;
}

export default function SipWhatIf(){
 const [monthly,setMonthly]=useState("10000"),[years,setYears]=useState("10"),[change,setChange]=useState("25");
 const [result,setResult]=useState<WhatIfResult|null>(null),[error,setError]=useState(""),[loading,setLoading]=useState(false);
 async function run(){
  setError("");setResult(null);setLoading(true);
  try{
   if([monthly,years,change].some(x=>!x.trim()||!Number.isFinite(Number(x))))throw Error("Enter numbers only.");
   const response=await fetch("/intelligence/api/v1/intelligence/mutual-funds/sip-what-if",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({monthly_contribution:monthly,years:Number(years),raise_pct:change,lower_pct:change})});
   if(!response.ok)throw Error("Those numbers are outside what we can show. Check them and try again.");
   setResult(await response.json());
  }catch(e){setError(e instanceof Error?e.message:"The what-if is unavailable right now.");}
  finally{setLoading(false);}
 }
 return <section className="panel glass" aria-label="Raise or lower your SIP">
  <div className="sectionhead"><div><small className="section-kicker">FUND PLANNING · RESEARCH ONLY</small><h2>What if I raise or lower my SIP?</h2></div><span className="tag">ILLUSTRATIVE</span></div>
  <p className="muted tiny">See the effect of a change before deciding. Only you know whether your budget allows it.</p>
  <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(160px,1fr))",gap:12}}>
   {([["Monthly SIP now (₹)",monthly,setMonthly],["For how many years",years,setYears],["Change by (%)",change,setChange]] as const).map(([label,value,set])=><label key={label}>{label}<input type="number" value={value} onChange={e=>set(e.target.value)}/></label>)}
  </div>
  <button className="secondary" disabled={loading} onClick={run}>{loading?"Working…":"Show the difference"}</button>
  {error&&<p role="alert">{error}</p>}
  {result&&<WhatIfView result={result}/>}
 </section>;
}
