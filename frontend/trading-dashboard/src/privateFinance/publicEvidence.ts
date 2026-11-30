import {sourceKeys,sources,type SourceKey} from "./knowledge";
import {verifySignedPublicPayload,configuredPublicKey} from "./publicPack";
import {day} from "./ledger";
type EvidenceRow={sourceId:SourceKey;status:"Downloaded"|"Unavailable";sha256:string|null;bytes:number|null;mime:string|null;changed:boolean};
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Invalid public index");return v as Record<string,unknown>;
}
export async function verifyEvidenceIndex(serialized:string,key=configuredPublicKey,now=day()){
 const {payload,hash}=await verifySignedPublicPayload(serialized,key);
 const p=exact(payload,["version","kind","retrievedOn","records"]);
 if(p.version!==1||p.kind!=="Unreviewed public evidence"||typeof p.retrievedOn!=="string"||!/^20\d\d-\d\d-\d\d$/.test(p.retrievedOn)||!Array.isArray(p.records)||p.records.length!==sourceKeys.length)throw Error("Invalid index");
 const d=new Date(p.retrievedOn+"T00:00:00Z");
 if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==p.retrievedOn||p.retrievedOn>now||+new Date(now+"T00:00:00Z")-+d>31*86400000)throw Error("Stale index");
 const rows:EvidenceRow[]=p.records.map(raw=>{
  const r=exact(raw,["sourceId","status","sha256","bytes","mime","changed"]);
  if(!sourceKeys.includes(r.sourceId as SourceKey)||typeof r.changed!=="boolean"||r.status!=="Downloaded"&&r.status!=="Unavailable")throw Error("Invalid source record");
  if(r.status==="Downloaded"){
   if(typeof r.sha256!=="string"||!/^[a-f0-9]{64}$/.test(r.sha256)||typeof r.bytes!=="number"||!Number.isSafeInteger(r.bytes)||r.bytes<1||r.bytes>12*1024*1024||typeof r.mime!=="string"||!["text/html","application/pdf","text/plain","application/json"].includes(r.mime))throw Error("Invalid evidence");
  }else if(r.sha256!==null||r.bytes!==null||r.mime!==null||r.changed)throw Error("Unavailable evidence cannot claim content");
  return {sourceId:r.sourceId as SourceKey,status:r.status,sha256:r.sha256 as string|null,bytes:r.bytes as number|null,mime:r.mime as string|null,changed:r.changed};
 });
 if(new Set(rows.map(r=>r.sourceId)).size!==sourceKeys.length)throw Error("Duplicate sources");
 return {hash,retrievedOn:p.retrievedOn,records:rows.map(r=>({...r,source:sources[r.sourceId]}))};
}
