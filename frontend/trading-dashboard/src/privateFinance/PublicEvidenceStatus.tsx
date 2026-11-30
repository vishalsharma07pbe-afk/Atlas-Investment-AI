import {useState,useRef,useEffect} from "react";
import {configuredPublicKey} from "./publicPack";
import {evidenceCoverage} from "./reviewedRules";
import {day} from "./ledger";
import {verifyEvidenceIndex} from "./publicEvidence";
export default function PublicEvidenceStatus(){
 const [index,setIndex]=useState<Awaited<ReturnType<typeof verifyEvidenceIndex>>|null>(null),[error,setError]=useState("");
 const generation=useRef(0);useEffect(()=>()=>{generation.current++;},[]);
 return <section className="pf-panel"><h2>Official information updates</h2><small>A changed source needs independent review and a new tested rule version. Downloading does not renew tax or legal guidance.</small>
 {configuredPublicKey?<label>Open signed public evidence index<input type="file" accept=".json,application/json" onChange={async e=>{const f=e.target.files?.[0];e.target.value="";if(!f)return;const token=++generation.current;setIndex(null);setError("");try{if(f.size>20000)throw Error();const p=await verifyEvidenceIndex(await f.text());if(token===generation.current)setIndex(p);}catch{if(token===generation.current)setError("Index rejected, expired or untrusted.");}}}/></label>:<small>Trusted public signing key not configured.</small>}
 {index&&<><div className="pf-review"><span>Retrieved {index.retrievedOn}</span><strong>{index.records.filter(x=>x.status==="Downloaded").length}/{index.records.length} downloaded</strong></div>{index.records.filter(x=>x.changed||x.status==="Unavailable").map(r=><div className="pf-review" key={r.sourceId}><span>{r.source.title}</span><strong>{r.changed?"Review change":"Unavailable"}</strong></div>)}{evidenceCoverage(index.records,day()).map(r=><div key={r.id} className="pf-review"><span>{r.version}<small>{r.status}</small></span><strong>{r.downloaded}/{r.required}</strong></div>)}<details><summary>All source details</summary>{index.records.map(r=><div key={r.sourceId}><a href={r.source.url} target="_blank" rel="noopener noreferrer">{r.source.title}</a><small>{r.status} · {r.sha256??"No content hash"}</small></div>)}</details></>}
 {error&&<p role="alert">{error}</p>}</section>;
}
