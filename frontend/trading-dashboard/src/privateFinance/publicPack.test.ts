import {expect,it} from "vitest";
import {verifyPublicPack,applyMetalQuotes} from "./publicPack";
import {emptyLedger,validate} from "./ledger";
const now="2025-01-10";
const b64=(b:ArrayBuffer|Uint8Array)=>btoa(String.fromCharCode(...new Uint8Array(b instanceof Uint8Array?b:b)));
const data={version:1,issuedOn:now,expiresOn:"2025-01-12",quotes:[{kind:"Physical gold",asOf:now,paisePerPureGram:1000000,reference:"Licensed metal reference"}]};
it("verifies a signed public pack, rejects tampering and applies newer metal values without private requests",async()=>{
 const keys=await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},true,["sign","verify"]);
 const pub=b64(await crypto.subtle.exportKey("spki",keys.publicKey));
 const bytes=new TextEncoder().encode(JSON.stringify(data));
 const sig=b64(await crypto.subtle.sign({name:"ECDSA",hash:"SHA-256"},keys.privateKey,bytes));
 const envelope=JSON.stringify({payload:b64(bytes),signature:sig}),p=await verifyPublicPack(envelope,pub,now);
 await expect(verifyPublicPack(envelope,pub,"2025-01-20")).rejects.toThrow();
 await expect(verifyPublicPack(JSON.stringify({payload:b64(new TextEncoder().encode(JSON.stringify({...data,version:2}))),signature:sig}),pub,now)).rejects.toThrow();
 const l=validate({...emptyLedger(),assets:[{id:"00000000-0000-4000-8000-000000000001",kind:"Physical gold",valuePaise:5000000,valuedOn:"2025-01-09",maturityOn:null,terms:{type:"Metal",weightMg:10000,purityBps:9000,referencePaisePerGram:800000,discountBps:1000,cost:7000000}}]});
 const next=applyMetalQuotes(l,p,now);
 expect(next.changed).toBe(1);expect(next.ledger.assets[0]).toMatchObject({valuePaise:8100000,valuedOn:now,valuationEvidence:{kind:"Signed metal reference",packHash:p.hash}});
 expect(applyMetalQuotes(next.ledger,p,now).changed).toBe(0);expect(l.assets[0].valuePaise).toBe(5000000);
});
