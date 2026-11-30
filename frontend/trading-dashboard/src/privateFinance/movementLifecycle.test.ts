import {it,expect} from "vitest";
import {activeEntries,addEntries,confirmMovementNature,emptyLedger,importSanitized,postings,resolveMatch,summarize,validate} from "./ledger";
import {integratedPlan} from "./integratedPlan";
import {transferCandidates} from "./operations";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const row=(n:number,kind:string,paise=10000,method="Bank",category="Review")=>({id:id(n),date:"2025-01-01",kind,paise,method,category});
it("posts unresolved movements without treating them as spending or income, then resolves or restores nature",()=>{
 const l=addEntries(emptyLedger(),[row(1,"Unclassified debit"),row(2,"Unclassified credit",20000),row(3,"Unclassified credit",1000,"Credit card")]);
 expect(summarize(l,"2025-01")).toMatchObject({income:0,expenses:0,unclassifiedDebit:10000,unclassifiedCredit:21000,unclassifiedCount:3,balances:{online:10000,card:1000}});
 expect(integratedPlan(l,"2025-01-02").unsettled).toBe(true);
 expect(activeEntries(l).every(e=>postings(e).reduce((s,[,p])=>s+p,0)===0)).toBe(true);
 const confirmed=confirmMovementNature(confirmMovementNature(confirmMovementNature(l,id(1)),id(2)),id(3));
 expect(confirmed.entries).toEqual(l.entries);
 expect(summarize(confirmed,"2025-01")).toMatchObject({income:20000,expenses:9000,unclassifiedCount:0});
 expect(summarize(confirmMovementNature(confirmed,id(1),false),"2025-01").unclassifiedDebit).toBe(10000);
 expect(validate(confirmed)).toEqual(confirmed);
});
it("reconciles an unknown debit and credit as a returned transfer without counting it as spending",()=>{
 const l=addEntries(emptyLedger(),[row(1,"Unclassified debit"),row(2,"Unclassified credit")]);
 expect(transferCandidates(l)).toHaveLength(1);
 const next=resolveMatch(l,{id:id(3),leftId:id(1),rightId:id(2),kind:"Transfer reversal"});
 expect(summarize(next,"2025-01")).toMatchObject({expenses:0,income:0,unclassifiedCount:0,moneyInTransit:0});
 expect(transferCandidates(next)).toHaveLength(0);
 expect(()=>confirmMovementNature(next,id(1))).toThrow();
});
it("reconciles partial reimbursements across methods and shares refund caps",()=>{
 const l=addEntries(emptyLedger(),[row(1,"Expense",10000,"Credit card","Food"),row(2,"Income",3000),row(3,"Unclassified credit",4000),row(4,"Refund",4000,"Credit card","Food")]);
 const a=resolveMatch(l,{id:id(5),leftId:id(1),rightId:id(2),kind:"Reimbursement"});
 const b=resolveMatch(a,{id:id(6),leftId:id(1),rightId:id(3),kind:"Reimbursement"});
 expect(summarize(b,"2025-01")).toMatchObject({income:0,expenses:-1000,spending:{Food:-1000},unclassifiedCount:0,balances:{online:7000,card:-6000}});
 expect(()=>resolveMatch(b,{id:id(7),leftId:id(1),rightId:id(4),kind:"Refund"})).toThrow();
 expect(validate(b)).toEqual(b);
});
it("supports strict sanitized unknown records without inventing nature",()=>{
 const payload={schema_version:2,currency:"INR",entries:[{...row(1,"Unclassified debit"),source:"Sanitized statement",status:"Confirmed",confidence:"Reported"}]};
 const l=importSanitized(emptyLedger(),payload);
 expect(summarize(l,"2025-01").expenses).toBe(0);
 expect(importSanitized(l,payload)).toEqual(l);
 expect(()=>addEntries(l,[row(2,"Unclassified debit",100,"Bank","Food")])).toThrow();
});