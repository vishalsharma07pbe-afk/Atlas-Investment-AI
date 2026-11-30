import {useState} from "react";
import {validatePortfolioPacket,type PortfolioPacket} from "../portfolioSnapshot";
import {applyPortfolioSnapshot} from "./portfolioImport";
import type {Ledger} from "./ledger";
export default function PortfolioImport({ledger,show,onChange}:{ledger:Ledger;show:(n:number)=>string;onChange:(next:Ledger)=>void}){
 const [packet,setPacket]=useState<PortfolioPacket|null>(null),[error,setError]=useState(""),[approved,setApproved]=useState(false);
 return <section className="pf-panel"><h2>Connect recorded investments</h2><small>One-way aggregate file from the existing ATLAS portfolio. Test records only.</small>
 <label className="pf-inline"><input type="checkbox" checked={approved} onChange={e=>{setApproved(e.target.checked);setPacket(null);}}/> I selected a synthetic ATLAS aggregate, not a statement or holdings list.</label>
 <label>Portfolio summary file<input disabled={!approved} type="file" accept=".json,application/json" onChange={async e=>{const f=e.target.files?.[0];e.target.value="";setPacket(null);setError("");if(!f)return;try{if(f.size>1000)throw Error();setPacket(validatePortfolioPacket(JSON.parse(await f.text())));}catch{setError("File rejected: use the exact recent ATLAS aggregate format.");}}}/></label>
 {packet&&<><div className="pf-review"><span>Recorded portfolio<small>Oldest price date: {packet.valued_on}</small></span><strong>{show(packet.paise)}</strong></div><button type="button" disabled={!approved} onClick={()=>{try{onChange(applyPortfolioSnapshot(ledger,packet));setPacket(null);setApproved(false);setError("");}catch{setError("Older or invalid portfolio summary. Existing value was not changed.");}}}>Update existing portfolio total</button></>}
 <small>Replaces the one existing stocks/funds total; no duplicate asset or private data sent to market services. Not live sync.</small>{error&&<p role="alert">{error}</p>}</section>;
}
