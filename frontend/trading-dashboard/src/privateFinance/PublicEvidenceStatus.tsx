import {ReportDialog} from "../WorkspaceUI";
import {useState,useRef,useEffect} from "react";
import {configuredPublicKey} from "./publicPack";
import {day,type Ledger} from "./ledger";
import {sourceKeys,sources} from "./knowledge";
import {evidenceGate,retainEvidence,configuredReviewerKey,importIndependentReview,ruleBundleVersion} from "./knowledgeGate";
import {verifyEvidenceIndex} from "./publicEvidence";
import {reviewedRules,type RuleId} from "./reviewedRules";
export default function PublicEvidenceStatus({ledger,onChange}:{ledger:Ledger;onChange:(l:Ledger)=>void}){
 const [error,setError]=useState(""),[busy,setBusy]=useState(false),generation=useRef(0),latest=useRef(ledger);latest.current=ledger;
 useEffect(()=>()=>{generation.current++;},[]);
 const state=ledger.operations.evidenceState;
 return <section className="pf-panel"><h2>Official information updates</h2><small>A changed source requires independent review and a new tested rule version. Signed collection does not renew rule approval. Observed gaps persist across reloads.</small>
 {configuredPublicKey?<label>Open signed public evidence index<input disabled={busy} type="file" accept=".json,application/json" onChange={async e=>{const f=e.target.files?.[0];e.target.value="";if(!f)return;const token=++generation.current;setError("");setBusy(true);try{if(f.size>20000)throw Error();const index=await verifyEvidenceIndex(await f.text());if(token===generation.current)onChange(retainEvidence(latest.current,index));}catch{if(token===generation.current)setError("Index rejected, expired or untrusted. Previous evidence retained.");}finally{if(token===generation.current)setBusy(false);}}}/></label>:<small>Trusted public signing key not configured.</small>}
 <small>Rule bundle: {ruleBundleVersion}</small>{configuredReviewerKey&&configuredPublicKey&&configuredReviewerKey!==configuredPublicKey?<label>Import separate reviewer approval<input disabled={busy||!state} type="file" accept=".json,application/json" onChange={async e=>{const file=e.target.files?.[0];e.target.value="";if(!file)return;const token=++generation.current;setError("");setBusy(true);try{if(file.size>20000)throw Error();const original=latest.current;const next=await importIndependentReview(original,await file.text());if(token===generation.current){if(latest.current!==original)throw Error();onChange(next);}}catch{if(token===generation.current)setError("Independent review rejected. No rule was enabled.");}finally{if(token===generation.current)setBusy(false);}}}/></label>:<small>Independent reviewer key not configured; collection cannot approve changed rules.</small>}
 <small>{evidenceGate(ledger,sourceKeys,day()).reason}</small>
 {state&&<><div className="pf-review"><span>Retrieved {state.retrievedOn}</span><strong>{state.records.filter(r=>r.sha256).length}/{sourceKeys.length} downloaded</strong></div>{(Object.keys(reviewedRules) as RuleId[]).map(id=>{const rule=reviewedRules[id],g=evidenceGate(ledger,rule.sources,day());return <div key={id} className="pf-review"><span>{rule.version}<small>{g.reason}</small></span><strong>{g.allowed?"Reviewed scenario only":"Blocked"}</strong></div>;})}<ReportDialog title="Source status" retainContent>{sourceKeys.map(id=><div key={id} className="pf-review"><a href={sources[id].url} target="_blank" rel="noopener noreferrer">{sources[id].title}</a><strong>{state.changedSources.includes(id)?(evidenceGate(ledger,[id],day()).allowed?"Separately reviewed":"Needs rule review"):state.records.find(r=>r.sourceId===id)?.sha256?"Collected":"Unavailable"}</strong></div>)}</ReportDialog></>}
 {error&&<p role="alert">{error}</p>}</section>;
}
