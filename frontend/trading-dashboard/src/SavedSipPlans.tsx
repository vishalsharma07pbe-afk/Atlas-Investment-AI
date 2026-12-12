import {useEffect,useRef,useState} from "react";
import {CatalogSearchDialog} from "./WorkspaceUI";

type Fund={scheme_code:number;scheme_name:string;nav:number|null;nav_date:string|null};
type Sip={id:string;scheme_code:number;scheme_name:string;monthly_amount:number;start_date:string;next_installment_date:string;active:boolean};
type Installment={id:string;scheme_code:number;scheme_name:string|null;due_date:string;nav_date:string|null;nav:number|null;amount:number;units:number|null;status:string};
const today=()=>new Date().toISOString().slice(0,10);
const money=(value:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0}).format(value);

export default function SavedSipPlans(){
 const [plans,setPlans]=useState<Sip[]>([]),[query,setQuery]=useState(""),[matches,setMatches]=useState<Fund[]>([]);
 const [selected,setSelected]=useState<Fund|null>(null),[amount,setAmount]=useState("5000"),[date,setDate]=useState(today());
 const [loading,setLoading]=useState(false),[notice,setNotice]=useState("");
 const [installments,setInstallments]=useState<Installment[]>([]);
 const searchId=useRef(0);
 async function load(){const response=await fetch("/api/v1/research-workspace/sip-plans",{cache:"no-store"});if(!response.ok)throw Error("Saved SIPs are unavailable");setPlans(await response.json());}
 async function loadInstallments(){try{const response=await fetch("/api/v1/research-workspace/sip-installments",{cache:"no-store"});if(response.ok){const rows=await response.json();if(Array.isArray(rows))setInstallments(rows);}}catch{/* ledger is supplementary */}}
 async function reverse(item:Installment){if(!confirm("Undo this installment? Units and average cost return to the values before it was recorded."))return;const response=await fetch(`/api/v1/research-workspace/sip-installments/${item.id}/reverse`,{method:"POST"});setNotice(response.ok?"Installment reversed. Your holding was restored.":"Installment could not be reversed.");await loadInstallments();}
 async function applyAnyway(item:Installment){if(!confirm("Add this installment to your holding? Only do this if your saved units do not already include it."))return;const response=await fetch(`/api/v1/research-workspace/sip-installments/${item.id}/apply`,{method:"POST"});setNotice(response.ok?"Installment added to your holding.":"Installment cannot be added yet.");await loadInstallments();}
 useEffect(()=>{
  const refresh=()=>{if(document.visibilityState!=="visible")return;void load().catch(()=>undefined);void loadInstallments();};
  void load().catch(e=>setNotice(e.message));void loadInstallments();
  // Installments are recorded by the backend scheduler; keep the schedule and ledger current without a reload.
  const timer=window.setInterval(refresh,60000);document.addEventListener("visibilitychange",refresh);
  return()=>{window.clearInterval(timer);document.removeEventListener("visibilitychange",refresh);};
 },[]);
 useEffect(()=>{
  const term=query.trim();if(term.length<2||selected?.scheme_name===query){setMatches([]);return;}
  const id=++searchId.current;const timer=window.setTimeout(async()=>{try{const response=await fetch("/api/v1/mutual-funds/search?q="+encodeURIComponent(term));if(!response.ok)throw Error();const rows=await response.json();if(id===searchId.current)setMatches(rows.slice(0,8));}catch{if(id===searchId.current)setMatches([]);}},180);
  return()=>{window.clearTimeout(timer);searchId.current++;};
 },[query,selected?.scheme_name]);
 async function save(event:React.FormEvent){event.preventDefault();if(!selected){setNotice("Choose a fund from the suggestions first.");return;}setLoading(true);setNotice("");try{const response=await fetch("/api/v1/research-workspace/sip-plans",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({schemeCode:selected.scheme_code,schemeName:selected.scheme_name,monthlyAmount:Number(amount),startDate:date,nextInstallmentDate:date,active:true})});if(!response.ok)throw Error((await response.json().catch(()=>null))?.message||"SIP could not be saved");await load();await loadInstallments();setSelected(null);setQuery("");setNotice("SIP plan saved. ATLAS tracks it here; it does not place a broker order.");}catch(e){setNotice(e instanceof Error?e.message:"SIP could not be saved");}finally{setLoading(false);}}
 async function toggle(plan:Sip){await fetch(`/api/v1/research-workspace/sip-plans/${plan.id}/active`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({active:!plan.active})});await load();}
 async function remove(plan:Sip){if(!confirm(`Delete the saved SIP for ${plan.scheme_name}?`))return;await fetch(`/api/v1/research-workspace/sip-plans/${plan.id}`,{method:"DELETE"});await load();}
 return <section className="mf-card glass sip-manager" aria-label="Saved mutual fund SIPs">
  <div className="mf-card-head"><div><small className="section-kicker">MY MONTHLY INVESTMENTS</small><h2>Saved SIPs</h2></div><span>{plans.filter(x=>x.active).length} active</span></div>
  <p className="muted tiny">Save the SIPs you already run or plan to start. ATLAS tracks the schedule locally; it never places an order.</p>
  <form className="sip-quick-form" onSubmit={save}>
   <CatalogSearchDialog title="Choose SIP fund" inputLabel="Fund name or scheme code" value={query} selection={selected?.scheme_name}
    onChange={value=>{setQuery(value);setSelected(null);setMatches([]);}} placeholder="Fund name or scheme code"
    results={matches.map(f=><button type="button" data-atlas-close-report key={f.scheme_code} onClick={()=>{setSelected(f);setQuery(f.scheme_name);setMatches([]);}}><strong>{f.scheme_name}</strong><small>Code {f.scheme_code}{f.nav?` · NAV ${f.nav}`:""}</small></button>)}/>
   <label><span>Monthly amount</span><input type="number" min="1" step="1" value={amount} onChange={e=>setAmount(e.target.value)} required/></label>
   <label><span>Next SIP date</span><input type="date" value={date} onChange={e=>setDate(e.target.value)} required/></label>
   <button className="primary" disabled={loading||!selected}>{loading?"Saving…":"Save SIP"}</button>
  </form>
  {notice&&<p className="holding-notice" role="status">{notice}</p>}
  {installments.length>0&&<div className="sip-ledger" aria-label="Recorded SIP installments"><h3>Recorded installments</h3><p className="muted tiny">Each due installment is added to your holding at the official NAV of its date (or the next published NAV). Nothing is debited or ordered.</p><div className="sip-list mf-scroll">{installments.map(i=><article key={i.id} className={i.status==="APPLIED"?"":"paused"}><div><strong>{i.scheme_name??"Scheme "+i.scheme_code}</strong><small>Due {new Date(i.due_date+"T00:00:00").toLocaleDateString("en-IN")}{i.nav_date?` · NAV ${i.nav} on ${new Date(i.nav_date+"T00:00:00").toLocaleDateString("en-IN")}`:""}</small></div><b>{money(Number(i.amount))}<small>{i.units!=null?`${i.units} units`:""}</small></b><div>{i.status==="APPLIED"?<button className="secondary" type="button" onClick={()=>void reverse(i)}>Undo</button>:<>{i.status==="REVERSED"?<small>Reversed</small>:<><small>Already in holding</small><button className="secondary" type="button" onClick={()=>void applyAnyway(i)}>Add anyway</button></>}</>}</div></article>)}</div></div>}
  <div className="sip-list">{plans.map(plan=><article key={plan.id} className={plan.active?"":"paused"}><div><strong>{plan.scheme_name}</strong><small>Scheme {plan.scheme_code} · next {new Date(plan.next_installment_date+"T00:00:00").toLocaleDateString("en-IN")}</small></div><b>{money(Number(plan.monthly_amount))}<small>/month</small></b><div><button className="secondary" type="button" onClick={()=>void toggle(plan)}>{plan.active?"Pause":"Resume"}</button><button className="danger" type="button" onClick={()=>void remove(plan)}>Delete</button></div></article>)}{!plans.length&&<div className="mf-empty"><strong>No SIP saved yet</strong><p>Choose a fund above and save your first monthly plan.</p></div>}</div>
 </section>;
}
