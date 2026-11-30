// Native desktop bridge is used only in the owner-authenticated WKWebView.
 // It accepts ONLY the already encrypted portable vault envelope, never a
 // ledger, passphrase or key. An unavailable bridge must not fall back to IDB.
import type {EncryptedStore} from "./localVault";
type NativeHost={__ATLAS_NATIVE__?:boolean;webkit?:{messageHandlers?:{atlasVault?:{postMessage:(value:unknown)=>Promise<unknown>}}}};
const host=()=>globalThis as unknown as NativeHost;
export function isNativeVault(){return host().__ATLAS_NATIVE__===true;}
export function storageAvailable(){return isNativeVault()||typeof indexedDB!=="undefined";}
async function request(value:unknown){
 const handler=host().webkit?.messageHandlers?.atlasVault;
 if(!isNativeVault()||!handler)throw Error("Native encrypted store unavailable");
 return handler.postMessage(value);
}
function checked(v:unknown):string|null{
 if(v===null)return null;if(typeof v!=="string"||v.length>8000000)throw Error("Invalid native envelope");
 const e=JSON.parse(v);
 if(!e||typeof e!=="object"||Object.keys(e).sort().join(",")!=="ciphertext,iv,salt,version"||e.version!==1)throw Error("Only encrypted portable envelopes can cross the native boundary");
 function length(s:unknown){if(typeof s!=="string"||s.length%4||!s.length||!/^[A-Za-z0-9+/]+={0,2}$/.test(s))throw Error("Invalid envelope bytes");const decoded=atob(s);if(btoa(decoded)!==s)throw Error("Noncanonical envelope bytes");return decoded.length;}
 if(length(e.salt)!==16||length(e.iv)!==12||length(e.ciphertext)<16)throw Error("Invalid encrypted envelope");
 return v;
}
export function nativeStore(profile:string):EncryptedStore{
 return {async read(){return checked(await request({op:"read",profile}));},async replace(expected,next){checked(expected);checked(next);if(await request({op:"replace",profile,expected,next})!==true)throw Error("Native save rejected");}};
}
export async function nativeProfiles():Promise<string[]>{
 const result=await request({op:"list"});
 if(!Array.isArray(result)||result.length>1000||result.some(v=>typeof v!=="string"||v!=="default"&&!/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(v)))throw Error("Invalid native profiles");
 return result;
}
