import {ChoiceField,ChoiceOption} from "../WorkspaceUI";
import {useState} from "react";
import {activeEntries,isCreditMethod,isReceipt,resolveMatch,toPaise,validate,type Ledger} from "./ledger";
export default function SplitRefundWorkspace({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(l:Ledger)=>unknown}){
 const [original,setOriginal]=useState(""),[receipt,setReceipt]=useState(""),[amounts,setAmounts]=useState<Record<string,string>>({}),[error,setError]=useState("");
 const rows=activeEntries(ledger),linked=ledger.operations.matches.filter(m=>m.kind==="Refund"||m.kind==="Reimbursement"),originals=rows.filter(e=>e.kind==="Expense"&&e.expenseSplit),selected=originals.find(e=>e.id===original);
 const remaining=(category:string,paise:number)=>paise-linked.filter(m=>m.leftId===original).reduce((n,m)=>n+(m.allocation?.find(p=>p.category===category)?.paise??0),0);
 const receipts=selected?rows.filter(e=>e.date>=selected.date&&e.id!==selected.id&&!ledger.operations.matches.some(m=>m.rightId===e.id||m.leftId===e.id)&&(e.kind==="Refund"&&e.method===selected.method||isReceipt(e.kind)&&!isCreditMethod(e.method))):[];
 const received=receipts.find(e=>e.id===receipt);
 if(!originals.length&&!linked.some(m=>m.allocation))return null;
 return <section className="pf-panel"><h2>Refunds for split expenses</h2><small>Allocate the exact received amount to the original categories. No category can be refunded beyond its recorded cost.</small>
 <form onSubmit={e=>{e.preventDefault();if(!selected||!received)return;try{
 const allocation=selected.expenseSplit!.flatMap(p=>{const value=(amounts[p.category]??"").trim();return !value||/^0(?:\.0{1,2})?$/.test(value)?[]:[{category:p.category,paise:toPaise(value)}];});
 const next=resolveMatch(ledger,{id:crypto.randomUUID(),leftId:original,rightId:receipt,kind:received.kind==="Refund"?"Refund":"Reimbursement",allocation});
 if(onChange(next)!==false){setOriginal("");setReceipt("");setAmounts({});setError("");}
 }catch{setError("Check the receipt total and remaining amount for each category.");}}}>
 <div className="atlas-choice-wrapper"><ChoiceField label="Original split expense" required value={original} onChange={choice=>{setOriginal(choice);setReceipt("");setAmounts({});}}><ChoiceOption value="">Choose</ChoiceOption>{originals.map(e=><ChoiceOption key={e.id} value={e.id}>{e.date} · {show(e.paise)}</ChoiceOption>)}</ChoiceField></div>
 {selected&&<><div className="atlas-choice-wrapper"><ChoiceField label="Refund or reimbursement" required value={receipt} onChange={choice=>{setReceipt(choice);setAmounts({});}}><ChoiceOption value="">Choose</ChoiceOption>{receipts.map(e=><ChoiceOption key={e.id} value={e.id}>{e.date} · {e.kind} · {show(e.paise)}</ChoiceOption>)}</ChoiceField></div>{received&&<><small>Allocate {show(received.paise)}</small>{selected.expenseSplit!.map(p=><label key={p.category}>{p.category} · remaining {show(remaining(p.category,p.paise))}<input inputMode="decimal" value={amounts[p.category]??""} onChange={e=>setAmounts(old=>({...old,[p.category]:e.target.value}))}/></label>)}<button>Confirm allocation</button></>}</>}
 </form>{linked.filter(m=>m.allocation).map(m=><div className="pf-review" key={m.id}><span>{m.kind}<small>{m.allocation!.map(p=>p.category+" "+show(p.paise)).join(" · ")}</small></span><button type="button" onClick={()=>{if(confirm("Undo this refund allocation and restore the original receipt classification?"))try{onChange(validate({...ledger,operations:{...ledger.operations,matches:ledger.operations.matches.filter(x=>x.id!==m.id)}}));}catch{setError("Could not undo allocation.");}}}>Undo</button></div>)}{error&&<p role="alert">{error}</p>}</section>;
}
