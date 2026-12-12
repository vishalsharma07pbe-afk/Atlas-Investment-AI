import {ReportDialog} from "./WorkspaceUI";
import {useState} from "react";
import {parseCasText,type CasReview} from "./casStatement";
export default function CasStatementReview({onRecorded}:{onRecorded?:()=>void}={}){
 const [raw,setRaw]=useState("");const [result,setResult]=useState<CasReview|null>(null);const [confirmed,setConfirmed]=useState(false);const [busy,setBusy]=useState(false);const [message,setMessage]=useState("");
 const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
 async function record(){
  if(!confirmed||!result||result.status!=="REVIEWABLE"||busy)return;
  setBusy(true);setMessage("");
  try{
   const response=await fetch("/api/v1/portfolio/history/cas-transactions",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({confirmed:true,rows:result.trades})});
   if(!response.ok)throw Error("Not recorded: exact scheme mapping, existing history or transaction validation requires review.");
   const data=await response.json();
   setMessage(data.saved+" recorded · "+data.alreadyRecorded+" already recorded. Owner-reported, not statutory lot evidence.");setConfirmed(false);setResult(null);onRecorded?.();
  }catch{setMessage("Not recorded: exact scheme mapping, existing history or transaction validation requires review.");}finally{setBusy(false);}
 }
 return <ReportDialog title="Review mutual fund statement locally" className="terminal-performance-details" retainContent>
 <section aria-label="Local mutual fund statement review"><p>Paste text extracted locally from a KFintech consolidated account statement. Only supported purchase and redemption rows with exact ISIN, date and reconciled amounts are retained. The raw document, folio number and account information are never transmitted or saved. Only reviewed transaction fields may be recorded in your authenticated local ledger.</p>
 <label>Statement text<textarea value={raw} rows={5} maxLength={500000} autoComplete="off" disabled={busy} onChange={e=>{setRaw(e.target.value);setResult(null);setConfirmed(false);setMessage("");}}/></label>
 <button type="button" className="secondary" disabled={busy||!raw.trim()} onClick={()=>{setResult(parseCasText(raw,today()));setRaw("");setConfirmed(false);setMessage("");}}>Review statement</button>
 {result&&<><p role="status">{result.status==="REVIEWABLE"?result.trades.length+" candidate transactions · review only":"Statement withheld — no transactions accepted"}</p>
 {result.issues.length>0&&<ul>{result.issues.slice(0,30).map((issue,i)=><li key={i}>Line {issue.line||"—"}: {issue.code.replace(/_/g," ")}</li>)}</ul>}
 {result.trades.length>0&&<div className="tablewrap" role="region" aria-label="Candidate transactions" tabIndex={0}><table><thead><tr><th>ISIN</th><th>Date</th><th>Type</th><th>Amount (₹)</th><th>Units</th><th>NAV (₹)</th></tr></thead><tbody>{result.trades.map((t,i)=><tr key={i}><td>{t.isin}</td><td>{t.date}</td><td>{t.type}</td><td>{t.amount}</td><td>{t.units}</td><td>{t.nav}</td></tr>)}</tbody></table></div>}
 {result.status==="REVIEWABLE"&&<><label><input type="checkbox" checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}/> I confirm complete zero-opening history for one folio per scheme, with no omitted events or other folios.</label><button type="button" className="secondary" disabled={!confirmed||busy} onClick={()=>void record()}>Record reviewed transactions</button></>}
 <button type="button" className="secondary" disabled={busy} onClick={()=>{setResult(null);setConfirmed(false);}}>Clear review</button></>}
 {message&&<p role="status">{message}</p>}
 <p className="muted tiny">Only a complete supported zero-opening history can be recorded, with unique AMFI identity and no conflicting existing history. No holdings, cash-flow records or statutory lots are automatically certified.</p></section></ReportDialog>;
}
