import {seal,openVault} from "./vault";
import type {Ledger} from "./ledger";
// A separate portable snapshot, not an escrow or replacement for the current
// password. Recovery requires possession of both this encrypted file and key.
export function generateRecoveryKey(){
 return Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,"0")).join("");
}
export async function recoverySnapshot(l:Ledger,key:string){
 if(!/^[0-9a-f]{64}$/.test(key))throw Error("Invalid recovery key");
 return seal(l,key);
}
export async function verifyRecoverySnapshot(raw:string,pass:string){
 const l=await openVault(raw,pass);
 // Return only a success marker; never mutate or return the decrypted ledger.
 if(!l)throw Error("Invalid snapshot");
 return true;
}
