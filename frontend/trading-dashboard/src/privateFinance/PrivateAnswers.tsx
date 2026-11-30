import {useEffect,useRef,useState} from "react";
import {day,type Ledger} from "./ledger";
import {answerQuestion,dailySpending,questions,type Question} from "./reports";
import {localAnswerPlan,routeQuestionPlan,type Query,type LocalAnswer} from "./localQuestions";
import {localModelAvailable,modelRoute} from "./localModel";
export default function PrivateAnswers({ledger,show,onOpen,paused=false}:{ledger:Ledger;show:(n:number)=>string;onOpen:(id:string)=>void;paused?:boolean}){
 const [question,setQuestion]=useState<Question|null>(null),[month,setMonth]=useState(day().slice(0,7));
 const [input,setInput]=useState(""),[query,setQuery]=useState<Query[]|null>(null),[unsupported,setUnsupported]=useState(false);
 const [modelConsent,setModelConsent]=useState(false),[routing,setRouting]=useState(false),[modelStatus,setModelStatus]=useState("");
 const controller=useRef<AbortController|null>(null);
 useEffect(()=>()=>controller.current?.abort(),[]);
 useEffect(()=>{if(paused){controller.current?.abort();setInput("");setQuery(null);setQuestion(null);setRouting(false);setModelConsent(false);setModelStatus("");}},[paused]);
 async function ask(){
  const text=input,q=routeQuestionPlan(text,day());setInput("");setQuestion(null);setQuery(q);setUnsupported(!q);setModelStatus("");
  controller.current?.abort();
  if(q||!modelConsent||!localModelAvailable()||paused||/\b(?:and|then)\b|;/i.test(text))return;
  const abort=new AbortController();controller.current=abort;setRouting(true);
  try{const route=await modelRoute(text,abort.signal);if(!abort.signal.aborted){setQuery(route?[route]:null);setUnsupported(!route);setModelStatus(route?"Local model selected "+route.tool+"; calculations stay in the browser.":"No supported local tool found.");}}
  catch{if(!abort.signal.aborted)setModelStatus("Local model unavailable; use a supported question.");}
  finally{if(controller.current===abort)setRouting(false);}
 }
 const answers:LocalAnswer[]=query?localAnswerPlan(query,ledger,day()):question?[answerQuestion(question,ledger,day(),month)]:[];
 const daily=dailySpending(ledger,month),max=Math.max(1,...daily.map(d=>d.expense));
 const go=onOpen;
 return <div className="pf-columns"><section className="pf-panel"><h2>✦ Ask ATLAS</h2><small>Local answers about recorded money. Do not enter account details, names or identifiers.</small><form onSubmit={e=>{e.preventDefault();void ask();}}><label>Ask about your money<input maxLength={180} value={input} onChange={e=>setInput(e.target.value)} placeholder="How much did I spend on food last month?" required autoComplete="off" spellCheck={false}/></label><button disabled={routing||paused}>{routing?"Checking locally…":"Ask"}</button></form>{localModelAvailable()&&<label className="pf-inline"><input type="checkbox" checked={modelConsent} onChange={e=>{setModelConsent(e.target.checked);if(!e.target.checked){controller.current?.abort();setRouting(false);setModelStatus("");}}}/> Allow the isolated local model to classify unsupported questions</label>}{modelStatus&&<small role="status">{modelStatus}</small>}{unsupported&&<small role="status">This offline assistant supports the questions below and basic income, debt, budget and calendar questions. Also try “financial health”, “credit cards”, “spending breakdown” or “compare spending”. Combine up to four supported questions using “and” or “then”. It cannot answer unrestricted questions.</small>}<div className="pf-intents">{questions.map(q=><button type="button" className="pf-intent" key={q} aria-pressed={question===q} onClick={()=>{controller.current?.abort();setRouting(false);setModelStatus("");setQuestion(q);setQuery(null);setUnsupported(false);setInput("");}}>{q}</button>)}</div>
 {answers.map((answer,i)=><div key={i} className="pf-answer" aria-live="polite"><h3>{answer.title}</h3>{answer.rows.map((r,i)=><div className="pf-review" key={i}><span>{r.label}</span><strong>{r.amount!==undefined?show(r.amount):r.text}</strong></div>)}{!answer.rows.length&&<small>No relevant records yet.</small>}<small>{answer.note}</small><button type="button" onClick={()=>go(answer.action??(answer.workspace==="wealth"?"pf-wealth":answer.workspace==="review"?"pf-intelligence":"pf-money"))}>Review details</button></div>)}</section>
 <section className="pf-panel"><h2>Spending calendar</h2><label>Report month<input type="month" value={month} onChange={e=>{if(e.target.value)setMonth(e.target.value);}}/></label><div className="pf-calendar-grid">{daily.map(d=><div className="pf-calendar-day" key={d.day} aria-label={"Day "+d.day+", spending "+show(d.expense)+", refunds "+show(d.refund)} title={d.count?show(d.expense)+" spent · "+show(d.refund)+" refunded":"No recorded activity"} style={{background:d.expense?"rgba(42,139,183,"+(.12+.55*d.expense/max)+")":undefined}}>{d.day}</div>)}</div><small>Recorded payments only; missing days are not verified zero-spending days.</small><details><summary>Daily recorded amounts</summary>{daily.filter(d=>d.count>0).map(d=><div key={d.day} className="pf-review"><span>{month}-{String(d.day).padStart(2,"0")}</span><strong>{show(d.expense)} / {show(d.refund)}</strong></div>)}<small>Spending / refunds</small></details></section></div>;
}
