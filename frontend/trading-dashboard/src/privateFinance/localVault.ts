// Explicitly opted-in encrypted browser storage. No plaintext, passphrase,
// CryptoKey, provider credentials, or financial indexes persist here.
import {createVaultSession,openVaultSession} from "./vault";
import type {Ledger} from "./ledger";
const DB="atlas-private-encrypted-preview-v1",STORE="vault",KEY="encrypted";
export type EncryptedStore={read:()=>Promise<string|null>;replace:(expected:string|null,next:string|null)=>Promise<void>};
function openDB():Promise<IDBDatabase>{
 return new Promise((resolve,reject)=>{
  const req=indexedDB.open(DB,1);
  req.onupgradeneeded=()=>{req.result.createObjectStore(STORE);};
  req.onerror=()=>reject(Error("Local vault unavailable"));
  req.onblocked=()=>reject(Error("Local vault blocked"));
  req.onsuccess=()=>resolve(req.result);
 });
}
export const browserStore:EncryptedStore={
 async read(){
  const db=await openDB();
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(STORE,"readonly"),req=tx.objectStore(STORE).get(KEY);
   let value:string|null=null;
   req.onsuccess=()=>{if(req.result!==undefined){if(typeof req.result!=="string"||req.result.length>8000000){tx.abort();return;}value=req.result;}};
   tx.oncomplete=()=>{db.close();resolve(value);};
   tx.onabort=tx.onerror=()=>{db.close();reject(Error("Local vault read failed"));};
  });
 },
 async replace(expected,next){
  if(next!==null&&(typeof next!=="string"||next.length>8000000))throw Error("Invalid vault");
  const db=await openDB();
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(STORE,"readwrite"),store=tx.objectStore(STORE),req=store.get(KEY);
   req.onsuccess=()=>{if((req.result??null)!==expected){tx.abort();return;}if(next===null)store.delete(KEY);else store.put(next,KEY);};
   tx.oncomplete=()=>{db.close();resolve();};
   tx.onabort=tx.onerror=()=>{db.close();reject(Error("Local vault changed or could not save"));};
  });
 }
};
export type AutoSession={save:(ledger:Ledger)=>Promise<void>;erase:()=>Promise<void>};
// Serialize writes and fail closed after a conflict. Only the current unlocked
// session holds a nonextractable AES key. Never retain the passphrase.
function queue(store:EncryptedStore,initial:string|null,seal:(l:Ledger)=>Promise<string>):AutoSession{
 let previous=initial,tail=Promise.resolve(),last:Ledger|undefined,closed=false;
 return {save(l){
  if(closed)return Promise.reject(Error("Vault session closed"));
  if(last===l)return tail;
  last=l;
  tail=tail.then(async()=>{const next=await seal(l);await store.replace(previous,next);previous=next;});
  return tail;
 },erase(){
  if(closed)return Promise.reject(Error("Vault session closed"));
  closed=true;tail=tail.then(async()=>{await store.replace(previous,null);previous=null;last=undefined;});return tail;
 }};
}
export async function startAutoSave(password:string,store=browserStore){
 if(await store.read()!==null)throw Error("Open existing local vault instead");
 const session=await createVaultSession(password);
 return queue(store,null,session.seal);
}
export async function resumeAutoSave(password:string,store=browserStore){
 const raw=await store.read();if(raw===null)throw Error("No saved vault");
 const session=await openVaultSession(raw,password);
 return {ledger:session.ledger,session:queue(store,raw,session.seal)};
}
