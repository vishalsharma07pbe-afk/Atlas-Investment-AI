// Persist only validated public metadata. An observation cannot approve a rule.
import {sourceKeys,evidenceCurrent,type SourceKey} from "./knowledge";
import {day,validate,type Ledger} from "./ledger";
import {verifyEvidenceIndex} from "./publicEvidence";
import {verifySignedPublicPayload,configuredPublicKey} from "./publicPack";
import {reviewedOn,reviewBy} from "./knowledge";
export const configuredReviewerKey=import.meta.env.VITE_ATLAS_RULE_REVIEW_KEY as string|undefined;
// Bump on ANY change to executable knowledge, source catalog, or reviewed scope.
export const ruleBundleVersion="ATLAS-PRIVATE-RULES-2026-11-30-v4";
type Approval={bundle:string;reviewedOn:string;expiresOn:string;indexHash:string;manifestHash:string;reviewerKeyHash:string};
type Row={sourceId:SourceKey;sha256:string|null};
export type EvidenceState={retrievedOn:string;hash:string;records:Row[];changedSources:SourceKey[];approval?:Approval};
const digest=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
const source=(v:unknown):v is SourceKey=>typeof v==="string"&&sourceKeys.includes(v as SourceKey);
const date=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
function exact(v:unknown,keys:string):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==keys)throw Error("Unexpected evidence metadata");
 return v as Record<string,unknown>;
}
export function readEvidenceState(raw:unknown):EvidenceState{
 const hasApproval=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"approval");
 const x=exact(raw,hasApproval?"approval,changedSources,hash,records,retrievedOn":"changedSources,hash,records,retrievedOn");
 if(!date(x.retrievedOn)||x.retrievedOn>day()||!digest(x.hash)||!Array.isArray(x.records)||x.records.length>sourceKeys.length||!Array.isArray(x.changedSources)||x.changedSources.length>sourceKeys.length||!x.changedSources.every(source)||new Set(x.changedSources).size!==x.changedSources.length)throw Error("Invalid evidence state");
 const records=x.records.map(v=>{const r=exact(v,"sha256,sourceId");if(!source(r.sourceId)||r.sha256!==null&&!digest(r.sha256))throw Error("Invalid source metadata");return {sourceId:r.sourceId,sha256:r.sha256 as string|null};});
 if(new Set(records.map(r=>r.sourceId)).size!==records.length)throw Error("Duplicate source metadata");
 let approval:Approval|undefined;
 if(hasApproval){const a=exact(x.approval,"bundle,expiresOn,indexHash,manifestHash,reviewedOn,reviewerKeyHash");if(typeof a.bundle!=="string"||!/^ATLAS-PRIVATE-RULES-20\d\d-\d\d-\d\d-v[1-9][0-9]*$/.test(a.bundle)||!date(a.reviewedOn)||!date(a.expiresOn)||a.reviewedOn<x.retrievedOn||a.expiresOn<a.reviewedOn||!digest(a.indexHash)||a.indexHash!==x.hash||!digest(a.manifestHash)||!digest(a.reviewerKeyHash))throw Error("Invalid independent review");approval={bundle:a.bundle,reviewedOn:a.reviewedOn,expiresOn:a.expiresOn,indexHash:a.indexHash,manifestHash:a.manifestHash,reviewerKeyHash:a.reviewerKeyHash};}
 return {retrievedOn:x.retrievedOn,hash:x.hash,records,changedSources:[...x.changedSources],...(approval?{approval}:{})};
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
 const approved=state.approval?.bundle===ruleBundleVersion&&state.approval.indexHash===state.hash&&state.approval.reviewedOn<=now&&state.approval.expiresOn>=now;
 if(blocked.length&&!approved)return {allowed:false,reason:"Changed or interrupted source evidence requires independent rule review"};
 if(state.retrievedOn>now||Date.parse(now)-Date.parse(state.retrievedOn)>31*86400000)return {allowed:false,reason:"Imported public observation is stale"};
 if(required.some(k=>!state.records.find(r=>r.sourceId===k)?.sha256))return {allowed:false,reason:"Mandatory public evidence unavailable"};
 return {allowed:true,reason:approved?"Separate reviewer attested exact bundled scope and current observation; not legal certification":"Dated bundled rule plus unchanged signed observation; not independent certification"};
}

/** An independent reviewer attests that the exact compiled bundle still applies.
 * This cannot install executable rules, widen scope, or extend bundled expiry.
 * A different evidence index invalidates approval, even when the digest set agrees.
 */
export async function importIndependentReview(l:Ledger,file:string,reviewerKey=configuredReviewerKey,publisherKey=configuredPublicKey,now=day()){
 if(!reviewerKey||!publisherKey||reviewerKey===publisherKey)throw Error("Separate trusted reviewer and publisher keys required");
 const keyBytes=(v:string)=>Uint8Array.from(atob(v),c=>c.charCodeAt(0));
 const keyHash=async(v:string)=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",keyBytes(v))),b=>b.toString(16).padStart(2,"0")).join("");
 const reviewerKeyHash=await keyHash(reviewerKey);
 if(reviewerKeyHash===await keyHash(publisherKey))throw Error("Reviewer must be separate");
 const {payload,hash}=await verifySignedPublicPayload(file,reviewerKey);
 const p=exact(payload,"bundle,expiresOn,indexHash,kind,reviewedOn,version");
 const state=l.operations.evidenceState;
 if(!state||p.version!==1||p.kind!=="Independent bundled rule review"||p.bundle!==ruleBundleVersion||p.indexHash!==state.hash||!date(p.reviewedOn)||!date(p.expiresOn)||p.reviewedOn<reviewedOn||p.reviewedOn<state.retrievedOn||p.reviewedOn>now||p.expiresOn<now||p.expiresOn>reviewBy||!evidenceCurrent(now)||state.records.length!==sourceKeys.length||state.records.some(r=>!r.sha256))throw Error("Independent review scope, source completeness or expiry rejected");
 return validate({...l,operations:{...l.operations,evidenceState:{...state,approval:{bundle:ruleBundleVersion,reviewedOn:p.reviewedOn,expiresOn:p.expiresOn,indexHash:state.hash,manifestHash:hash,reviewerKeyHash}}}});
}
