import {useState} from "react";
import {day,type Ledger} from "./ledger";
import {financialHealth,spendingComparison} from "./financialHealth";
export default function FinancialHealthWorkspace({ledger,show,onOpen}:{ledger:Ledger;show:(n:number)=>string;onOpen:(id:string)=>void}){
 const now=day(),h=financialHealth(ledger,now),[days,setDays]=useState(30),w=spendingComparison(ledger,now,days);
 return <section className="pf-panel"><h2>Financial Doctor · evidence and actions</h2><small>No composite score. Results reflect recorded activity, not verified complete finances.</small>
 <div className="pf-grid"><div><small>Balance checks</small><strong>{h.checkedWallets}/3</strong></div><div><small>Conservative monthly capacity</small><strong>{h.monthly===null?"Needs checks":show(h.monthly)}</strong></div><div><small>Recorded income floor · 3 months</small><strong>{h.incomeFloor===null?"Needs history":show(h.incomeFloor)}</strong></div><div><small>Conservative savings / average income</small><strong>{h.savingsRate===null?"Needs checks":(h.savingsRate/100).toFixed(1)+"%"}</strong></div></div>
 <h3>Prioritized next actions</h3>{h.actions.map(a=><button key={a.code} className="pf-action" type="button" onClick={()=>onOpen(a.target)}><span><strong>{a.label}</strong><small>{a.priority===1?"Priority review":a.priority===2?"Review next":"Plan"} · {a.reason}</small></span>{a.amount!==undefined?<strong>{show(a.amount)}</strong>:<strong>›</strong>}</button>)}
 {!h.actions.length&&<small>No action triggered by the recorded evidence; this is not a health certification.</small>}
 <h3>Comparable recorded cash-flow periods</h3><div className="pf-category-chips">{[7,30,90,365].map(n=><button type="button" key={n} aria-pressed={days===n} onClick={()=>setDays(n)}>{n} days</button>)}</div>
 <div className="pf-columns">{[w.current,w.prior].map(v=><div key={v.start}><small>{v.start} to {v.end} · {v.observedDays} days with activity</small>{([["Income",v.income],["Net spending",v.spent],["Investment contributions",v.invested],["Redemption proceeds",v.redeemed],["Borrowed principal",v.borrowed],["Cash flow",v.cashFlow]] as const).map(([label,n])=><div className="pf-review" key={label}><span>{label}</span><strong>{v.records?show(n):"No records"}</strong></div>)}</div>)}</div>
 <small>{w.change===null?"Spending comparison withheld: one period has no records or unresolved movements.":"Recorded spending change: "+show(w.change)}. Days without activity are not verified zero-spending days.</small></section>;
}
