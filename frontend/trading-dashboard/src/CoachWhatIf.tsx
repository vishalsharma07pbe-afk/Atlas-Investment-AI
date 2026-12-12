import {ReportDialog} from "./WorkspaceUI";
import {useEffect,useRef,useState} from "react";
import CoachTerms from "./CoachTerms";
import {CoachLadder} from "./FundCoachCard";
import {MixBar} from "./PortfolioMixMap";
import {buildMix,redirectSip,type MixInput} from "./portfolioMix";
import {buildRequest,EMPTY,ENDPOINT,MANDATE_ENDPOINT,type Form,type FundMovesSummary,type Mandate,type SessionAnswer,type SessionMove} from "./coachSession";

/** Every word this panel adds on its own sits here. The step sentences and the reasons come from the server. */
const TEXT={
 title:"What if: try your own numbers",
 privacyShort:"Your numbers stay in this tab and are not saved.",open:"Type your numbers",
 privacy:"The numbers you type stay in this browser tab for this visit. They are sent once to work out an answer and are not saved anywhere. Close the tab and they are gone.",
 intro:"Fill in only what you want to try. A step that needs a number you have not typed stays switched off.",
 button:"Show me what this suggests",working:"Working it out…",
 failed:"We could not work this out right now. Nothing was saved.",
 ladderHead:"The steps, gentlest first",
 none:"Nothing to change with these numbers.",
 fold:"See the numbers",costs:"Costs",doNothing:"If you do nothing",wouldChange:"What would change our view",sources:"Sources",
 nextCheck:"Next check:",otherStep:"Another step to look at",mixBefore:"If the SIP keeps going to",mixAfter:"If part of it goes to",
 mixNote:"This shows the next 12 months of that amount only. Nothing is redeemed and no growth is assumed.",
 cells:"Each step in plain words",
 fields:{investable:"Money you can put into investments each month (₹)",expenses:"Your monthly living costs (₹)",emergency:"Emergency savings, kept separate (₹)",
  goalAmount:"Goal amount (₹)",goalDate:"Goal date",setAside:"Money already set aside for this goal (₹, optional)",returnPct:"Yearly return you want to assume (%)",needAmount:"Cash you will need soon (₹)",needDate:"When you will need it",
  lump:"One-time money to invest (₹)",lumpDate:"When you could need it back",mix:"Your target mix, % of fund money"}
};
type Props={summary:FundMovesSummary;diversification:MixInput&{fund_category_exposure:{label:string;weight_percent:number}[]};onCapped?:(codes:string[],note:string)=>void};

async function readMandate():Promise<Mandate|null>{
 try{
  const r=await fetch(MANDATE_ENDPOINT,{cache:"no-store"});
  if(!r.ok)return null;
  const j=await r.json();
  const m=j?.active?j.mandate:null;
  return m&&typeof m.cash==="number"&&typeof m.reserve==="number"?{cash:m.cash,reserve:m.reserve,cashDate:String(m.cashDate),validThrough:String(m.validThrough),consent:m.consent===true}:null;
 }catch{return null;}
}

export default function CoachWhatIf({summary,diversification,onCapped}:Props){
 const [form,setForm]=useState<Form>(EMPTY);
 const [answer,setAnswer]=useState<SessionAnswer|null>(null);
 const [formOpen,setFormOpen]=useState(false);
 const [error,setError]=useState("");const [busy,setBusy]=useState(false);
 const request=useRef<AbortController|null>(null);
 useEffect(()=>()=>request.current?.abort(),[]);
 const categories=diversification.fund_category_exposure.filter(c=>c.label!=="Unknown"&&c.weight_percent>0);
 const set=(k:keyof Omit<Form,"mix">)=>(e:{target:{value:string}})=>setForm(f=>({...f,[k]:e.target.value}));
 async function submit(){
  if(request.current)return;
  const active=new AbortController();
  request.current=active;
  setError("");setBusy(true);
  try{
   const mandate=await readMandate();
   if(active.signal.aborted)return;
   const built=buildRequest(form,summary,categories,mandate);
   if("error" in built){setError(built.error);return;}
   const r=await fetch(ENDPOINT,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(built.body),cache:"no-store",signal:active.signal});
   if(!r.ok)throw Error("bad");
   const a:SessionAnswer=await r.json();
   if(active.signal.aborted)return;
   setAnswer(a);setForm(EMPTY);setFormOpen(false);onCapped?.(a.suppressed_existing,a.cap_note);
  }catch{if(!active.signal.aborted){setAnswer(null);setError(TEXT.failed);}}
  finally{if(request.current===active){request.current=null;setBusy(false);}}
 }
 function toggleForm(open:boolean){
  if(!open){
   request.current?.abort();request.current=null;setBusy(false);setForm(EMPTY);setError("");
  }
  setFormOpen(open);
 }
 const field=(k:keyof Omit<Form,"mix">,type:"text"|"date"="text")=><label key={k}>{TEXT.fields[k]}
  <input type={type} inputMode={type==="text"?"decimal":undefined} autoComplete="off" value={form[k]} onChange={set(k)}/></label>;
 const mix=buildMix(diversification);
 const picture=(m:SessionMove)=>{
  if(!m.from_category||!m.to_category)return null;
  const r=redirectSip(mix,Number(m.amount),12,m.from_category,m.to_category);
  return r?<div><h5>{TEXT.mixBefore} {m.from_category}</h5><MixBar title="Mix if the SIP stays" slices={r.before}/>
   <h5>{TEXT.mixAfter} {m.to_category}</h5><MixBar title="Mix if part of the SIP moves" slices={r.after}/><p className="muted tiny">{TEXT.mixNote}</p></div>:null;
 };
 return <section className="doctor-item coach-whatif" aria-label={TEXT.title}>
  <h3>{TEXT.title}</h3>
  <p className="muted tiny">{TEXT.privacyShort}</p>
  <ReportDialog title={TEXT.open} open={formOpen} onOpenChange={toggleForm}>
   <p className="muted tiny">{TEXT.privacy}</p><p className="muted tiny">{TEXT.intro}</p>
  <div className="compact-data-form">
   {field("investable")}{field("expenses")}{field("emergency")}{field("goalAmount")}{field("goalDate","date")}{field("setAside")}{field("returnPct")}
   {field("needAmount")}{field("needDate","date")}{field("lump")}{field("lumpDate","date")}
  </div>
  {categories.length>0&&<fieldset className="compact-data-form"><legend>{TEXT.fields.mix}</legend>
   {categories.map(c=><label key={c.label}>{c.label}<input type="text" inputMode="decimal" autoComplete="off" value={form.mix[c.label]??""}
     onChange={e=>setForm(f=>({...f,mix:{...f.mix,[c.label]:e.target.value}}))}/></label>)}
  </fieldset>}
  <button type="button" className="secondary" disabled={busy} onClick={submit}>{busy?TEXT.working:TEXT.button}</button>
  {error&&<p role="alert">{error}</p>}
  </ReportDialog>
  {answer&&<div role="status" aria-live="polite">
   <p className="muted tiny">{TEXT.ladderHead}</p>
   <CoachLadder rungs={answer.ladder} current={answer.ladder.find(r=>r.state==="CURRENT")?.rung??1}/>
   {answer.moves.length===0&&<p>{TEXT.none}</p>}
   {answer.moves.map((m,i)=>{
    const body=<article key={m.rung+m.scheme_code+m.cell} className="coach-move">
     <p><strong>{m.headline}</strong></p><small>{TEXT.nextCheck} {m.review_on}</small>
     <ReportDialog title={TEXT.fold} retainContent>
      <p><b>{TEXT.costs}:</b></p><ul>{m.costs.map(c=><li key={c}>{c}</li>)}</ul>
      <p><b>{TEXT.doNothing}:</b> {m.do_nothing}</p>
      <p><b>{TEXT.wouldChange}:</b></p><ul>{m.what_would_change_our_view.map(c=><li key={c}>{c}</li>)}</ul>
      <ul>{m.numbers.map(c=><li key={c}>{c}</li>)}</ul>
      {picture(m)}
      <p><b>{TEXT.sources}:</b></p><ul>{m.sources.map(s=><li key={s.name}>{s.name}, dated {s.date}</li>)}</ul>
     </ReportDialog>
    </article>;
    return i===0?body:<ReportDialog title={TEXT.otherStep} key={m.rung+m.scheme_code+m.cell} retainContent>{body}</ReportDialog>;
   })}
   {answer.also_noticed.length>0&&<p className="muted tiny">{answer.cap_note}</p>}
   <CoachTerms strings={[TEXT.ladderHead,TEXT.none,...answer.moves.slice(0,1).map(m=>m.headline),...answer.ladder.filter(r=>r.state==="CURRENT").map(r=>r.label),answer.cap_note??"",answer.notice]}/>
   <ReportDialog title={TEXT.cells} retainContent>
    <ul className="muted tiny">{answer.cells.map(c=><li key={c.cell}>Step {c.rung} ({c.cell}): {c.text}</li>)}</ul>
    <ul className="muted tiny">{answer.ladder.filter(r=>r.reason).map(r=><li key={r.rung}>Step {r.rung}, {r.label}: {r.reason}</li>)}</ul>
   </ReportDialog>
   <p className="muted tiny">{answer.notice}</p>
  </div>}
 </section>;
}
