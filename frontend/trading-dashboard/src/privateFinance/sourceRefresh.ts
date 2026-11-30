// A user-selected already-sanitized file, not a mailbox or statement parser.
import {importSanitized,type Ledger} from "./ledger";
import {parseSanitizedCsv} from "./ingestion";
export type SourceHandle={getFile:()=>Promise<File>};
type Picker=()=>Promise<SourceHandle[]>;
export function sourcePicker():Picker|null{
 const fn=(window as Window&{showOpenFilePicker?: (opts:unknown)=>Promise<SourceHandle[]>}).showOpenFilePicker;
 return typeof fn==="function"?()=>fn.call(window,{multiple:false,types:[{description:"Sanitized payments",accept:{"application/json":[".json"],"text/csv":[".csv"]}}],excludeAcceptAllOption:true}):null;
}
export function mergeSource(l:Ledger,raw:string,format:"json"|"csv"){
 if(raw.length>1000000)throw Error("Source too large");
 const next=importSanitized(l,format==="csv"?parseSanitizedCsv(raw):JSON.parse(raw));
 const changed=JSON.stringify(next)!==JSON.stringify(l);
 return {ledger:changed?next:l,changed};
}
export async function readSource(handle:SourceHandle){
 const file=await handle.getFile();
 if(file.size>1000000)throw Error("Source too large");
 const lower=file.name.toLowerCase();
 if(!lower.endsWith(".json")&&!lower.endsWith(".csv"))throw Error("Unsupported source");
 return {raw:await file.text(),format:lower.endsWith(".csv")?"csv" as const:"json" as const};
}
