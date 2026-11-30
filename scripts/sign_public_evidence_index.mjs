// Signs public metadata, not approved financial rules.
import {readFile,writeFile} from "node:fs/promises";
import {createPrivateKey,sign} from "node:crypto";
const [input,keyPath,output]=process.argv.slice(2);
if(!input||!keyPath||!output||input===output||keyPath===output)throw Error("Usage: node scripts/sign_public_evidence_index.mjs public-evidence-index.json signing-key.pem signed-index.json");
const catalog=JSON.parse(await readFile(new URL("../frontend/trading-dashboard/src/privateFinance/officialSources.json",import.meta.url),"utf8"));
const bytes=await readFile(input);if(bytes.length>12000)throw Error("Index too large");
const p=JSON.parse(bytes.toString("utf8")),exact=(o,k)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===k;
if(!exact(p,"kind,records,retrievedOn,version")||p.version!==1||p.kind!=="Unreviewed public evidence"||typeof p.retrievedOn!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(p.retrievedOn)||!Array.isArray(p.records)||p.records.length!==Object.keys(catalog).length)throw Error("Invalid public index");
const ids=new Set();
for(const r of p.records){
 if(!exact(r,"bytes,changed,mime,sha256,sourceId,status")||!Object.hasOwn(catalog,r.sourceId)||ids.has(r.sourceId)||typeof r.changed!=="boolean")throw Error("Unexpected record");
 ids.add(r.sourceId);
 if(r.status==="Downloaded"){
  if(typeof r.sha256!=="string"||!/^[a-f0-9]{64}$/.test(r.sha256)||!Number.isSafeInteger(r.bytes)||r.bytes<1||r.bytes>12*1024*1024||!["text/html","application/pdf","text/plain","application/json"].includes(r.mime))throw Error("Invalid downloaded metadata");
 }else if(r.status!=="Unavailable"||r.sha256!==null||r.bytes!==null||r.mime!==null||r.changed)throw Error("Invalid unavailable metadata");
}
const key=createPrivateKey(await readFile(keyPath));
if(key.asymmetricKeyType!=="ec"||key.asymmetricKeyDetails?.namedCurve!=="prime256v1")throw Error("Use approved P-256 key");
await writeFile(output,JSON.stringify({payload:bytes.toString("base64"),signature:sign("sha256",bytes,{key,dsaEncoding:"ieee-p1363"}).toString("base64")}),{flag:"wx",mode:0o644});
