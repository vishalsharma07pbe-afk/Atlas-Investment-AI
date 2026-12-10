import {useState} from "react";
import {parseCasText,type CasReview} from "./casStatement";
export default function CasStatementReview(){
 const [raw,setRaw]=useState("");const [result,setResult]=useState<CasReview|null>(null);
 const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
 return <details className="terminal-performance-details"><summary>Review mutual fund statement locally</summary>
 <section aria-label="Local mutual fund statement review"><p>Paste text extracted locally from a KFintech consolidated account statement. Only supported purchase and redemption rows with exact ISIN, date and reconciled amounts are retained. No document, folio number or account information is transmitted or saved.</p>
 <label>Statement text<textarea value={raw} rows={5} maxLength={500000} autoComplete="off" onChange={e=>{setRaw(e.target.value);setResult(null);}}/></label>
 <button type="button" className="secondary" disabled={!raw.trim()} onClick={()=>{setResult(parseCasText(raw,today()));setRaw("");}}>Review statement</button>
 {result&&<><p role="status">{result.status==="REVIEWABLE"?result.trades.length+" candidate transactions · review only":"Statement withheld — no transactions accepted"}</p>
 {result.issues.length>0&&<ul>{result.issues.slice(0,30).map((issue,i)=><li key={i}>Line {issue.line||"—"}: {issue.code.replace(/_/g," ")}</li>)}</ul>}
 {result.trades.length>0&&<div className="tablewrap" role="region" aria-label="Candidate transactions" tabIndex={0}><table><thead><tr><th>ISIN</th><th>Date</th><th>Type</th><th>Amount (₹)</th><th>Units</th><th>NAV (₹)</th></tr></thead><tbody>{result.trades.map((t,i)=><tr key={i}><td>{t.isin}</td><td>{t.date}</td><td>{t.type}</td><td>{t.amount}</td><td>{t.units}</td><td>{t.nav}</td></tr>)}</tbody></table></div>}
 <button type="button" className="secondary" onClick={()=>setResult(null)}>Clear review</button></>}
 <p className="muted tiny">No automatic ledger posting. Exact scheme mapping, opening balances, other transaction types, duplicate reconciliation and folio-level statutory lots must be established before accounting acceptance.</p></section></details>;
}
