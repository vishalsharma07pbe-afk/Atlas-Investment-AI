import {applyRecurringRules} from "./recurringRules";
import {applyIncomeRules} from "./incomeRules";
// Strict-mode payment import. No raw statement, receipt or email parser.
// Sources must supply already-sanitized fields with a random stable event ID.
import {addEntries,entry,isCreditMethod,validate,type Entry,type Ledger} from "./ledger";
import {reconcileSourceEvidence} from "./sourceEvidence";
import {applySourceRules} from "./classification";
export const captureSources=["Sanitized statement","Sanitized payment notice","Sanitized receipt","Sanitized manual export","Earlier sanitized import"] as const;
export const captureStates=["Confirmed","Pending","Failed"] as const;
export type CaptureSource=typeof captureSources[number];
export type CaptureState=typeof captureStates[number];
export const relations=["Fee transfer","Returned transfer","Card repayment","Split transfer","Duplicate observation"] as const;
export type Relation=typeof relations[number];
export type SourceEvidence={sourceAlias:string;transferAlias:string|null;relation?:Relation};
export type Capture={event:Entry;source:CaptureSource;status:CaptureState;confidence:"Reported"|"User confirmed";evidence?:SourceEvidence;signer?:string};
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
function alias(v:unknown):v is string{return typeof v==="string"&&UUID.test(v);}
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).length!==keys.length||keys.some(k=>!Object.prototype.hasOwnProperty.call(v,k)))throw Error("Unexpected import fields");
 return v as Record<string,unknown>;
}
function member<T extends string>(v:unknown,list:readonly T[]):v is T{return typeof v==="string"&&list.includes(v as T);}
function capture(v:unknown):Capture{
 const hasEvidence=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"evidence");
 const hasSigner=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"signer");
 const c=exact(v,["event","source","status","confidence",...(hasEvidence?["evidence"]:[]),...(hasSigner?["signer"]:[])]);
 if(hasSigner&&(typeof c.signer!=="string"||!/^[a-f0-9]{64}$/.test(c.signer)))throw Error("Invalid exporter provenance");
 if(!member(c.source,captureSources)||!member(c.status,captureStates)||!member(c.confidence,["Reported","User confirmed"] as const))throw Error("Invalid source or payment status");
 const event=entry(c.event);if(event.kind==="Wallet transfer")throw Error("Wallet transfers require local allocation");
 let evidence:SourceEvidence|undefined;
 if(hasEvidence){
  const hasRelation=!!c.evidence&&typeof c.evidence==="object"&&Object.prototype.hasOwnProperty.call(c.evidence,"relation");
  const e=exact(c.evidence,["sourceAlias","transferAlias",...(hasRelation?["relation"]:[])]);
  if(!alias(e.sourceAlias)||e.sourceAlias===event.id||!["Expense","Income","Refund","Unclassified debit","Unclassified credit"].includes(event.kind)||e.transferAlias!==null&&(!alias(e.transferAlias)||e.transferAlias===e.sourceAlias||e.transferAlias===event.id||!hasRelation&&isCreditMethod(event.method)||!["Expense","Income","Unclassified debit","Unclassified credit"].includes(event.kind)||event.category!=="Review"||event.incomeCategory!==undefined&&event.incomeCategory!=="Unclassified income"))throw Error("Invalid anonymous source evidence");
  if(hasRelation&&(!member(e.relation,relations)||e.transferAlias===null||!["Unclassified debit","Unclassified credit"].includes(event.kind)|| (e.relation==="Card repayment"?(isCreditMethod(event.method)!==(event.kind==="Unclassified credit")):isCreditMethod(event.method))))throw Error("Invalid explicit movement relation");
  evidence={sourceAlias:e.sourceAlias,transferAlias:e.transferAlias,...(hasRelation?{relation:e.relation as Relation}:{})};
 }
 return {event,source:c.source,status:c.status,confidence:c.confidence,...(evidence?{evidence}:{}),...(hasSigner?{signer:c.signer as string}:{})};
}
function same(a:Entry,b:Entry){return JSON.stringify(a)===JSON.stringify(b);}
export function validateCaptures(raw:unknown,entries:Entry[]):Capture[]{
 if(!Array.isArray(raw)||raw.length>10000)throw Error("Capture limit exceeded");
 const known=new Set<string>(),booked=new Map(entries.map(e=>[e.id,e]));
 return raw.map(v=>{
  const c=capture(v),id=c.event.id,posted=booked.get(id);
  if(known.has(id)||c.status==="Confirmed"&&(!posted||!same(posted,c.event))||c.status!=="Confirmed"&&posted)throw Error("Capture and ledger conflict");
  known.add(id);return c;
 });
}
function fromRow(v:unknown,version=2,signer?:string):Capture{
 const r=exact(v,["id","date","paise","kind","method","category","source","status","confidence",...(version>=3?["incomeCategory"]:[]),...(version>=4?["sourceAlias","transferAlias"]:[]),...(version===6?["relation"]:[])]);
 const {source,status,confidence,incomeCategory,sourceAlias,transferAlias,relation,...event}=r;
 if(version===6&&relation!==null&&(sourceAlias===null||transferAlias===null))throw Error("Explicit relation requires anonymous correlation");
 if(version>=4&&sourceAlias===null&&transferAlias!==null)throw Error("Transfer evidence requires an anonymous source");
 return capture({event:{...event,...(version>=3&&incomeCategory!==null?{incomeCategory}:{})},source,status,confidence,...(version>=4&&sourceAlias!==null?{evidence:{sourceAlias,transferAlias,...(version===6&&relation!==null?{relation}:{})}}:{}),...(signer?{signer}:{})});
}
function merge(l:Ledger,incoming:Capture[]):Ledger{
 if(incoming.length>10000)throw Error("Import batch too large");
 const map=new Map(l.captures.map(c=>[c.event.id,c])),posted=new Map(l.entries.map(e=>[e.id,e])),promoted=new Set<string>();
 for(const c of incoming){
  const id=c.event.id,prior=map.get(id),existing=posted.get(id);
  if(prior){
   if(!same(prior.event,c.event)||prior.source!==c.source||JSON.stringify(prior.evidence)!==JSON.stringify(c.evidence)||prior.signer!==c.signer)throw Error("Conflicting event identity");
   if(prior.status===c.status){
    // Only an independently authenticated final observation may upgrade local
    // confirmation. Identical signed identity and immutable event were checked above.
    if(c.status==="Confirmed"&&c.signer&&prior.confidence==="User confirmed"&&c.confidence==="Reported"){map.set(id,c);promoted.add(id);}
    continue;
   }
   if(c.status==="Pending"&&prior.status!=="Pending")continue; // Never reopen a final event.
   if(prior.status!=="Pending"||c.status==="Pending")throw Error("Conflicting payment lifecycle");
  }else if(existing){
   // An older preview may already contain this same event. Never turn an
   // already posted entry into pending or failed activity.
   if(c.status!=="Confirmed"||!same(existing,c.event))throw Error("Payment identity conflict");
  }
  map.set(id,c);
 }
 const next=[...map.values()];
 const ready=next.filter(c=>c.status==="Confirmed"&&!posted.has(c.event.id));
 // Temporarily exclude transitioning captures while posting the canonical event.
 const transitioning=new Set(ready.map(c=>c.event.id));
 let base={...l,captures:l.captures.filter(c=>!transitioning.has(c.event.id))};
 if(ready.length){
  const identified=new Set(ready.filter(c=>c.evidence).map(c=>c.event.id));
  for(let i=0;i<ready.length;i+=1000)base=addEntries(base,ready.slice(i,i+1000).map(c=>c.event),identified);
  // Never route an identified source using a method-only fallback. Approval is separate.
  base={...base,walletState:{...base.walletState,assignments:base.walletState.assignments.filter(a=>!identified.has(a.entryId))}};
 }
 const newIds=new Set(ready.map(c=>c.event.id));
 return applyRecurringRules(applyIncomeRules(applySourceRules(reconcileSourceEvidence(validate({...base,captures:next})),newIds),newIds),new Set([...newIds,...promoted]));
}
export function applyImport(l:Ledger,payload:unknown,signer?:string):Ledger{
 const e=exact(payload,["schema_version","currency","entries"]);
 if(e.currency!=="INR"||!Array.isArray(e.entries)||e.entries.length>(e.schema_version===5||e.schema_version===6?10000:1000))throw Error("Unsupported import envelope");
 if(e.schema_version===1)return merge(l,e.entries.map(v=>capture({event:exact(v,["id","date","paise","kind","method","category"]),source:"Earlier sanitized import",status:"Confirmed",confidence:"Reported",...(signer?{signer}:{})})));
 if(e.schema_version!==2&&e.schema_version!==3&&e.schema_version!==4&&e.schema_version!==5&&e.schema_version!==6)throw Error("Unsupported import version");
 const version=e.schema_version;
 return merge(l,e.entries.map(v=>fromRow(v,version,signer)));
}
// A deliberately narrow CSV dialect: fixed header, no quoted cells or arbitrary
// text; every permitted enum and UUID fits the plain comma-separated format.
const columns=["id","date","paise","kind","method","category","source","status","confidence"];
export function parseSanitizedCsv(raw:string){
 if(raw.length>1000000||raw.includes("\u0000"))throw Error("Unsupported CSV");
 const lines=raw.replace(/^\uFEFF/,"").replace(/\r\n/g,"\n").trimEnd().split("\n");
 const v3Columns=[...columns,"incomeCategory"],v4Columns=[...v3Columns,"sourceAlias","transferAlias"],version=lines[0]===v4Columns.join(",")?4:lines[0]===v3Columns.join(",")?3:2,header=version===4?v4Columns:version===3?v3Columns:columns;
 if(lines.length<2||lines.length>1001||lines[0]!==header.join(","))throw Error("Use the exact sanitized CSV header");
 const entries=lines.slice(1).map(line=>{
  const values=line.split(",");
  if(values.length!==header.length||!/^[0-9]{1,12}$/.test(values[2]))throw Error("Invalid sanitized row");
  const row=Object.fromEntries(header.map((key,i)=>[key,i===2?Number(values[i]):["incomeCategory","sourceAlias","transferAlias"].includes(key)&&values[i]===""?null:values[i]]));
  fromRow(row,version);return row;
 });
 return {schema_version:version,currency:"INR",entries};
}
export function resolveCapture(l:Ledger,id:string,status:"Confirmed"|"Failed"):Ledger{
 const c=l.captures.find(c=>c.event.id===id);
 if(!c||c.status!=="Pending")throw Error("Only pending items can be confirmed");
 return merge(l,[{...c,status,confidence:"User confirmed"}]);
}
export function coverage(l:Ledger){
 const groups=new Map<string,{source:string;confirmed:number;pending:number;failed:number;first:string;last:string}>();
 function add(source:string,status:CaptureState,date:string){
  const g=groups.get(source)??{source,confirmed:0,pending:0,failed:0,first:date,last:date};
  if(status==="Confirmed")g.confirmed++;else if(status==="Pending")g.pending++;else g.failed++;
  g.first=date<g.first?date:g.first;g.last=date>g.last?date:g.last;groups.set(source,g);
 }
 const ids=new Set(l.captures.map(c=>c.event.id));
 for(const e of l.entries)if(!ids.has(e.id))add("Manual or earlier records","Confirmed",e.date);
 for(const c of l.captures)add(c.source,c.status,c.event.date);
 return [...groups.values()];
}
