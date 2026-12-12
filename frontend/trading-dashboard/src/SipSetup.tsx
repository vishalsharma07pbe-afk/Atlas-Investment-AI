import {useEffect,useState} from "react";
import {WorkspaceFilters} from "./WorkspaceUI";
import {saveSipWithHistory} from "./sipBackfill";

type Row={due:string;navDate:string|null;nav:number|null;amount:number;units:number|null;skipped:boolean};
type Preview={start_date:string;rows:Row[];units:number;invested:number;average_cost:number|null;next_installment_date:string;awaiting_nav:boolean};
type Adjust={amount?:number;skip?:boolean};
const inr=(v:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(v);
const day=(v:string)=>new Date(v+"T00:00:00").toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"});
const todayIso=()=>new Date().toISOString().slice(0,10);

/** SIP entry: the owner gives an amount and either the start date or how many installments were paid; ATLAS calculates, the owner reviews and edits, then approves. */
export default function SipSetup({fund,onSaved,busy=false}:{fund:{scheme_code:number;scheme_name:string}|null;onSaved:(message:string)=>void|Promise<void>;busy?:boolean}){
  const [amount,setAmount]=useState("5000"),[mode,setMode]=useState("DATE"),[start,setStart]=useState(todayIso());
  const [paid,setPaid]=useState("6"),[dom,setDom]=useState("8");
  const [adjust,setAdjust]=useState<Record<string,Adjust>>({}),[preview,setPreview]=useState<Preview|null>(null);
  const [requested,setRequested]=useState(false),[error,setError]=useState(""),[saving,setSaving]=useState(false);
  const code=fund?.scheme_code;
  const ready=Boolean(code)&&Number(amount)>0&&(mode==="DATE"?Boolean(start):Number(paid)>=1&&Number(dom)>=1&&Number(dom)<=31);
  const body=()=>({schemeCode:code,monthlyAmount:Number(amount),...(mode==="DATE"?{startDate:start}:{installmentsPaid:Number(paid),dayOfMonth:Number(dom)}),
    adjustments:Object.entries(adjust).map(([dueDate,a])=>({dueDate,amount:a.amount,skip:a.skip===true}))});
  useEffect(()=>{setPreview(null);setRequested(false);setAdjust({});},[code,mode]);
  useEffect(()=>{
    if(!requested||!ready)return;
    const controller=new AbortController();
    const timer=window.setTimeout(async()=>{
      try{const response=await fetch("/api/v1/research-workspace/sip-plans/preview",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body()),signal:controller.signal});
        if(!response.ok)throw Error((await response.json().catch(()=>null))?.message||"Could not calculate the SIP");
        setPreview(await response.json());setError("");}
      catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:"Could not calculate the SIP");}
    },250);
    return()=>{window.clearTimeout(timer);controller.abort();};
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[requested,code,amount,mode,start,paid,dom,JSON.stringify(adjust)]);
  function edit(due:string,change:Adjust){setAdjust(previous=>({...previous,[due]:{...previous[due],...change}}));}
  function stepFrom(index:number){
    if(!preview)return;const value=preview.rows[index].amount;
    setAdjust(previous=>{const next={...previous};preview.rows.slice(index).forEach(r=>{next[r.due]={...next[r.due],amount:value};});return next;});
  }
  async function approve(){
    if(!fund||!preview)return;setSaving(true);setError("");
    try{const message=await saveSipWithHistory({schemeCode:fund.scheme_code,schemeName:fund.scheme_name,monthlyAmount:Number(amount),startDate:preview.start_date,
        adjustments:Object.entries(adjust).map(([dueDate,a])=>({dueDate,amount:a.amount,skip:a.skip===true}))});
      await onSaved(message);setPreview(null);setRequested(false);setAdjust({});}
    catch(e){setError(e instanceof Error?e.message:"SIP could not be saved");}finally{setSaving(false);}
  }
  return <div className="sip-setup">
    <div className="sip-setup-grid">
      <label><span>Monthly SIP amount</span><input aria-label="Monthly SIP amount" type="number" min="1" step="1" value={amount} onChange={e=>setAmount(e.target.value)}/></label>
      <label><span>What do you remember?</span><WorkspaceFilters label="SIP start entry" value={mode} onChange={setMode} options={[{id:"DATE",label:"Start date"},{id:"COUNT",label:"Installments paid"}]}/></label>
      {mode==="DATE"
        ?<label><span>SIP start date (first installment)</span><input aria-label="SIP start date" type="date" max={todayIso()} value={start} onChange={e=>setStart(e.target.value)}/></label>
        :<><label><span>Installments paid so far</span><input aria-label="Installments paid" type="number" min="1" max="360" value={paid} onChange={e=>setPaid(e.target.value)}/></label>
          <label><span>Usual SIP day of the month</span><input aria-label="SIP day of month" type="number" min="1" max="31" value={dom} onChange={e=>setDom(e.target.value)}/></label></>}
    </div>
    <button type="button" className="secondary" disabled={!ready||busy||saving} onClick={()=>setRequested(true)}>{preview?"Recalculate":"Calculate my SIP"}</button>
    {error&&<p role="alert" className="holding-notice">{error}</p>}
    {preview&&<section className="sip-review" aria-label="Review calculated SIP">
      <p className="muted tiny">Calculated at the official NAV of each date. Change an amount for a step-up or step-down, or skip a month you missed, then approve. Nothing is saved until you approve.</p>
      <div className="holdings-category-summary"><article><span>Installments</span><strong>{preview.rows.filter(r=>!r.skipped).length}</strong></article><article><span>Units</span><strong>{preview.units}</strong></article><article><span>Invested</span><strong>{inr(preview.invested)}</strong></article><article><span>Average NAV</span><strong>{preview.average_cost==null?"—":inr(preview.average_cost)}</strong></article></div>
      <div className="tablewrap sip-review-table"><table><thead><tr><th>#</th><th>DUE</th><th>NAV</th><th>AMOUNT (₹)</th><th>UNITS</th><th/></tr></thead><tbody>
        {preview.rows.map((r,i)=><tr key={r.due} className={r.skipped?"paused":""}><td>{i+1}</td><td>{day(r.due)}</td><td>{r.nav==null?"—":inr(r.nav)}{r.navDate&&r.navDate!==r.due&&<small className="muted tiny"> NAV of {day(r.navDate)}</small>}</td>
          <td><input aria-label={`Amount for ${r.due}`} type="number" min="1" step="1" disabled={r.skipped} defaultValue={r.amount} key={r.due+r.amount+String(r.skipped)} onBlur={e=>{const v=Number(e.target.value);if(v>0&&v!==r.amount)edit(r.due,{amount:v});}}/></td>
          <td>{r.skipped?"Skipped":r.units}</td>
          <td><button type="button" className="secondary" onClick={()=>edit(r.due,{skip:!r.skipped})}>{r.skipped?"Include":"Skip"}</button>{!r.skipped&&i<preview.rows.length-1&&<button type="button" className="secondary" title="Use this amount for this and all later installments" onClick={()=>stepFrom(i)}>Same from here</button>}</td></tr>)}
      </tbody></table></div>
      {preview.awaiting_nav&&<p className="muted tiny">The latest installment will be added automatically as soon as its official NAV is published.</p>}
      <button type="button" className="primary" disabled={saving||busy} onClick={()=>void approve()}>{saving?"Saving…":"Approve and save"}</button>
    </section>}
  </div>;
}
