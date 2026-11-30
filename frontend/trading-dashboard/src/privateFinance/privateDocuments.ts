// Separate password and domain-separated authenticated encryption for strictly
// typed sanitized document cards and consented aggregate family snapshots.
// Never import or store original PDF/image/email/identity documents.
import {day} from "./ledger";
import {privateId,privateDate,privateAmount,privateOption,strictObject,readFamilySnapshot,type FamilySnapshot} from "./familyFinance";
export const documentTypes=["Insurance summary","Nomination review","Will review","Tax receipt summary","Loan summary","Property review","Investment summary","Emergency instructions"] as const;
export const documentStatuses=["Needs review","Reviewed externally","Needs renewal","Not available"] as const;
export type DocumentCard={id:string;type:typeof documentTypes[number];status:typeof documentStatuses[number];reviewedOn:string;renewOn:string|null;amount:number|null};
export type PrivateEnvelope={version:1;kind:"documents"|"family-summary";salt:string;iv:string;ciphertext:string};
type Kind=PrivateEnvelope["kind"];
const enc=new TextEncoder(),dec=new TextDecoder("utf-8",{fatal:true});
const b64=(b:Uint8Array)=>btoa(Array.from(b,v=>String.fromCharCode(v)).join(""));
function bytes(v:unknown,max:number):Uint8Array<ArrayBuffer>{if(typeof v!=="string"||!v.length||v.length>max||v.length%4||!/^[A-Za-z0-9+/]+={0,2}$/.test(v))throw Error("Invalid protected file");const raw=Uint8Array.from(atob(v),c=>c.charCodeAt(0));if(b64(raw)!==v)throw Error("Noncanonical encoding");return raw;}
export function readPrivateEnvelope(v:unknown,kind:Kind):PrivateEnvelope{
 const p=strictObject(v,["version","kind","salt","iv","ciphertext"]);
 if(p.version!==1||p.kind!==kind||bytes(p.salt,24).length!==16||bytes(p.iv,16).length!==12||bytes(p.ciphertext,400000).length<16)throw Error("Invalid protected file");
 return {version:1,kind,salt:p.salt as string,iv:p.iv as string,ciphertext:p.ciphertext as string};
}
export function readDocumentCards(v:unknown):DocumentCard[]{
 if(!Array.isArray(v)||v.length>500)throw Error("Document card limit");
 const rows=v.map(raw=>{const r=strictObject(raw,["id","type","status","reviewedOn","renewOn","amount"]),reviewedOn=privateDate(r.reviewedOn),renewOn=r.renewOn===null?null:privateDate(r.renewOn);if(reviewedOn>day()||renewOn!==null&&renewOn<reviewedOn)throw Error("Invalid document dates");return {id:privateId(r.id),type:privateOption(r.type,documentTypes),status:privateOption(r.status,documentStatuses),reviewedOn,renewOn,amount:r.amount===null?null:privateAmount(r.amount)};});
 if(new Set(rows.map(r=>r.id)).size!==rows.length)throw Error("Duplicate document card");return rows;
}
function payload(v:unknown,kind:Kind){return kind==="documents"?readDocumentCards(v):readFamilySnapshot(v);}
async function key(password:string,salt:Uint8Array<ArrayBuffer>){
 if(password.length<12||password.length>256)throw Error("Use a separate passphrase of at least 12 characters");
 const secret=await crypto.subtle.importKey("raw",enc.encode(password),"PBKDF2",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"PBKDF2",salt,iterations:600000,hash:"SHA-256"},secret,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
const aad=(kind:Kind)=>enc.encode("ATLAS protected local "+kind+" v1");
export async function sealPrivate<T extends Kind>(kind:T,value:unknown,password:string):Promise<PrivateEnvelope>{
 const clean=payload(value,kind),salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12)),k=await key(password,salt);
 const cipher=new Uint8Array(await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:aad(kind)},k,enc.encode(JSON.stringify(clean))));
 return readPrivateEnvelope({version:1,kind,salt:b64(salt),iv:b64(iv),ciphertext:b64(cipher)},kind);
}
export async function openPrivate(kind:"documents",value:unknown,password:string):Promise<DocumentCard[]>;
export async function openPrivate(kind:"family-summary",value:unknown,password:string):Promise<FamilySnapshot>;
export async function openPrivate(kind:Kind,value:unknown,password:string):Promise<DocumentCard[]|FamilySnapshot>{
 const p=readPrivateEnvelope(value,kind),salt=bytes(p.salt,24),iv=bytes(p.iv,16),cipher=bytes(p.ciphertext,400000),k=await key(password,salt);
 const raw=await crypto.subtle.decrypt({name:"AES-GCM",iv,additionalData:aad(kind)},k,cipher);
 return payload(JSON.parse(dec.decode(raw)),kind);
}
export function exportPrivateFile(value:PrivateEnvelope){
 const blob=new Blob([JSON.stringify(readPrivateEnvelope(value,value.kind))],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");
 a.href=url;a.download=value.kind==="documents"?"atlas-sanitized-document-vault.atlas":"atlas-family-summary.atlas";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function readProtectedFile(file:File,kind:Kind):Promise<PrivateEnvelope>{if(file.size>410000)throw Error("Protected file too large");return file.text().then(s=>readPrivateEnvelope(JSON.parse(s),kind));}
