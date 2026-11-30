import {coverage,resolveCapture} from "./ingestion";
import {approveSource,approveNewSourceWallet,revokeSource,sourceReview} from "./sourceEvidence";
import {type Ledger} from "./ledger";
import {useState} from "react";
export default function CaptureReview({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(next:Ledger)=>void}){
 const [error,setError]=useState(""),[choices,setChoices]=useState<Record<string,string>>({});
 const rows=coverage(ledger),pending=ledger.captures.filter(c=>c.status==="Pending");
 function resolve(id:string,status:"Confirmed"|"Failed"){try{onChange(resolveCapture(ledger,id,status));setError("");}catch{setError("Could not update payment. Review matching entries.");}}
 return <section className="pf-panel pf-wealth"><h2>Your payment coverage</h2>
 {rows.map(r=><div key={r.source} className="pf-review"><span>{r.source}<small>{r.first} to {r.last}</small></span><span><strong>{r.confirmed}</strong> confirmed · {r.pending} pending · {r.failed} failed</span></div>)}
 {!rows.length&&<small>No payment records yet.</small>}
 <small>Counts show recorded evidence, not proof of complete account coverage. Confirmed imports are source-reported, not independently bank-verified.</small>
 <h2>Anonymous payment sources</h2><small>Only approve a source that you know belongs to you and whose sanitized exporter you trust. No bank or card details are needed. Matching transfer tokens are source-reported, not independently bank-verified.</small>
 {sourceReview(ledger).map(r=><div key={r.alias} className="pf-review"><span>Source · {r.alias.slice(-8)}<small>{r.account??"Conflicting source types or signers"} · {r.signer&&r.signer!=="Unsigned"?"Verified exporter "+r.signer.slice(0,12):r.signer==="Unsigned"?"Source reported":"Signer conflict"} · {r.count} records · last {r.last}</small></span>{r.walletId?<><strong>{r.account===null?"Type conflict · matching paused":"Approved"}</strong><button type="button" onClick={()=>{try{onChange(revokeSource(ledger,r.alias));setError("");}catch{setError("Could not revoke source.");}}}>Revoke future matching</button></>:<><select aria-label={"Wallet for source "+r.alias.slice(-8)} value={choices[r.alias]??""} onChange={e=>setChoices(v=>({...v,[r.alias]:e.target.value}))}><option value="">Choose your anonymous wallet</option>{r.account&&<option value="new">Create a new anonymous wallet</option>}{r.eligible.map(w=><option key={w.id} value={w.id}>{w.label}</option>)}</select><button type="button" disabled={!choices[r.alias]} onClick={()=>{if(!confirm("Confirm this anonymous source belongs to you and allow matching explicitly correlated transfers from approved sources?"))return;try{onChange(choices[r.alias]==="new"?approveNewSourceWallet(ledger,r.alias):approveSource(ledger,r.alias,choices[r.alias]));setError("");}catch{setError("Could not approve source. Check wallet type and existing approvals.");}}}>Approve source</button></>}</div>)}
 {!sourceReview(ledger).length&&<small>No source aliases reported. Existing imports still work; transfer candidates need confirmation.</small>}
 {pending.length>0&&<><h2>Pending payments</h2>{pending.slice(0,100).map(c=><div key={c.event.id} className="pf-review"><span>{c.event.date} · {c.event.method} · {c.event.kind}<small>{c.source} · not included in totals</small></span><strong>{show(c.event.paise)}</strong><button type="button" onClick={()=>{if(confirm("Confirm this payment actually completed?"))resolve(c.event.id,"Confirmed");}}>Confirm completed</button><button type="button" onClick={()=>{if(confirm("Mark this payment as failed?"))resolve(c.event.id,"Failed");}}>Failed</button></div>)}</>}
 {error&&<p role="alert">{error}</p>}
 </section>;
}
