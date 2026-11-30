import test from "node:test";
import assert from "node:assert/strict";
import {generateKeyPairSync,createHash,sign,verify} from "node:crypto";
import {prepareReview} from "./sign_independent_rule_review.mjs";
test("independent approval is bound to a complete verified index",()=>{
 const make=()=>generateKeyPairSync("ec",{namedCurve:"prime256v1",publicKeyEncoding:{type:"spki",format:"pem"},privateKeyEncoding:{type:"pkcs8",format:"pem"}});
 const publisher=make(),reviewer=make(),now="2026-11-30";
 const row={sourceId:"tax",status:"Downloaded",sha256:"a".repeat(64),bytes:100,mime:"text/html",changed:true};
 const signed=records=>{const raw=Buffer.from(JSON.stringify({version:1,kind:"Unreviewed public evidence",retrievedOn:now,records}));return {payload:raw.toString("base64"),signature:sign("sha256",raw,{key:publisher.privateKey,dsaEncoding:"ieee-p1363"}).toString("base64")};};
 const args={index:signed([row]),publisherKey:publisher.publicKey,reviewerKey:reviewer.privateKey,catalog:{tax:{}},bundle:"ATLAS-PRIVATE-RULES-2026-11-30-v1",reviewedOn:now,expiresOn:"2026-12-30",from:now,through:"2026-12-30",now,confirmed:true};
 const result=prepareReview(args),bytes=Buffer.from(result.payload,"base64");
 assert.ok(verify("sha256",bytes,{key:reviewer.publicKey,dsaEncoding:"ieee-p1363"},Buffer.from(result.signature,"base64")));
 assert.equal(JSON.parse(bytes).indexHash,createHash("sha256").update(Buffer.from(args.index.payload,"base64")).digest("hex"));
 assert.throws(()=>prepareReview({...args,confirmed:false}));
 assert.throws(()=>prepareReview({...args,reviewerKey:publisher.privateKey}));
 assert.throws(()=>prepareReview({...args,index:signed([{...row,status:"Unavailable"}])}));
 assert.throws(()=>prepareReview({...args,index:{...args.index,signature:Buffer.alloc(64).toString("base64")}}));
 assert.throws(()=>prepareReview({...args,expiresOn:"2027-01-01"}));
});
