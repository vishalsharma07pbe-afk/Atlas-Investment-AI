// A user-selected already-sanitized file, not a mailbox or statement parser.
import {importSanitized,type Ledger} from "./ledger";
import {applyImport,parseSanitizedCsv} from "./ingestion";
export const MAX_SOURCE_BYTES=5000000;
export type SourceHandle={getFile:()=>Promise<File>};
type Picker=()=>Promise<SourceHandle[]>;
export function sourcePicker():Picker|null{
 const fn=(window as Window&{showOpenFilePicker?: (opts:unknown)=>Promise<SourceHandle[]>}).showOpenFilePicker;
 return typeof fn==="function"?()=>fn.call(window,{multiple:false,types:[{description:"Sanitized payments",accept:{"application/json":[".json"],"text/csv":[".csv"]}}],excludeAcceptAllOption:true}):null;
}
export function mergeSource(l:Ledger,raw:string,format:"json"|"csv",signer?:string){
 if(raw.length>MAX_SOURCE_BYTES)throw Error("Source too large");
 const packet=format==="csv"?parseSanitizedCsv(raw):JSON.parse(raw);
 const next=signer?applyImport(l,packet,signer):importSanitized(l,packet);
 const changed=JSON.stringify(next)!==JSON.stringify(l);
 return {ledger:changed?next:l,changed};
}
export async function readSource(handle:SourceHandle){
 const file=await handle.getFile();
 if(file.size>MAX_SOURCE_BYTES*2)throw Error("Source too large");
 const lower=file.name.toLowerCase();
 if(!lower.endsWith(".json")&&!lower.endsWith(".csv"))throw Error("Unsupported source");
 return {raw:await file.text(),format:lower.endsWith(".csv")?"csv" as const:"json" as const};
}

// Use a content digest rather than relying on untrusted filesystem metadata.
export async function sourceDigest(raw:string){
 if(raw.length>MAX_SOURCE_BYTES*2)throw Error("Source too large");
 return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(raw))),b=>b.toString(16).padStart(2,"0")).join("");
}
