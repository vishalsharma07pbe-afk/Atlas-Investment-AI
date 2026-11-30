import {it,expect} from "vitest";
import {emptyLedger,validate} from "./ledger";
import {sourceKeys,sources,taxPeriods} from "./knowledge";
import {evidenceGate,retainEvidence} from "./knowledgeGate";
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