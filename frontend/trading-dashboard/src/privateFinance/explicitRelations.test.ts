import {it,expect} from "vitest";
import {emptyLedger,importSanitized,summarize,validate} from "./ledger";
import {applyImport,resolveCapture} from "./ingestion";
import {approveSource,approveNewSourceWallet,undoSourceMatch} from "./sourceEvidence";
import {cardOverview} from "./wallets";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),signer="a".repeat(64);
const row=(n:number,kind:string,sourceAlias:string,relation:string,paise:number,method="Bank")=>({id:id(n),date:"2025-01-01",kind,method,paise,category:"Review",source:"Sanitized statement",status:"Confirmed",confidence:"Reported",incomeCategory:null,sourceAlias,transferAlias:id(99),relation});
const packet=(entries:unknown[])=>({schema_version:6,currency:"INR",entries});
it("automatically separates explicitly signed fees; unsigned reports cannot trigger new rules",()=>{
 const a=id(10),b=id(11),payload=packet([row(1,"Unclassified debit",a,"Fee transfer",100500),row(2,"Unclassified credit",b,"Fee transfer",100000)]);
 const unsigned=approveNewSourceWallet(approveNewSourceWallet(importSanitized(emptyLedger(),payload),a),b);
 expect(unsigned.operations.matches).toHaveLength(0);
 const next=approveNewSourceWallet(approveNewSourceWallet(applyImport(emptyLedger(),payload,signer),a),b);
 expect(next.operations.matches[0]).toMatchObject({kind:"Transfer with fee",origin:"Approved source evidence"});
 expect(summarize(next,"2025-01")).toMatchObject({expenses:500,income:0,moneyInTransit:0,unclassifiedCount:0});
 expect(validate(next)).toEqual(next);
 const undone=undoSourceMatch(next,next.operations.matches[0].id);
 expect(applyImport(undone,payload,signer).operations.matches[0].kind).toBe("Rejected source match");
 expect(summarize(undone,"2025-01").unclassifiedCount).toBe(2);
});
it("automatically recognizes a signed returned transfer on the same approved source",()=>{
 const a=id(10),payload=packet([row(1,"Unclassified debit",a,"Returned transfer",10000),row(2,"Unclassified credit",a,"Returned transfer",10000)]);
 const l=approveNewSourceWallet(applyImport(emptyLedger(),payload,signer),a);
 expect(l.operations.matches[0].kind).toBe("Transfer reversal");
 expect(summarize(l,"2025-01")).toMatchObject({expenses:0,income:0,unclassifiedCount:0,balances:{online:0}});
});
it("recognizes signed card repayment with separate approved bank and card sources",()=>{
 const a=id(10),b=id(11),payload=packet([row(1,"Unclassified debit",a,"Card repayment",10000),row(2,"Unclassified credit",b,"Card repayment",10000,"Credit card")]);
 const l=approveNewSourceWallet(approveNewSourceWallet(applyImport(emptyLedger(),payload,signer),a),b);
 expect(l.operations.matches[0].kind).toBe("Card settlement");
 expect(summarize(l,"2025-01")).toMatchObject({expenses:0,income:0,cardPaid:10000,balances:{online:-10000,card:10000}});
 expect(cardOverview(l,"2025-01-02")[0].paise).toBe(10000);
 expect(()=>applyImport(l,packet([row(3,"Unclassified credit",b,"Card repayment",10000,"Credit card")]),signer)).toThrow();
 expect(()=>importSanitized(emptyLedger(),packet([{...row(2,"Unclassified credit",b,"Card repayment",10000,"Credit card"),relation:null}]))).toThrow();
});

it("waits for exporter-confirmed final evidence before linking a locally confirmed signed credit",()=>{
 const a=id(10),b=id(11),debit=row(1,"Unclassified debit",a,"Fee transfer",100500),credit=row(2,"Unclassified credit",b,"Fee transfer",100000);
 const l=approveNewSourceWallet(approveNewSourceWallet(applyImport(emptyLedger(),packet([debit,{...credit,status:"Pending"}]),signer),a),b);
 const manual=resolveCapture(l,id(2),"Confirmed");
 expect(manual.operations.matches).toHaveLength(0);
 expect(manual.captures[1].confidence).toBe("User confirmed");
 const next=applyImport(manual,packet([credit]),signer);
 expect(next.captures[1].confidence).toBe("Reported");
 expect(next.entries).toEqual(manual.entries);
 expect(next.operations.matches[0].kind).toBe("Transfer with fee");
 expect(summarize(next,"2025-01")).toMatchObject({expenses:500,income:0,moneyInTransit:0});
 expect(applyImport(next,packet([credit]),signer)).toEqual(next);
});

it("deduplicates distinct signed observations only with explicit correlation and same approved wallet",()=>{
 const a=id(10),b=id(11),first=row(1,"Unclassified debit",a,"Duplicate observation",10000),second={...row(2,"Unclassified debit",b,"Duplicate observation",10000),source:"Sanitized payment notice"};
 const payload=packet([first,second]),base=approveNewSourceWallet(applyImport(emptyLedger(),payload,signer),a);
 const wallet=base.walletState.wallets[0].id;
 const next=approveSource(base,b,wallet);
 expect(next.operations.matches[0]).toMatchObject({kind:"Duplicate",origin:"Approved source evidence"});
 expect(summarize(next,"2025-01")).toMatchObject({unclassifiedCount:1,balances:{online:-10000}});
 expect(applyImport(next,payload,signer)).toEqual(next);
 const undone=undoSourceMatch(next,next.operations.matches[0].id);
 expect(undone.operations.matches[0].kind).toBe("Different payments");
 expect(summarize(undone,"2025-01").balances.online).toBe(-20000);
 expect(applyImport(undone,payload,signer)).toEqual(undone);
 const separate=approveNewSourceWallet(base,b);expect(separate.operations.matches).toHaveLength(0);
 const unsigned=approveNewSourceWallet(applyImport(emptyLedger(),payload),a);
 expect(approveSource(unsigned,b,unsigned.walletState.wallets[0].id).operations.matches).toHaveLength(0);
});
