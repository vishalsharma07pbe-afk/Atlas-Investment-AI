import type {EncryptedStore} from "./privateFinance/localVault";
// The server is an owner-scoped ciphertext store, not a second ledger.
// Keys and decrypted records remain within the unlocked authenticated UI.
const endpoint="/api/v1/finance/snapshot";
type Snapshot={revision:number;envelope:string|null};
function checked(raw:unknown):Snapshot{
 if(!raw||typeof raw!=="object"||Object.keys(raw).sort().join(",")!=="envelope,revision")throw Error("Invalid finance response");
 const p=raw as Snapshot;
 if(!Number.isSafeInteger(p.revision)||p.revision<0||p.envelope!==null&&(typeof p.envelope!=="string"||p.envelope.length>8000000||p.revision===0))throw Error("Invalid finance response");
 return p;
}
export function ownerFinanceStore(fetcher:typeof fetch=fetch):EncryptedStore{
 let last:Snapshot|null=null;
 async function read(){const res=await fetcher(endpoint,{credentials:"same-origin",cache:"no-store",redirect:"error"});if(!res.ok)throw Error("Finance storage unavailable");last=checked(await res.json());return last.envelope;}
 return {read,async replace(expected,next){
  if(!last)await read();
  const prior=last;
  if(!prior||prior.envelope!==expected)throw Error("Finance snapshot changed");
  const res=await fetcher(endpoint,{method:"PUT",credentials:"same-origin",cache:"no-store",redirect:"error",headers:{"Content-Type":"application/json"},body:JSON.stringify({revision:prior.revision,envelope:next})});
  if(!res.ok)throw Error("Finance snapshot could not be saved");
  const current=checked(await res.json());
  if(current.revision!==prior.revision+1||current.envelope!==next)throw Error("Finance save receipt mismatch");
  last=current;
 }};
}
