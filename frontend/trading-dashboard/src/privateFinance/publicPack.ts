// Public-only ingress. The signing key is configured at build time, not
// accepted from an imported file. A signature authenticates the publisher,
// not market accuracy or the legal right to distribute the content.
/// <reference types="vite/client" />
import {day,validate,type Ledger} from "./ledger";
import {metalScenario} from "./calculators";
export const metalKinds=["Physical gold","Physical silver"] as const;
export type MetalKind=typeof metalKinds[number];
type Quote={kind:MetalKind;asOf:string;paisePerPureGram:number;reference:"Licensed metal reference"};
type Payload={version:1;issuedOn:string;expiresOn:string;quotes:Quote[]};
export type VerifiedPack=Payload&{hash:string};
export const configuredPublicKey=import.meta.env.VITE_ATLAS_PUBLIC_PACK_KEY as string|undefined;
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected public pack fields");
 return v as Record<string,unknown>;
}
function date(v:unknown):v is string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;const d=new Date(v+"T00:00:00Z");return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v;}
const age=(a:string,b:string)=>Math.round((Date.parse(b+"T00:00:00Z")-Date.parse(a+"T00:00:00Z"))/86400000);
function decode(s:unknown,limit:number):Uint8Array<ArrayBuffer>{
 if(typeof s!=="string"||!s.length||s.length>limit||!/^[A-Za-z0-9+/]+={0,2}$/.test(s)||s.length%4!==0)throw Error("Invalid public envelope");
 const value=atob(s),out=new Uint8Array(value.length);for(let i=0;i<value.length;i++)out[i]=value.charCodeAt(i);return out;
}
function parsePayload(v:unknown,now:string):Payload{
 const p=exact(v,["version","issuedOn","expiresOn","quotes"]);
 if(p.version!==1||!date(p.issuedOn)||!date(p.expiresOn)||!date(now)||p.issuedOn>now||p.expiresOn<now||age(p.issuedOn,p.expiresOn)<0||age(p.issuedOn,p.expiresOn)>7||!Array.isArray(p.quotes)||p.quotes.length<1||p.quotes.length>2)throw Error("Public pack expired or unsupported");
 const issued=p.issuedOn;
 const quotes:Quote[]=p.quotes.map(raw=>{
  const q=exact(raw,["kind","asOf","paisePerPureGram","reference"]);
  if(!metalKinds.includes(q.kind as MetalKind)||!date(q.asOf)||q.asOf>issued||age(q.asOf,now)>7||typeof q.paisePerPureGram!=="number"||!Number.isSafeInteger(q.paisePerPureGram)||q.paisePerPureGram<=0||q.paisePerPureGram>100000000000||q.reference!=="Licensed metal reference")throw Error("Invalid or stale quote");
  return {kind:q.kind as MetalKind,asOf:q.asOf,paisePerPureGram:q.paisePerPureGram,reference:q.reference};
 });
 if(new Set(quotes.map(q=>q.kind)).size!==quotes.length)throw Error("Duplicate public quote");
 return {version:1,issuedOn:p.issuedOn,expiresOn:p.expiresOn,quotes};
}
export async function verifySignedPublicPayload(serialized:string,publicKey:string|undefined=configuredPublicKey){
 if(!publicKey||serialized.length>20000)throw Error("Public signing trust not configured or pack too large");
 const e=exact(JSON.parse(serialized),["payload","signature"]);
 const data=decode(e.payload,16000),signature=decode(e.signature,100),keyBytes=decode(publicKey,1024);
 if(signature.length!==64)throw Error("Invalid P-256 signature");
 const key=await crypto.subtle.importKey("spki",keyBytes,{name:"ECDSA",namedCurve:"P-256"},false,["verify"]);
 if(!await crypto.subtle.verify({name:"ECDSA",hash:"SHA-256"},key,signature,data))throw Error("Untrusted public pack");
 const payload:unknown=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(data));
 const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),b=>b.toString(16).padStart(2,"0")).join("");
 return {payload,hash};
}
export async function verifyPublicPack(serialized:string,publicKey:string|undefined=configuredPublicKey,now=day()):Promise<VerifiedPack>{
 const {payload,hash}=await verifySignedPublicPayload(serialized,publicKey);return {...parsePayload(payload,now),hash};
}
// No network request, no export of quantity, cost, holdings, or result.
export function applyMetalQuotes(l:Ledger,pack:VerifiedPack,now=day()){
 if(!/^[a-f0-9]{64}$/.test(pack.hash))throw Error("Invalid public evidence");
 const {hash,...payload}=pack,p=parsePayload(payload,now);
 let changed=0;
 const assets=l.assets.map(a=>{
  const q=p.quotes.find(q=>q.kind===a.kind),t=a.terms;
  if(!q||!t||t.type!=="Metal"||q.asOf<=a.valuedOn)return a;
  const valuation=metalScenario(t.weightMg,t.purityBps,q.paisePerPureGram,t.discountBps,t.cost);
  changed++;
  return {...a,valuePaise:valuation.resale,valuedOn:q.asOf,terms:{...t,referencePaisePerGram:q.paisePerPureGram},valuationEvidence:{kind:"Signed metal reference" as const,packHash:hash}};
 });
 return {ledger:changed?validate({...l,assets}):l,changed};
}
