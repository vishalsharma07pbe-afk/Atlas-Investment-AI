// Operator-side only. This signs a reviewer's explicit attestation, not an
// automatic review. No private ledger or user input is accepted.
import {readFile,writeFile} from "node:fs/promises";
import {createPrivateKey,createPublicKey,createHash,verify,sign} from "node:crypto";
import {pathToFileURL} from "node:url";
const base=new URL("../frontend/trading-dashboard/src/privateFinance/",import.meta.url);
const exact=(v,keys)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===keys;
const date=v=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
const today=()=>new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
const hash=v=>createHash("sha256").update(v).digest("hex");
function b64(v,max){if(typeof v!=="string"||v.length>max||v.length%4||!/^[A-Za-z0-9+/]+={0,2}$/.test(v))throw Error("Invalid signed index encoding");return Buffer.from(v,"base64");}
function p256(k){if(k.asymmetricKeyType!=="ec"||k.asymmetricKeyDetails?.namedCurve!=="prime256v1")throw Error("P-256 key required");return k;}
export function prepareReview({index,publisherKey,reviewerKey,catalog,bundle,reviewedOn,expiresOn,from,through,now,confirmed}){
 if(!confirmed||!date(now)||!date(reviewedOn)||!date(expiresOn)||reviewedOn<from||reviewedOn>now||expiresOn<now||expiresOn>through||expiresOn<reviewedOn||!/^ATLAS-PRIVATE-RULES-20\d\d-\d\d-\d\d-v[1-9][0-9]*$/.test(bundle))throw Error("Review attestation or date outside compiled scope");
 const pub=p256(createPublicKey(publisherKey)),reviewer=p256(createPrivateKey(reviewerKey)),der=k=>k.export({type:"spki",format:"der"});
 if(der(pub).equals(der(createPublicKey(reviewer))))throw Error("Reviewer key must be independent");
 if(!exact(index,"payload,signature"))throw Error("Invalid evidence envelope");
 const raw=b64(index.payload,16000),signature=b64(index.signature,100);
 if(signature.length!==64||!verify("sha256",raw,{key:pub,dsaEncoding:"ieee-p1363"},signature))throw Error("Evidence publisher signature rejected");
 const p=JSON.parse(raw.toString("utf8"));
 if(!exact(p,"kind,records,retrievedOn,version")||p.version!==1||p.kind!=="Unreviewed public evidence"||!date(p.retrievedOn)||p.retrievedOn>reviewedOn||Date.parse(now)-Date.parse(p.retrievedOn)>31*86400000||!Array.isArray(p.records)||p.records.length!==Object.keys(catalog).length)throw Error("Incomplete or stale evidence");
 const seen=new Set();
 for(const r of p.records){
  if(!exact(r,"bytes,changed,mime,sha256,sourceId,status")||!Object.hasOwn(catalog,r.sourceId)||seen.has(r.sourceId)||r.status!=="Downloaded"||typeof r.changed!=="boolean"||typeof r.sha256!=="string"||!/^[a-f0-9]{64}$/.test(r.sha256)||!Number.isSafeInteger(r.bytes)||r.bytes<1||r.bytes>12*1024*1024||!["text/html","application/pdf","text/plain","application/json"].includes(r.mime))throw Error("Every reviewed source must be complete");
  seen.add(r.sourceId);
 }
 const payload=Buffer.from(JSON.stringify({version:1,kind:"Independent bundled rule review",bundle,reviewedOn,expiresOn,indexHash:hash(raw)}));
 return {payload:payload.toString("base64"),signature:sign("sha256",payload,{key:reviewer,dsaEncoding:"ieee-p1363"}).toString("base64")};
}
async function main(){
 const [indexFile,publisherFile,reviewerFile,reviewedOn,expiresOn,output,consent]=process.argv.slice(2);
 if(!indexFile||!publisherFile||!reviewerFile||!output||[indexFile,publisherFile,reviewerFile].includes(output)||consent!=="--confirm-independent-review")throw Error("Usage: node scripts/sign_independent_rule_review.mjs signed-index.json publisher-public.pem reviewer-private.pem YYYY-MM-DD YYYY-MM-DD signed-review.json --confirm-independent-review");
 const [catalog,gate,knowledge,indexText,publisherKey,reviewerKey]=await Promise.all([readFile(new URL("officialSources.json",base),"utf8"),readFile(new URL("knowledgeGate.ts",base),"utf8"),readFile(new URL("knowledge.ts",base),"utf8"),readFile(indexFile,"utf8"),readFile(publisherFile),readFile(reviewerFile)]);
 if(indexText.length>20000)throw Error("Index too large");
 const bundle=gate.match(/ruleBundleVersion="([^"]+)"/)?.[1],dates=knowledge.match(/reviewedOn="([^"]+)",reviewBy="([^"]+)"/);
 if(!bundle||!dates)throw Error("Compiled review scope unavailable");
 const envelope=prepareReview({index:JSON.parse(indexText),publisherKey,reviewerKey,catalog:JSON.parse(catalog),bundle,reviewedOn,expiresOn,from:dates[1],through:dates[2],now:today(),confirmed:true});
 await writeFile(output,JSON.stringify(envelope),{flag:"wx",mode:0o644});
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href)await main();
