import {useState} from "react";
import {day,summarize,validate,type Ledger} from "./ledger";
import {doctor} from "./operations";
import {recurringCandidates} from "./automation";
export default function AutomationInbox({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(l:Ledger)=>void}){
 const now=day(),s=summarize(ledger,now.slice(0,7)),d=doctor(ledger,now);
 const [dismissed,setDismissed]=useState<string[]>([]);
 const candidates=recurringCandidates(ledger,now).filter(c=>!dismissed.includes(c.key));
 const prior=[...ledger.budgets].filter(b=>b.month<now.slice(0,7)).sort((a,b)=>b.month.localeCompare(a.month));
 const carry=prior.filter((b,i)=>prior.findIndex(x=>x.category===b.category)===i&&!s.budgets.some(x=>x.category===b.category));
 const pending=ledger.captures.filter(c=>c.status==="Pending").length;
 const actions=[...d.alerts.filter(a=>a.kind!=="Information").map(a=>({...a,target:a.label.includes("Insurance")||a.label.includes("Loan payments")?"pf-protection":a.label.includes("category")||a.label.includes("limits")||a.label.includes("spending pace")?"pf-money":a.label.includes("Asset maturity")||a.label.includes("asset values")||a.label.includes("Goal deadlines")?"pf-wealth":"pf-intelligence"})),...(pending?[{label:"Pending payments",kind:"Review",count:pending,target:"pf-capture"}]:[])];
 const go=(id:string)=>{const e=document.getElementById(id);if(e instanceof HTMLDetailsElement)e.open=true;e?.scrollIntoView?.({block:"start"});};
 return <section className="pf-panel pf-attention"><h2>Today · your next actions</h2>
 {actions.slice(0,5).map(a=><button key={a.label} type="button" className="pf-action" onClick={()=>go(a.target)}><span>{a.label}</span><strong>{a.count??"›"}</strong></button>)}
 {!actions.length&&<small>No urgent action found in the recorded data.</small>}
 {carry.length>0&&<div className="pf-review"><span>Reuse your previous spending limits<small>{carry.length} categories · this month</small></span><button type="button" onClick={()=>onChange(validate({...ledger,budgets:[...ledger.budgets,...carry.map(b=>({...b,month:now.slice(0,7)}))]}))}>Use limits</button></div>}
 {candidates.map(c=><div key={c.key} className="pf-review"><span>Possible recurring {c.kind==="Other income"?"income":"payment"}<small>{c.category} · {c.method} · 3 similar monthly records</small></span><strong>{show(c.paise)}</strong><button type="button" onClick={()=>onChange(validate({...ledger,operations:{...ledger.operations,commitments:[...ledger.operations.commitments,{id:crypto.randomUUID(),kind:c.kind,paise:c.paise,nextOn:c.nextOn,repeat:"Monthly"}]}}))}>Track monthly</button><button type="button" onClick={()=>setDismissed(x=>[...x,c.key])}>Not now</button></div>)}
 <small>Suggestions are based on recorded patterns. No guessed payments are posted.</small></section>;
}
