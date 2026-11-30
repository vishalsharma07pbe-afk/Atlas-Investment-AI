import {it,expect} from "vitest";
import {emptyLedger,validate} from "./ledger";
import {sourceKeys,sources,taxPeriods} from "./knowledge";
import {evidenceGate,retainEvidence,importIndependentReview,ruleBundleVersion} from "./knowledgeGate";
import {taxReview,blankTaxFacts} from "./taxPreparation";
const now="2026-11-30";
function index(hash:string,changed=false,missing=false,retrievedOn=now){
 return {hash:hash.repeat(64),retrievedOn,records:sourceKeys.map(sourceId=>({sourceId,status:missing&&sourceId==="oldTax"?"Unavailable" as const:"Downloaded" as const,sha256:missing&&sourceId==="oldTax"?null:"a".repeat(64),bytes:missing&&sourceId==="oldTax"?null:100,mime:missing&&sourceId==="oldTax"?null:"text/html",changed:sourceId==="oldTax"&&changed,source:sources[sourceId]}))};
}
it("withholds dependent tax calculation after a source change, retains block through replay and restores encrypted ledger state",()=>{
 const l=emptyLedger(),fact={...blankTaxFacts(taxPeriods[0]),salary:100000000,resident:true,confirmed:true};
 expect(evidenceGate(l,["oldTax"],now).allowed).toBe(true);
 const changed=retainEvidence(l,index("a",true));
 expect(evidenceGate(changed,["oldTax"],now).allowed).toBe(false);
 expect(evidenceGate(changed,["dicgc"],now).allowed).toBe(true);
 expect(taxReview(changed,fact,now).estimate).toBeNull();
 const replay=retainEvidence(changed,index("b"));
 expect(evidenceGate(replay,["oldTax"],now).allowed).toBe(false);
 expect(()=>retainEvidence(replay,index("c",false,false,"2026-11-29"))).toThrow();
 expect(validate(replay)).toEqual(replay);
});
it("blocks missing mandatory evidence without conflating collection and independent approval",()=>{
 const l=retainEvidence(emptyLedger(),index("a",false,true));
 expect(evidenceGate(l,["oldTax"],now).allowed).toBe(false);
 expect(evidenceGate(l,["dicgc"],now).allowed).toBe(true);
 expect(evidenceGate(l,["dicgc"],"2027-01-01").allowed).toBe(false);
});
it("requires a separate signed review of the exact index and invalidates it on replacement",async()=>{
 const publisher=await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},true,["sign","verify"]),reviewer=await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},true,["sign","verify"]);
 const b64=(b:ArrayBuffer|Uint8Array)=>btoa(String.fromCharCode(...new Uint8Array(b)));
 const pub=b64(await crypto.subtle.exportKey("spki",publisher.publicKey)),rev=b64(await crypto.subtle.exportKey("spki",reviewer.publicKey));
 const l=retainEvidence(emptyLedger(),index("a",true));
 const bytes=new TextEncoder().encode(JSON.stringify({version:1,kind:"Independent bundled rule review",bundle:ruleBundleVersion,reviewedOn:now,expiresOn:"2026-12-30",indexHash:"a".repeat(64)}));
 const signature=b64(await crypto.subtle.sign({name:"ECDSA",hash:"SHA-256"},reviewer.privateKey,bytes));
 const file=JSON.stringify({payload:b64(bytes),signature});
 await expect(importIndependentReview(l,file,rev,rev,now)).rejects.toThrow();
 const approved=await importIndependentReview(l,file,rev,pub,now);
 expect(evidenceGate(approved,["oldTax"],now).allowed).toBe(true);
 expect(validate(approved)).toEqual(approved);
 const newer=retainEvidence(approved,index("b"));
 expect(evidenceGate(newer,["oldTax"],now).allowed).toBe(false);
 await expect(importIndependentReview(newer,file,rev,pub,now)).rejects.toThrow();
});
