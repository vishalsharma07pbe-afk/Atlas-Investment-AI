import {it,expect} from "vitest";
import {emptyLedger,validate,addEntries} from "./ledger";
import {applyImport,resolveCapture} from "./ingestion";
import {approveNewSourceWallet} from "./sourceEvidence";
import {settleCommitment,commitmentProgress} from "./commitmentSettlement";
import {approveSettlementRule,revokeSettlementRule,subscriptionReviews} from "./recurringRules";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),signer="a".repeat(64),alias=id(20);
const row=(n:number,date:string,paise=1000)=>({id:id(n),date,kind:"Expense",method:"Bank",paise,category:"Subscriptions",source:"Sanitized statement",status:"Confirmed",confidence:"Reported",incomeCategory:null,sourceAlias:alias,transferAlias:null});
const packet=(entries:unknown[])=>({schema_version:5,currency:"INR",entries});
function baseline(){
 let l=approveNewSourceWallet(applyImport(emptyLedger(),packet([row(1,"2025-01-15")]),signer),alias);
 l=validate({...l,operations:{...l.operations,commitments:[{id:id(10),kind:"Subscription",paise:1000,nextOn:"2025-01-15",repeat:"Monthly"}]}});
 l=settleCommitment(l,id(10),"2025-01-15",id(1),1000);
 return approveSettlementRule(l,l.operations.settlements![0].id);
}
it("learns only an explicit approved signed recurrence and matches future exact unique activity once",()=>{
 const l=baseline(),p=packet([row(2,"2025-02-15")]),next=applyImport(l,p,signer);
 expect(next.operations.settlements).toHaveLength(2);expect(commitmentProgress(next,"2025-02-15")[0].dueOn).toBe("2025-03-15");
 expect(applyImport(next,p,signer)).toEqual(next);
 expect(applyImport(revokeSettlementRule(l,id(10)),p,signer).operations.settlements).toHaveLength(1);
 expect(applyImport(l,packet([row(2,"2025-02-15"),row(3,"2025-02-15")]),signer).operations.settlements).toHaveLength(1);
 const changed=applyImport(l,packet([row(2,"2025-02-15",1300)]),signer);
 expect(subscriptionReviews(changed,"2025-02-15")[0]).toMatchObject({expected:1000,observed:1300,difference:300});
 expect(changed.operations.settlements).toHaveLength(1);
});
it("never learns unsigned or manual movements",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-15",kind:"Expense",method:"Bank",paise:1000,category:"Subscriptions"}]);
 l=validate({...l,operations:{...l.operations,commitments:[{id:id(10),kind:"Subscription",paise:1000,nextOn:"2025-01-15",repeat:"Monthly"}]}});
 l=settleCommitment(l,id(10),"2025-01-15",id(1),1000);expect(()=>approveSettlementRule(l,l.operations.settlements![0].id)).toThrow();
});
it("reconciles later exact occurrences without erasing older arrears, even in one batch",()=>{
 const l=baseline(),p=packet([row(2,"2025-03-15"),row(3,"2025-04-15")]),next=applyImport(l,p,signer);
 expect(next.operations.settlements?.map(s=>s.dueOn)).toEqual(["2025-01-15","2025-03-15","2025-04-15"]);
 expect(commitmentProgress(next,"2025-04-16")[0]).toMatchObject({dueOn:"2025-02-15",remaining:1000});
 expect(applyImport(next,p,signer)).toEqual(next);
 const completed=applyImport(next,packet([row(4,"2025-02-15")]),signer);
 expect(commitmentProgress(completed,"2025-04-16")[0].dueOn).toBe("2025-05-15");
});
it("does not treat a user-confirmed signed pending observation as exporter-confirmed recurrence",()=>{
 const l=baseline(),p=packet([{...row(2,"2025-02-15"),status:"Pending"}]);
 const next=applyImport(l,p,signer);
 const manual=resolveCapture(next,id(2),"Confirmed");
 expect(manual.operations.settlements).toHaveLength(1);
 const finalized=applyImport(manual,packet([row(2,"2025-02-15")]),signer);
 expect(finalized.operations.settlements).toHaveLength(2);
 expect(finalized.entries).toEqual(manual.entries);
});
