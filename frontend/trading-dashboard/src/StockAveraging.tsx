import {useEffect,useRef,useState,type FormEvent} from "react";
import {num} from "./coachSession";
import {fmt,finite} from "./ResearchVisuals";
import {DECISION_ROUTE,DECISION_SCOPE,exactPercent,money,object,pnl,request,type Data,type Holding} from "./heldStockCoach";

export default function StockAveraging({holding,baseline}:{holding:Holding;baseline:Data}){
 const [form,setForm]=useState({shares:"",entry:"",adverse:""});
 const [result,setResult]=useState<{baseline:Data;scenario:Data}|null>(null);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const attempt=useRef<AbortController|null>(null);
 useEffect(()=>()=>attempt.current?.abort(),[]);
 function edit(key:keyof typeof form,value:string){
  attempt.current?.abort();
  setForm(old=>({...old,[key]:value}));setResult(null);setBusy(false);setError("");
 }
 async function calculate(event:FormEvent){
  event.preventDefault();
  const entry=num(form.entry,6),adverse=num(form.adverse,6);
  if(!/^\d{1,7}$/.test(form.shares.trim())||Number(form.shares)<1||Number(form.shares)>1_000_000||
      entry===null||entry==="BAD"||Number(entry)<=0||adverse==="BAD"||
      (adverse!==null&&Number(adverse)>Number(entry))){
   setError("Enter whole shares, a positive purchase price, and an optional adverse price at or below it.");
   return;
  }
  attempt.current?.abort();
  const controller=new AbortController();
  attempt.current=controller;
  setBusy(true);setError("");setResult(null);
  try{
   const answer=await request<Data>(DECISION_ROUTE+"/averaging",controller.signal,{
    method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({holdingId:holding.id,wholeShares:Number(form.shares),entryPriceInr:Number(entry),
     adversePriceInr:adverse===null?null:Number(adverse)}),
   });
   if(controller.signal.aborted)return;
   if(answer.scope!==DECISION_SCOPE||answer.status!=="OWNER_DEFINED_HYPOTHETICAL"||answer.funding_status!=="NO_CAPITAL_RESERVED"||
      !finite(object(answer.scenario).whole_shares_added))throw Error();
   setResult({baseline:object(answer.no_addition_baseline),scenario:object(answer.scenario)});
  }catch{
   if(!controller.signal.aborted)setError("This scenario is unavailable. Check the recorded purchase price or try again.");
  }finally{
   if(!controller.signal.aborted)setBusy(false);
  }
 }
 const unchanged=result?.baseline??baseline;
 const metrics=[
  ["Additional shares","whole_shares_added",fmt],
  ["Purchase amount before costs","added_notional_inr",money],
  ["Estimated cost buffer","stress_cost_buffer_inr",money],
  ["Capital required with buffer","cash_required_inr",money],
  ["Total shares","post_add_shares",fmt],
  ["New average before costs","new_average_before_cost_inr",money],
  ["Break-even with cost buffer","break_even_with_cost_buffer_inr",money],
  ["Mark used for exposure","exposure_valuation_mark_inr",money],
  ["Projected value of this holding","projected_holding_value_inr",money],
  ["Projected share of priced equity","projected_holding_weight_pct",exactPercent],
  ["Position P&L at adverse price","pl_at_adverse_after_cost_buffer_inr",pnl],
  ["Additional downside with buffer","incremental_downside_with_cost_buffer_inr",money],
 ] as const;
 return <>
  <p>Try a price you choose. This scenario places no order and reserves no cash.</p>
  {!finite(holding.average_cost)||holding.average_cost<=0?<p>Record an average purchase price to use this calculator.</p>:<form onSubmit={calculate}>
   <div className="stock-coach-inputs">
    <label>Additional shares<input inputMode="numeric" autoComplete="off" value={form.shares} onChange={e=>edit("shares",e.target.value)}/></label>
    <label>Purchase price (₹)<input inputMode="decimal" autoComplete="off" value={form.entry} onChange={e=>edit("entry",e.target.value)}/></label>
    <label>Adverse price (₹) <small>optional</small><input inputMode="decimal" autoComplete="off" value={form.adverse} onChange={e=>edit("adverse",e.target.value)}/></label>
   </div>
   <button type="submit" disabled={busy} className="stock-coach-primary">{busy?"Calculating…":"Compare with no addition"}</button>
  </form>}
  {error&&<p role="alert">{error}</p>}
  {(result||Object.keys(unchanged).length>0)&&<div role="region" aria-label="Averaging comparison" aria-live="polite">
   <div className="stock-coach-calculation">
    <div className="stock-coach-calculation-head"><strong>Comparison</strong><strong>No addition</strong>{result&&<strong>Your scenario</strong>}</div>
    {metrics.map(([label,key,format])=><div key={key}>
     <span>{label}</span><span>{finite(unchanged[key])?format(unchanged[key] as number):"Unavailable"}</span>
     {result&&<strong>{finite(result.scenario[key])?format(result.scenario[key] as number):"Unavailable"}</strong>}
    </div>)}
   </div>
   <small>Costs are estimates. Taxes and execution differences are excluded.</small>
  </div>}
 </>;
}
