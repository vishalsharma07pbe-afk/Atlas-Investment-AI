import {it,expect} from "vitest";
import {emptyLedger,validate,summarize} from "./ledger";
import {createInboxKey,setInboxKey,inboxRecipient,importEncryptedInbox} from "./encryptedInbox";
const b64=(a:ArrayBuffer)=>btoa(String.fromCharCode(...new Uint8Array(a)));
it("decrypts a recipient-bound snapshot locally and rejects tampering or another recipient",async()=>{
 const k=await createInboxKey(),l=setInboxKey(emptyLedger(),k),recipient=await inboxRecipient(k);
 const publicKey=await crypto.subtle.importKey("spki",Uint8Array.from(atob(k.publicSpki),c=>c.charCodeAt(0)),{name:"RSA-OAEP",hash:"SHA-256"},false,["encrypt"]);
 const secret=crypto.getRandomValues(new Uint8Array(32)),iv=crypto.getRandomValues(new Uint8Array(12)),aes=await crypto.subtle.importKey("raw",secret,"AES-GCM",false,["encrypt"]);
 const type="atlas.private.encrypted.payments.v1",packet={schema_version:2,currency:"INR",entries:[{id:"00000000-0000-4000-8000-000000000001",date:"2025-01-01",paise:1000,kind:"Expense",method:"Bank",category:"Food",source:"Sanitized statement",status:"Confirmed",confidence:"Reported"}]};
 const ciphertext=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:new TextEncoder().encode(type+":"+recipient)},aes,new TextEncoder().encode(JSON.stringify(packet)));
 const wrappedKey=await crypto.subtle.encrypt({name:"RSA-OAEP"},publicKey,secret),e={type,version:1,recipient,nonce:b64(iv.buffer),wrappedKey:b64(wrappedKey),ciphertext:b64(ciphertext)};
 const next=await importEncryptedInbox(l,JSON.stringify(e));
 expect(summarize(next.ledger,"2025-01").expenses).toBe(1000);expect(next.ledger.captures[0].signer).toBeUndefined();
 expect((await importEncryptedInbox(next.ledger,JSON.stringify(e))).changed).toBe(false);
 await expect(importEncryptedInbox(l,JSON.stringify({...e,recipient:"a".repeat(64)}))).rejects.toThrow();
 const corrupt=new Uint8Array(ciphertext);corrupt[0]^=1;
 await expect(importEncryptedInbox(l,JSON.stringify({...e,ciphertext:b64(corrupt.buffer)}))).rejects.toThrow();
 expect(validate(next.ledger)).toEqual(next.ledger);
},30000);