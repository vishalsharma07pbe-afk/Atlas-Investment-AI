// Local-only signature verification. A pinned exporter key authenticates
// the packet bytes, not the underlying bank transaction or account ownership.
import {MAX_SOURCE_BYTES} from "./sourceRefresh";
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected signed payment fields");
 return v as Record<string,unknown>;
}
function decode(v:unknown,max:number):Uint8Array<ArrayBuffer>{
 if(typeof v!=="string"||v.length>max||!v.length||v.length%4!==0||!/^[A-Za-z0-9+/]+={0,2}$/.test(v))throw Error("Invalid signed payment encoding");
 const bytes=atob(v),out=new Uint8Array(bytes.length);for(let i=0;i<bytes.length;i++)out[i]=bytes.charCodeAt(i);return out;
}
export async function pinExporterKey(spki:string){
 const bytes=decode(spki.trim(),1024);
 const key=await crypto.subtle.importKey("spki",bytes,{name:"ECDSA",namedCurve:"P-256"},false,["verify"]);
 const signer=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
 return {key,signer};
}
export type ExporterKey=Awaited<ReturnType<typeof pinExporterKey>>;
export async function verifySignedPayments(raw:string,pinned:ExporterKey){
 if(raw.length>MAX_SOURCE_BYTES*2)throw Error("Signed packet too large");
 const e=exact(JSON.parse(raw),["payload","signature"]);
 const data=decode(e.payload,Math.ceil(MAX_SOURCE_BYTES*4/3)+1024),signature=decode(e.signature,100);
 if(signature.length!==64||data.length>MAX_SOURCE_BYTES||!await crypto.subtle.verify({name:"ECDSA",hash:"SHA-256"},pinned.key,signature,data))throw Error("Exporter signature rejected");
 const p=exact(JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(data)),["type","version","packet"]);
 if(p.type!=="atlas.private.sanitized.payments"||p.version!==1)throw Error("Unsupported signed payment domain");
 return {raw:JSON.stringify(p.packet),signer:pinned.signer};
}
