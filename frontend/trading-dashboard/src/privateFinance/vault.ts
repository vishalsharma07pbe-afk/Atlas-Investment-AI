import {validate,type Ledger} from "./ledger";
const ITERATIONS=600000;
const encoder=new TextEncoder(),decoder=new TextDecoder("utf-8",{fatal:true});
const b64=(v:Uint8Array)=>btoa(Array.from(v,b=>String.fromCharCode(b)).join(""));
const bytes=(v:string)=>{if(!v.length||v.length%4!==0||!/^[A-Za-z0-9+/]+={0,2}$/.test(v))throw Error("Invalid vault encoding");return Uint8Array.from(atob(v),c=>c.charCodeAt(0));};
const aad=encoder.encode("ATLAS private finance vault v1");
async function key(password:string,salt:Uint8Array){
 if(password.length<12||password.length>256)throw Error("Use a passphrase of at least 12 characters");
 const raw=await crypto.subtle.importKey("raw",encoder.encode(password),"PBKDF2",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"PBKDF2",salt,iterations:ITERATIONS,hash:"SHA-256"},raw,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
async function sealWithKey(ledger:Ledger,salt:Uint8Array,sessionKey:CryptoKey):Promise<string>{
 const clean=validate(ledger),iv=crypto.getRandomValues(new Uint8Array(12));
 const encrypted=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:aad},sessionKey,encoder.encode(JSON.stringify(clean)));
 const serialized=JSON.stringify({version:1,salt:b64(salt),iv:b64(iv),ciphertext:b64(new Uint8Array(encrypted))});
 if(serialized.length>8000000)throw Error("Vault too large");return serialized;
}
export async function createVaultSession(password:string){
 const salt=crypto.getRandomValues(new Uint8Array(16)),sessionKey=await key(password,salt);
 return {seal:(ledger:Ledger)=>sealWithKey(ledger,salt,sessionKey)};
}
export async function seal(ledger:Ledger,password:string):Promise<string>{return (await createVaultSession(password)).seal(ledger);}
export async function openVaultSession(serialized:string,password:string){
 if(serialized.length>8000000)throw Error("Vault too large");
 const e=JSON.parse(serialized);
 if(!e||typeof e!=="object"||Object.keys(e).sort().join(",")!=="ciphertext,iv,salt,version"||e.version!==1||typeof e.salt!=="string"||typeof e.iv!=="string"||typeof e.ciphertext!=="string")throw Error("Unsupported vault");
 const salt=bytes(e.salt),iv=bytes(e.iv),cipher=bytes(e.ciphertext);
 if(salt.length!==16||iv.length!==12||cipher.length<16)throw Error("Invalid vault");
 const sessionKey=await key(password,salt);
 const clear=await crypto.subtle.decrypt({name:"AES-GCM",iv,additionalData:aad},sessionKey,cipher);
 return {ledger:validate(JSON.parse(decoder.decode(clear))),seal:(ledger:Ledger)=>sealWithKey(ledger,salt,sessionKey)};
}

export async function openVault(serialized:string,password:string):Promise<Ledger>{return (await openVaultSession(serialized,password)).ledger;}
