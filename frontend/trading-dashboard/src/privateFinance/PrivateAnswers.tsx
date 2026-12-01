import {useEffect,useMemo,useRef,useState} from "react";
import {day,type Ledger} from "./ledger";
import {agentRoute,agentAnswers,agentPriorities,requestLabel,type AgentRequest} from "./financialAgent";
import {localModelAvailable,modelRoute} from "./localModel";
const starters=["Review my finances","Analyze my spending","Grow my wealth","Plan my future","Can I afford a 12 lakh car?","Optimize my taxes"];
export default function PrivateAnswers({ledger,show,onOpen,paused=false,disabled=false}:{ledger:Ledger;show:(n:number)=>string;onOpen:(id:string)=>void;paused?:boolean;disabled?:boolean}){
 const [input,setInput]=useState(""),[turns,setTurns]=useState<AgentRequest[]>([]),[status,setStatus]=useState("");
 const [modelConsent,setModelConsent]=useState(false),[routing,setRouting]=useState(false);
 const controller=useRef<AbortController|null>(null);
 const latest=useRef<HTMLDivElement>(null);
 const now=day(), priorities=useMemo(()=>agentPriorities(ledger,now),[ledger,now]);
 const last=turns[turns.length-1]??null;
 const lastQuery=last?.kind==="tools"&&last.queries.length===1?last.queries[0]:null;
 const canFollow=!!lastQuery&&["spending","income","investment","behavior"].includes(lastQuery.tool);
 useEffect(()=>()=>controller.current?.abort(),[]);
 useEffect(()=>{if(paused){controller.current?.abort();setInput("");setTurns([]);setRouting(false);setModelConsent(false);setStatus("");}},[paused]);
 useEffect(()=>{if(disabled){controller.current?.abort();setRouting(false);}},[disabled]);
 useEffect(()=>{if(turns.length&&!paused)latest.current?.scrollIntoView?.({block:"nearest",behavior:"auto"});},[turns,paused]);
 function append(q:AgentRequest){setTurns(old=>[...old.slice(-7),q]);setStatus("");}
 async function ask(raw:string){
  if(paused||disabled||routing||!raw.trim())return;
  setInput("");setStatus("");controller.current?.abort();
  const request=agentRoute(raw,now,last);
  if(request){append(request);return;}
  const canUseModel=modelConsent&&localModelAvailable()&&!/\b(?:and|then)\b|;/i.test(raw);
  if(!canUseModel){setStatus("I could not match that to a supported financial tool. Try a suggested question or open the relevant financial tool. No action was taken.");return;}
  const abort=new AbortController();controller.current=abort;setRouting(true);
  try{const route=await modelRoute(raw,abort.signal);if(!abort.signal.aborted){if(route)append({kind:"tools",queries:[route]});else setStatus("No supported local tool found. No action was taken.");}}
  catch{if(!abort.signal.aborted)setStatus("The isolated local model is unavailable or the question is not permitted. Try a supported question.");}
  finally{if(controller.current===abort)setRouting(false);}
 }
 function clear(){controller.current?.abort();setInput("");setTurns([]);setRouting(false);setStatus("");}
 if(paused)return null;
 return <section className={"pf-agent"+(turns.length?" pf-agent-active":" pf-agent-idle")} aria-label="Personal Financial and Wealth Intelligence">
  <header className="pf-agent-intro"><span className="pf-agent-orb" aria-hidden="true">✦</span><div><small>YOUR PRIVATE FINANCIAL AGENT</small><h2>How can I help you with your money?</h2><p>Review, understand and plan your financial life. Calculations use your recorded test data, locally.</p></div></header>
  <section className="pf-agent-brief" aria-label="Your financial briefing"><div className="pf-agent-section-title"><h3>What deserves your attention</h3><button type="button" className="pf-secondary" onClick={()=>void ask("review my finances")} disabled={disabled||routing}>Review finances</button></div>
   {priorities.length?priorities.map(a=><article className="pf-agent-action" key={a.code}><span className="pf-agent-action-mark" aria-hidden="true">{a.priority===1?"!":"↗"}</span><div><strong>{a.label}</strong><small>{a.reason}</small>{a.amount!==undefined&&<strong>{show(a.amount)}</strong>}</div><button type="button" className="pf-secondary" onClick={()=>onOpen(a.target)}>Review</button></article>):<p>No priority found from the recorded information. This is not a complete financial health assessment.</p>}
   <small>Prioritized from the current ledger and evidence checks; missing records are not assumed to be zero.</small>
  </section>
  {!turns.length&&<div className="pf-agent-starters" aria-label="Suggested questions">{starters.map((q,i)=><button type="button" key={q} disabled={disabled||routing} onClick={()=>void ask(q)}><span aria-hidden="true">{["◈","↗","◇","◎","₹","%"][i]}</span>{q}<span aria-hidden="true">›</span></button>)}</div>}
  {turns.length>0&&<div className="pf-agent-conversation" aria-label="Conversation"><div className="pf-agent-section-title"><small>Session conversation · answers use current recorded information</small><button type="button" className="pf-secondary" onClick={clear}>New conversation</button></div>{turns.map((q,index)=><article className="pf-agent-turn" key={index} ref={index===turns.length-1?latest:undefined}><div className="pf-agent-user">{requestLabel(q)}</div><div className="pf-agent-response"><span className="pf-agent-response-icon" aria-hidden="true">✦</span><div className="pf-agent-response-body">{agentAnswers(q,ledger,now).map((a,i)=>{
    const bars=a.rows.filter(row=>row.amount!==undefined&&row.amount>0),chart=a.title.startsWith("Recorded spending")&&bars.length>1,max=Math.max(1,...bars.map(row=>row.amount??0));
    return <section className="pf-agent-result" key={i}><h3>{a.title}</h3>{a.rows.map((row,j)=><div className="pf-agent-result-row" key={j}><span>{row.label}</span><strong>{row.amount!==undefined?show(row.amount):row.text}</strong>{chart&&row.amount!==undefined&&row.amount>0&&<div className="pf-agent-track" aria-hidden="true"><i style={{width:row.amount/max*100+"%"}}/></div>}</div>)}<p>{a.note}</p><button type="button" className="pf-secondary" onClick={()=>onOpen(a.action??(a.workspace==="wealth"?"pf-wealth":a.workspace==="review"?"pf-intelligence":"pf-money"))}>Explore details</button></section>;
   })}</div></div></article>)}</div>}
  {canFollow&&<div className="pf-agent-followups">{["What about last month?","What about this month?"].map(q=><button type="button" className="pf-secondary" key={q} disabled={disabled||routing} onClick={()=>void ask(q)}>{q}</button>)}</div>}
  <form className="pf-agent-composer" onSubmit={e=>{e.preventDefault();void ask(input);}}><label className="pf-sr-only" htmlFor="pf-agent-question">Ask about your finances</label><input id="pf-agent-question" maxLength={180} value={input} onChange={e=>setInput(e.target.value)} placeholder="Ask about spending, wealth, goals or decisions…" required autoComplete="off" spellCheck={false} disabled={disabled||routing}/><button type="submit" disabled={disabled||routing||!input.trim()} aria-label="Send question">{routing?"Checking…":"Ask ↑"}</button></form>
  {status&&<p className="pf-agent-status" role="status">{status}</p>}
  {localModelAvailable()&&<label className="pf-inline"><input type="checkbox" checked={modelConsent} onChange={e=>{setModelConsent(e.target.checked);if(!e.target.checked){controller.current?.abort();setRouting(false);}}}/> Allow the isolated local model to classify unsupported questions</label>}
  <small className="pf-agent-privacy">Private preview · read-only agent · no transfers, orders or tax filing. Do not enter names, account details or real financial information. Conversation context stays in memory and clears when hidden or locked.</small>
  <div className="pf-agent-tools"><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-money")}>Money activity</button><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-capture")}>Connect payment sources</button><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-wealth")}>Wealth & goals</button><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-vault")}>Private vault & settings</button></div>
 </section>;
}
