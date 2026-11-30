import {useState} from "react";
import {day,type Ledger} from "./ledger";
import {answerQuestion,dailySpending,questions,type Question} from "./reports";
export default function PrivateAnswers({ledger,show,onOpen}:{ledger:Ledger;show:(n:number)=>string;onOpen:(id:string)=>void}){
 const [question,setQuestion]=useState<Question|null>(null),[month,setMonth]=useState(day().slice(0,7));
 const answer=question?answerQuestion(question,ledger,day(),month):null;
 const daily=dailySpending(ledger,month),max=Math.max(1,...daily.map(d=>d.expense));
 const go=onOpen;
 return <div className="pf-columns"><section className="pf-panel"><h2>✦ Ask ATLAS</h2><small>Private answers from your recorded information · no cloud AI</small><div className="pf-intents">{questions.map(q=><button type="button" className="pf-intent" key={q} aria-pressed={question===q} onClick={()=>setQuestion(q)}>{q}</button>)}</div>
 {answer&&<div className="pf-answer" aria-live="polite"><h3>{answer.title}</h3>{answer.rows.map((r,i)=><div className="pf-review" key={i}><span>{r.label}</span><strong>{r.amount!==undefined?show(r.amount):r.text}</strong></div>)}{!answer.rows.length&&<small>No relevant records yet.</small>}<small>{answer.note}</small><button type="button" onClick={()=>go(answer.workspace==="wealth"?"pf-wealth":answer.workspace==="review"?"pf-intelligence":"pf-money")}>Review details</button></div>}</section>
 <section className="pf-panel"><h2>Spending calendar</h2><label>Report month<input type="month" value={month} onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label><div className="pf-calendar-grid">{daily.map(d=><div className="pf-calendar-day" key={d.day} aria-label={"Day "+d.day+", spending "+show(d.expense)+", refunds "+show(d.refund)} title={d.count?show(d.expense)+" spent · "+show(d.refund)+" refunded":"No recorded activity"} style={{background:d.expense?"rgba(42,139,183,"+(.12+.55*d.expense/max)+")":undefined}}>{d.day}</div>)}</div><small>Recorded payments only; missing days are not verified zero-spending days.</small><details><summary>Daily recorded amounts</summary>{daily.filter(d=>d.count>0).map(d=><div key={d.day} className="pf-review"><span>{month}-{String(d.day).padStart(2,"0")}</span><strong>{show(d.expense)} / {show(d.refund)}</strong></div>)}<small>Spending / refunds</small></details></section></div>;
}
