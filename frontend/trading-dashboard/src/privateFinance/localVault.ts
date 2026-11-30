// Explicitly opted-in encrypted browser storage. No plaintext, passphrase,
// CryptoKey, provider credentials, or financial indexes persist here.
import {isNativeVault,nativeStore,nativeProfiles} from "./nativeStore";
import {createVaultSession,openVaultSession} from "./vault";
import type {Ledger} from "./ledger";
const DB="atlas-private-encrypted-preview-v1",STORE="vault",KEY="encrypted";
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const DEFAULT_PROFILE="default";
export function profileStorageKey(id:string){if(id===DEFAULT_PROFILE)return KEY;if(!UUID.test(id))throw Error("Invalid local profile");return "profile:"+id;}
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
export function browserStoreForProfile(profileId:string):EncryptedStore{
 const key=profileStorageKey(profileId);
 if(isNativeVault())return nativeStore(profileId);
 return {
 async read(){
  const db=await openDB();
  return new Promise((resolve,reject)=>{
   const tx=db.transaction(STORE,"readonly"),req=tx.objectStore(STORE).get(key);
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
   const tx=db.transaction(STORE,"readwrite"),store=tx.objectStore(STORE),req=store.get(key);
   req.onsuccess=()=>{if((req.result??null)!==expected){tx.abort();return;}if(next===null)store.delete(key);else store.put(next,key);};
   tx.oncomplete=()=>{db.close();resolve();};
   tx.onabort=tx.onerror=()=>{db.close();reject(Error("Local vault changed or could not save"));};
  });
 }
};
}
export const browserStore=browserStoreForProfile(DEFAULT_PROFILE);
export async function listBrowserProfiles():Promise<string[]>{
 if(isNativeVault())return nativeProfiles();
 const db=await openDB();
 return new Promise((resolve,reject)=>{
  const tx=db.transaction(STORE,"readonly"),req=tx.objectStore(STORE).getAllKeys();
  let result:string[]=[];
  req.onsuccess=()=>{result=req.result.flatMap(k=>typeof k==="string"?(k===KEY?[DEFAULT_PROFILE]:k.startsWith("profile:")&&UUID.test(k.slice(8))?[k.slice(8)]:[]):[]).sort();};
  tx.oncomplete=()=>{db.close();resolve(result);};tx.onabort=tx.onerror=()=>{db.close();reject(Error("Could not list encrypted profiles"));};
 });
}
export type AutoSession={save:(ledger:Ledger)=>Promise<void>;erase:()=>Promise<void>;snapshot:()=>Promise<string>;rotate:(currentPassword:string,newPassword:string)=>Promise<void>;restore:(encrypted:string,backupPassword:string,currentPassword:string)=>Promise<Ledger>;close:()=>void};
// Serialize writes and fail closed after a conflict. Only the current unlocked
// session holds a nonextractable AES key. Never retain the passphrase.
function queue(store:EncryptedStore,initial:string|null,initialSeal:(l:Ledger)=>Promise<string>):AutoSession{
 let previous=initial,tail=Promise.resolve(),last:Ledger|undefined,closed=false,exclusive=false;
 let seal:((l:Ledger)=>Promise<string>)|null=initialSeal;
 const available=()=>{if(closed||!seal)throw Error("Vault session closed");if(exclusive)throw Error("Vault operation in progress");};
 async function current(){
  await tail;
  if(closed||!seal||previous===null||await store.read()!==previous)throw Error("Vault changed or closed");
  return previous;
 }
 async function mutate<T>(fn:(raw:string)=>Promise<T>):Promise<T>{
  available();exclusive=true;
  try{return await fn(await current());}finally{exclusive=false;}
 }
 return {save(l){
  try{available();}catch(e){return Promise.reject(e);}
  if(last===l)return tail;
  last=l;
  tail=tail.then(async()=>{if(closed||!seal)throw Error("Vault session closed");const next=await seal(l);if(closed)throw Error("Vault session closed");await store.replace(previous,next);previous=next;});
  return tail;
 },async snapshot(){return mutate(async raw=>raw);},
 async rotate(currentPassword,newPassword){
  return mutate(async raw=>{
   if(currentPassword===newPassword)throw Error("Choose a different passphrase");
   const opened=await openVaultSession(raw,currentPassword),fresh=await createVaultSession(newPassword);
   const next=await fresh.seal(opened.ledger);
   if(closed)throw Error("Vault session closed");
   await store.replace(raw,next);previous=next;seal=fresh.seal;last=undefined;
  });
 },async restore(encrypted,backupPassword,currentPassword){
  return mutate(async raw=>{
   await openVaultSession(raw,currentPassword);
   const backup=await openVaultSession(encrypted,backupPassword);
   if(closed||!seal)throw Error("Vault session closed");
   const next=await seal(backup.ledger);
   if(closed)throw Error("Vault session closed");
   await store.replace(raw,next);previous=next;last=undefined;return backup.ledger;
  });
 },erase(){
  try{available();}catch(e){return Promise.reject(e);}
  exclusive=true;
  tail=tail.then(async()=>{if(closed)throw Error("Vault session closed");await store.replace(previous,null);previous=null;last=undefined;closed=true;seal=null;}).finally(()=>{exclusive=false;});
  return tail;
 },close(){closed=true;seal=null;last=undefined;}};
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
