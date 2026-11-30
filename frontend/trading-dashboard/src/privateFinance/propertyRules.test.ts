import {it,expect} from "vitest";
import {emptyLedger,validate} from "./ledger";
import {assessStatePropertyFees} from "./propertyRules";
import {ruleBundleVersion} from "./knowledgeGate";
import {sourceKeys} from "./knowledge";
import type {PropertyCase} from "./propertyIntelligence";
const now="2026-11-30",hash="a".repeat(64),r:PropertyCase={id:"00000000-0000-4000-8000-000000000001",jurisdiction:"Delhi",type:"Ready home",price:10000000,assetId:null,mortgageId:null,quote:null,reviews:[]};
const base=()=>validate({...emptyLedger(),operations:{...emptyLedger().operations,evidenceState:{retrievedOn:now,hash,records:sourceKeys.map(sourceId=>({sourceId,sha256:"b".repeat(64)})),changedSources:[]}}});
const f={bps:500,fixed:0,minimum:0,maximum:null,rounding:"Nearest rupee"};
// Synthetic numbers exercise the contract, NOT Delhi statutory rates.
const schedule={version:1,kind:"Reviewed property fee schedule",bundle:ruleBundleVersion,indexHash:hash,reviewedOn:now,expiresOn:"2026-12-10",rules:[{jurisdiction:"Delhi",type:"Ready home",from:now,through:"2026-12-10",minBasis:1,maxBasis:50000000,duty:f,registration:{...f,bps:100,maximum:10000}}]};
const b64=(v:ArrayBuffer|Uint8Array)=>btoa(String.fromCharCode(...new Uint8Array(v)));
it("accepts only an exact signed reviewer schedule and current evidence; no fallback across states",async()=>{
 const reviewer=await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},true,["sign","verify"]),publisher=await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},true,["sign","verify"]);
 const rk=b64(await crypto.subtle.exportKey("spki",reviewer.publicKey)),pk=b64(await crypto.subtle.exportKey("spki",publisher.publicKey));
 async function signed(value:unknown){const bytes=new TextEncoder().encode(JSON.stringify(value)),signature=b64(await crypto.subtle.sign({name:"ECDSA",hash:"SHA-256"},reviewer.privateKey,bytes));return JSON.stringify({payload:b64(bytes),signature});}
 const envelope=await signed(schedule),l=base(),input={basis:10000000,confirmed:true};
 expect(await assessStatePropertyFees(l,r,input,envelope,now,rk,pk)).toMatchObject({duty:500000,registration:10000});
 await expect(assessStatePropertyFees(l,{...r,jurisdiction:"Uttar Pradesh"},input,envelope,now,rk,pk)).rejects.toThrow();
 await expect(assessStatePropertyFees(l,r,{...input,confirmed:false},envelope,now,rk,pk)).rejects.toThrow();
 await expect(assessStatePropertyFees(l,r,input,envelope,now,pk,rk)).rejects.toThrow();
 await expect(assessStatePropertyFees(l,r,input,envelope,now,rk,rk)).rejects.toThrow();
 await expect(assessStatePropertyFees(emptyLedger(),r,input,envelope,now,rk,pk)).rejects.toThrow();
 await expect(assessStatePropertyFees(l,r,input,envelope,"2026-12-11",rk,pk)).rejects.toThrow();
 const ambiguous=await signed({...schedule,rules:[...schedule.rules,...schedule.rules]});
 await expect(assessStatePropertyFees(l,r,input,ambiguous,now,rk,pk)).rejects.toThrow();
});
