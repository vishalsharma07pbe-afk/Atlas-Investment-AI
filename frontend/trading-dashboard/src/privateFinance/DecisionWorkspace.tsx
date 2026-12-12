import {ReportDialog,ChoiceField,ChoiceOption} from "../WorkspaceUI";
import {useEffect,useState} from "react";
import SuitabilityWorkspace from "./SuitabilityWorkspace";
import {day,toPaise,type Ledger} from "./ledger";
import {integratedPlan} from "./integratedPlan";
import {compareAllocations,goalAlternatives,scenarioKinds,type Alternative,type ScenarioKind} from "./decisionEngine";
const zero=(v:string)=>v==="0"||v==="0.00"?0:toPaise(v);
function percent(v:string){if(!/^-?\d{1,3}(\.\d{1,2})?$/.test(v))throw Error("Invalid percentage");return Math.round(Number(v)*100);}
type Draft={kind:ScenarioKind;confirmed:boolean;lock:string;cap:string;rate:string;adverse:string;exit:string};
const fresh=(kind:ScenarioKind):Draft=>({kind,confirmed:false,lock:"",cap:"",rate:"",adverse:"",exit:""});
export default function DecisionWorkspace({ledger,show}:{ledger:Ledger;show:(n:number)=>string}){
 const p=integratedPlan(ledger,day()),[manual,setManual]=useState(""),[months,setMonths]=useState(""),[liquid,setLiquid]=useState(""),[loss,setLoss]=useState(""),[inflation,setInflation]=useState(""),[stress,setStress]=useState(20);
 const [rows,setRows]=useState<Draft[]>([fresh("Cash reserve"),fresh("Fixed income")]),[result,setResult]=useState<ReturnType<typeof compareAllocations>|null>(null),[error,setError]=useState("");
 const goal=goalAlternatives(ledger,day(),stress*100);
 const cap=p.cashBoundary===null?manual:p.cashBoundary/100+"";
 useEffect(()=>setResult(null),[cap]);
 function edit(i:number,patch:Partial<Draft>){setRows(old=>old.map((r,j)=>j===i?{...r,...patch}:r));setResult(null);}
 function run(){try{
  if(!cap||!months||!liquid||!loss||!inflation||rows.some(r=>!r.lock||!r.cap||!r.rate||!r.adverse||!r.exit))throw Error();
  const capital=zero(cap);
  const alternatives:Alternative[]=rows.map(r=>({kind:r.kind,eligible:r.confirmed,lockMonths:Number(r.lock),maxAllocation:zero(r.cap),annualNetBps:percent(r.rate),adverseTotalBps:percent(r.adverse),exitCostBps:percent(r.exit)}));
  setResult(compareAllocations({capital,months:Number(months),liquidRequired:zero(liquid),maxLoss:zero(loss),inflationBps:percent(inflation)},alternatives));setError("");
 }catch{setResult(null);setError("Check every assumption, eligibility, allocation limit and time period.");}}
 return <div className="pf-overview"><SuitabilityWorkspace ledger={ledger} show={show}/><section className="pf-panel"><h2>Can I reach my goals?</h2>
 <label>What if monthly savings fall by {stress}%?<input type="range" min={0} max={100} step={5} value={stress} onChange={e=>setStress(Number(e.target.value))}/></label>
 <div className="pf-grid"><div><small>Recorded monthly capacity</small><strong>{goal.monthly===null?"Needs checks":show(goal.monthly)}</strong></div><div><small>Reduced savings scenario</small><strong>{goal.stress===null?"—":show(goal.stress)}</strong></div></div>
 {goal.rows.map(g=><div key={g.id} className="pf-review"><span>{g.kind}<small>{g.required===null?"Review deadline":"Needs "+show(g.required)+" monthly"}</small></span><strong>{g.stressedGap===null?"—":g.stressedGap?show(g.stressedGap)+" gap":"Covered"}</strong>{g.extraMonths!==null&&g.extraMonths>0&&<small>+{g.extraMonths} months if funded alone</small>}</div>)}
 <small>Individual scenarios; existing assets use recorded values, not guaranteed liquidation proceeds. Check shared funding before committing.</small></section>
 <section className="pf-panel"><h2>Compare investment scenarios</h2>
 <small>Use only hypothetical net return assumptions and confirmed eligibility. No actual product ranking, rate claim or recommendation. Capital protection here is a scenario constraint, not a guarantee.</small>
 <form onChange={()=>setResult(null)} onSubmit={e=>{e.preventDefault();run();}}>
 {p.cashBoundary===null?<label>Hypothetical capital (₹)<input inputMode="decimal" required value={manual} onChange={e=>setManual(e.target.value)}/></label>:<div className="pf-review"><span>Recorded cash after reserves</span><strong>{show(p.cashBoundary)}</strong></div>}
 <div className="pf-columns"><label>Investment period (months)<input required inputMode="numeric" value={months} onChange={e=>setMonths(e.target.value)}/></label><label>Money to remain accessible even in adverse scenario (₹)<input required inputMode="decimal" value={liquid} onChange={e=>setLiquid(e.target.value)}/></label><label>Maximum modeled loss (₹)<input required inputMode="decimal" value={loss} onChange={e=>setLoss(e.target.value)}/></label><label>Assumed annual inflation (%)<input required inputMode="decimal" value={inflation} onChange={e=>setInflation(e.target.value)}/></label></div>
 {rows.map((r,i)=><ReportDialog title={r.kind} key={i} inline retainContent><div className="atlas-choice-wrapper"><ChoiceField label="Asset type" value={r.kind} onChange={choice=>edit(i,{kind:choice as ScenarioKind,confirmed:false})}>{scenarioKinds.map(k=><ChoiceOption key={k}>{k}</ChoiceOption>)}</ChoiceField></div><div className="pf-columns">
 {([["lock","Months until accessible"],["cap","Maximum allocation (₹)"],["rate","Annual net return assumption (%)"],["adverse","Adverse total return over period (%) · zero or negative"],["exit","Exit cost (%)"]] as const).map(([key,label])=><label key={key}>{label}<input required inputMode="decimal" value={r[key]} onChange={e=>edit(i,{[key]:e.target.value})}/></label>)}</div><label className="pf-inline"><input type="checkbox" checked={r.confirmed} onChange={e=>edit(i,{confirmed:e.target.checked})}/> Eligibility and entered allocation limit confirmed for this scenario</label>{rows.length>1&&<button type="button" onClick={()=>{setRows(x=>x.filter((_,j)=>i!==j));setResult(null);}}>Remove</button>}</ReportDialog>)}
 {rows.length<4&&<button type="button" onClick={()=>{setRows(x=>[...x,fresh(scenarioKinds.find(k=>!x.some(r=>r.kind===k))??"Gold")]);setResult(null);}}>Add alternative</button>}<button>Compare feasible allocations</button></form>
 {result&&<><strong>{result.feasible?result.feasible+" modeled allocations meet entered constraints":"No allocation found on the 5% grid"}</strong>{result.excluded.length>0&&<small>Excluded: {result.excluded.join(", ")}</small>}
 {result.choices.map(({label,row})=><section key={label} className="pf-panel"><h3>{label}</h3>{row.allocations.map(a=><div key={a.kind} className="pf-bar-row"><span>{a.kind}</span><strong>{show(a.paise)}</strong><div className="pf-track"><i style={{width:a.paise/Math.max(1,row.allocations.reduce((s,x)=>s+x.paise,0))*100+"%"}}/></div></div>)}<div className="pf-review"><span>Modeled net value in today's money</span><strong>{show(row.real)}</strong></div><div className="pf-review"><span>Adverse modeled loss</span><strong>{show(row.loss)}</strong></div><div className="pf-review"><span>Accessible in adverse scenario</span><strong>{show(row.liquid)}</strong></div></section>)}</>}
 {error&&<p role="alert">{error}</p>}<small>Compares a bounded 5% allocation grid, no leverage. Annual returns are nominal rates compounded monthly; user enters net return after recurring fees/tax and a separate exit deduction. Adverse input is total-period loss, not a probability or worst-case bound. No guarantee, automatic transaction or live recommendation.</small></section></div>;
}
