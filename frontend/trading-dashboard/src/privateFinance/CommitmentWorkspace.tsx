import {useState} from "react";
import {activeEntries,toPaise,validate,type Ledger} from "./ledger";
import {commitmentProgress,eligibleSettlement,settleCommitment} from "./commitmentSettlement";
export default function CommitmentWorkspace({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(l:Ledger)=>unknown}){
 const [id,setId]=useState(""),[entry,setEntry]=useState(""),[amount,setAmount]=useState(""),[error,setError]=useState("");
 const rows=commitmentProgress(ledger),selected=rows.find(r=>r.commitment.id===id);
 const eligible=selected?activeEntries(ledger).filter(e=>!ledger.operations.settlements?.some(s=>s.entryId===e.id)&&eligibleSettlement(e,selected.commitment)>0&&Math.abs(Date.parse(e.date)-Date.parse(selected.dueOn))<=31*86400000).slice(-250):[];
 const history=ledger.operations.settlements??[];
 return <details><summary>Reconcile expected and actual payments</summary><small>Link existing recorded cash activity. Only the remaining expected amount enters the forecast; no new transaction is created.</small>
 {rows.map(r=><div key={r.commitment.id} className="pf-review"><span>{r.commitment.kind}<small>{r.dueOn} · recorded {show(r.paid)}</small></span><strong>{show(r.remaining)} remaining</strong></div>)}
 <form onSubmit={e=>{e.preventDefault();if(!selected)return;try{if(onChange(settleCommitment(ledger,id,selected.dueOn,entry,toPaise(amount)))!==false){setEntry("");setAmount("");setError("");}}catch{setError("Check actual payment, expected amount and existing links.");}}}>
 <label>Expected occurrence<select required value={id} onChange={e=>{setId(e.target.value);setEntry("");setAmount("");}}><option value="">Choose</option>{rows.map(r=><option key={r.commitment.id} value={r.commitment.id}>{r.commitment.kind} · {r.dueOn} · {show(r.remaining)}</option>)}</select></label>
 <label>Recorded activity<select required value={entry} onChange={e=>{setEntry(e.target.value);const a=eligible.find(x=>x.id===e.target.value);setAmount(a&&selected?String(Math.min(eligibleSettlement(a,selected.commitment),selected.remaining)/100):"");}}><option value="">Choose</option>{eligible.map(e=><option key={e.id} value={e.id}>{e.date} · {e.kind} · {show(e.paise)}</option>)}</select></label>
 <label>Amount applied (₹)<input required inputMode="decimal" value={amount} onChange={e=>setAmount(e.target.value)}/></label><button disabled={!selected||!entry}>Link actual activity</button></form>
 {history.slice().reverse().slice(0,100).map(s=><div key={s.id} className="pf-review"><span>{s.dueOn} · {show(s.paise)}</span><button type="button" onClick={()=>{if(confirm("Undo settlement? The expected amount will be restored."))try{onChange(validate({...ledger,operations:{...ledger.operations,settlements:history.filter(x=>x.id!==s.id)}}));}catch{setError("Could not undo.");}}}>Undo</button></div>)}{error&&<p role="alert">{error}</p>}</details>;
}
