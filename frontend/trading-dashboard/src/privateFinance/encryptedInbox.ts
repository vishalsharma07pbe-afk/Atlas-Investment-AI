// A per-vault recipient key encrypts already-sanitized background snapshots.
// Encryption is not exporter authentication. Import remains unsigned unless
// a separate verified source protocol is used.
import {validate,type Ledger} from "./ledger";
import {MAX_SOURCE_BYTES,mergeSource} from "./sourceRefresh";
import {autoRecordMerchantExpenses} from "./ingestion";
export type InboxKey={publicSpki:string;privatePkcs8:string};
const DOMAIN="atlas.private.encrypted.payments.v1";
const encoder=new TextEncoder();
const b64=(a:Uint8Array)=>{let s="";for(let i=0;i<a.length;i+=8192)s+=String.fromCharCode(...a.subarray(i,i+8192));return btoa(s);};
function decode(v:unknown,max:number):Uint8Array<ArrayBuffer>{
 if(typeof v!=="string"||!v.length||v.length>max||v.length%4||!/^[A-Za-z0-9+/]+={0,2}$/.test(v))throw Error("Invalid inbox encoding");
 const s=atob(v),a=new Uint8Array(s.length);for(let i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return a;
}
function exact(v:unknown,keys:string):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==keys)throw Error("Unexpected inbox fields");
 return v as Record<string,unknown>;
}
export function readInboxKey(v:unknown):InboxKey{
 const k=exact(v,"privatePkcs8,publicSpki"),pub=decode(k.publicSpki,1024),priv=decode(k.privatePkcs8,4096);
 if(pub.length<400||priv.length<1500)throw Error("Invalid recipient key");
 return {publicSpki:k.publicSpki as string,privatePkcs8:k.privatePkcs8 as string};
}
export async function createInboxKey():Promise<InboxKey>{
 const pair=await crypto.subtle.generateKey({name:"RSA-OAEP",modulusLength:3072,publicExponent:new Uint8Array([1,0,1]),hash:"SHA-256"},true,["encrypt","decrypt"]);
 return readInboxKey({publicSpki:b64(new Uint8Array(await crypto.subtle.exportKey("spki",pair.publicKey))),privatePkcs8:b64(new Uint8Array(await crypto.subtle.exportKey("pkcs8",pair.privateKey)))});
}
export function setInboxKey(l:Ledger,k:InboxKey){
 if(l.operations.inboxKey)throw Error("Recipient already exists; retain backups before replacing a vault");
 return validate({...l,operations:{...l.operations,inboxKey:readInboxKey(k)}});
}
export async function inboxRecipient(k:InboxKey){
 const p=decode(k.publicSpki,1024);
 return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",p)),b=>b.toString(16).padStart(2,"0")).join("");
}
export async function decryptInbox(raw:string,key:InboxKey){
 if(raw.length>MAX_SOURCE_BYTES*2)throw Error("Inbox too large");
 const e=exact(JSON.parse(raw),"ciphertext,nonce,recipient,type,version,wrappedKey");
 const recipient=await inboxRecipient(key);
 if(e.type!==DOMAIN||e.version!==1||e.recipient!==recipient)throw Error("Wrong inbox recipient");
 const wrapped=decode(e.wrappedKey,512),iv=decode(e.nonce,16),cipher=decode(e.ciphertext,Math.ceil((MAX_SOURCE_BYTES+16)*4/3)+8);
 if(wrapped.length!==384||iv.length!==12||cipher.length<16||cipher.length>MAX_SOURCE_BYTES+16)throw Error("Invalid inbox sizes");
 const privateKey=await crypto.subtle.importKey("pkcs8",decode(key.privatePkcs8,4096),{name:"RSA-OAEP",hash:"SHA-256"},false,["decrypt"]);
 const rawKey=await crypto.subtle.decrypt({name:"RSA-OAEP"},privateKey,wrapped);
 if(rawKey.byteLength!==32)throw Error("Invalid content key");
 const contentKey=await crypto.subtle.importKey("raw",rawKey,"AES-GCM",false,["decrypt"]);
 new Uint8Array(rawKey).fill(0);
 const clear=await crypto.subtle.decrypt({name:"AES-GCM",iv,additionalData:encoder.encode(DOMAIN+":"+recipient)},contentKey,cipher);
 try{return new TextDecoder("utf-8",{fatal:true}).decode(clear);}finally{new Uint8Array(clear).fill(0);}
}
export async function importEncryptedInbox(l:Ledger,raw:string){
 const k=l.operations.inboxKey;if(!k)throw Error("No inbox recipient");
 return mergeSource(l,await decryptInbox(raw,k),"json");
}

// Apply verified decrypted content synchronously to the current unlocked vault.
// The caller must recheck the active recipient after asynchronous decryption.
export function mergeDecryptedInbox(l:Ledger,clear:string,expectedPublicSpki:string,automatic=false){
 if(l.operations.inboxKey?.publicSpki!==expectedPublicSpki)throw Error("Inbox recipient changed");
 const merged=mergeSource(l,clear,"json");
 if(!automatic||!l.operations.autoMerchantExpenses)return merged;
 const packet=JSON.parse(clear) as {entries:{id:string}[]};
 const next=autoRecordMerchantExpenses(merged.ledger,new Set(packet.entries.map(e=>e.id)));
 return {ledger:next,changed:merged.changed||next!==merged.ledger};
}

/** Only owner-confirmed consent is stored, inside the encrypted ledger. */
export function setInboxImportConsent(l:Ledger,enabled:boolean,key?:InboxKey){
 if(typeof enabled!=="boolean"||key&&!enabled)throw Error("Invalid source consent");
 const next=key?setInboxKey(l,key):l;
 if(enabled&&!next.operations.inboxKey)throw Error("Create a recipient before enabling import");
 return validate({...next,operations:{...next.operations,inboxImportEnabled:enabled}});
}
