// Persist only validated public metadata. An observation cannot approve a rule.
import {sourceKeys,evidenceCurrent,type SourceKey} from "./knowledge";
import {day,validate,type Ledger} from "./ledger";
import {verifyEvidenceIndex} from "./publicEvidence";
type Row={sourceId:SourceKey;sha256:string|null};
export type EvidenceState={retrievedOn:string;hash:string;records:Row[];changedSources:SourceKey[]};
const digest=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
const source=(v:unknown):v is SourceKey=>typeof v==="string"&&sourceKeys.includes(v as SourceKey);
const date=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
function exact(v:unknown,keys:string):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==keys)throw Error("Unexpected evidence metadata");
 return v as Record<string,unknown>;
}
export function readEvidenceState(raw:unknown):EvidenceState{
 const x=exact(raw,"changedSources,hash,records,retrievedOn");
 if(!date(x.retrievedOn)||x.retrievedOn>day()||!digest(x.hash)||!Array.isArray(x.records)||x.records.length>sourceKeys.length||!Array.isArray(x.changedSources)||x.changedSources.length>sourceKeys.length||!x.changedSources.every(source)||new Set(x.changedSources).size!==x.changedSources.length)throw Error("Invalid evidence state");
 const records=x.records.map(v=>{const r=exact(v,"sha256,sourceId");if(!source(r.sourceId)||r.sha256!==null&&!digest(r.sha256))throw Error("Invalid source metadata");return {sourceId:r.sourceId,sha256:r.sha256 as string|null};});
 if(new Set(records.map(r=>r.sourceId)).size!==records.length)throw Error("Duplicate source metadata");
 return {retrievedOn:x.retrievedOn,hash:x.hash,records,changedSources:[...x.changedSources]};
}
export async function importEvidence(l:Ledger,file:string,key?:string,now=day()){
 const index=await verifyEvidenceIndex(file,key,now);
 return retainEvidence(l,index);
}
// Internal reducer accepts only the verified index shape; browser imports
// must go through signature verification. Changed sources remain blocked
// across outages and replay until a separately reviewed rule migration.
export function retainEvidence(l:Ledger,index:Awaited<ReturnType<typeof verifyEvidenceIndex>>){
 const prior=l.operations.evidenceState;
 if(prior&&index.retrievedOn<prior.retrievedOn)throw Error("Older public evidence");
 if(prior&&index.hash===prior.hash)return l;
 const changed=new Set(prior?.changedSources??[]);
 const previous=new Map(prior?.records.map(r=>[r.sourceId,r.sha256])??[]);
 for(const r of index.records){
  const old=previous.get(r.sourceId);
  if(r.changed||old&&r.sha256&&old!==r.sha256)changed.add(r.sourceId);
 }
 const records=index.records.map(r=>({sourceId:r.sourceId,sha256:r.sha256}));
 // An unavailable intermediate observation must not forget a known hash.
 // Persist the last known digest only in the sticky conflict set when
 // a later observation cannot substantiate it. Availability remains null.
 for(const r of records)if(!r.sha256&&previous.get(r.sourceId))changed.add(r.sourceId);
 // Same-day differing observations are conservative: missing on either
 // receipt stays missing until a later, dated observation.
 if(prior&&prior.retrievedOn===index.retrievedOn)for(const r of records)if(previous.has(r.sourceId)&&previous.get(r.sourceId)===null)r.sha256=null;
 return validate({...l,operations:{...l.operations,evidenceState:{retrievedOn:index.retrievedOn,hash:index.hash,records,changedSources:[...changed].sort()}}});
}
export function evidenceGate(l:Ledger,required:readonly SourceKey[],now:string){
 if(!evidenceCurrent(now))return {allowed:false,reason:"Bundled rule review expired or unavailable"};
 const state=l.operations.evidenceState;
 if(!state)return {allowed:true,reason:"Dated bundled review only; no signed update index imported"};
 const blocked=required.filter(k=>state.changedSources.includes(k));
 if(blocked.length)return {allowed:false,reason:"Changed or interrupted source evidence requires independent rule review"};
 if(state.retrievedOn>now||Date.parse(now)-Date.parse(state.retrievedOn)>31*86400000)return {allowed:false,reason:"Imported public observation is stale"};
 if(required.some(k=>!state.records.find(r=>r.sourceId===k)?.sha256))return {allowed:false,reason:"Mandatory public evidence unavailable"};
 return {allowed:true,reason:"Dated bundled rule plus unchanged signed observation; not independent certification"};
}
