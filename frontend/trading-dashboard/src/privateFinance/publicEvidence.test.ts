import {expect,it} from "vitest";
import {sourceKeys} from "./knowledge";
import {verifyEvidenceIndex} from "./publicEvidence";
const now="2025-01-10",b64=(a:ArrayBuffer|Uint8Array)=>btoa(String.fromCharCode(...new Uint8Array(a)));
it("authenticates source metadata without treating it as reviewed rules",async()=>{
 const pair=await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},true,["sign","verify"]);
 const pub=b64(await crypto.subtle.exportKey("spki",pair.publicKey));
 const payload={version:1,kind:"Unreviewed public evidence",retrievedOn:now,records:sourceKeys.map(sourceId=>({sourceId,status:"Unavailable",sha256:null,bytes:null,mime:null,changed:false}))};
 const bytes=new TextEncoder().encode(JSON.stringify(payload)),signature=b64(await crypto.subtle.sign({name:"ECDSA",hash:"SHA-256"},pair.privateKey,bytes));
 const file=JSON.stringify({payload:b64(bytes),signature}),index=await verifyEvidenceIndex(file,pub,now);
 expect(index.records).toHaveLength(sourceKeys.length);expect(index.records.every(r=>r.status==="Unavailable")).toBe(true);
 await expect(verifyEvidenceIndex(file,pub,"2025-03-01")).rejects.toThrow();
});
