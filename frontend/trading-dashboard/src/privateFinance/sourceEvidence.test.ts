import {it,expect} from "vitest";
import {emptyLedger,importSanitized,summarize,validate} from "./ledger";
import {approveSource,approveNewSourceWallet,revokeSource,undoSourceMatch,sourceReview} from "./sourceEvidence";
import {walletBalances} from "./wallets";
import {undoPartialTransfer} from "./partialTransfers";
import {resolveCapture,parseSanitizedCsv,applyImport} from "./ingestion";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const a=id(11),b=id(12),t=id(13),wa=id(21),wb=id(22);
const row=(n:number,kind:"Expense"|"Income",sourceAlias:string,transferAlias:string|null=t)=>({id:id(n),date:"2025-01-01",paise:100000,kind,method:"UPI",category:"Review",source:"Sanitized statement",status:"Confirmed",confidence:"Reported",incomeCategory:null,sourceAlias,transferAlias});
const packet=(entries:unknown[])=>({schema_version:4,currency:"INR",entries});
function setup(){const l=emptyLedger();return validate({...l,walletState:{...l.walletState,wallets:[{id:wa,account:"online"},{id:wb,account:"online"}]}});}
it("requires both source approvals and explicit correlation; preserves original records and replay",()=>{
 const payload=packet([row(1,"Expense",a),row(2,"Income",b)]);
 const base=importSanitized(setup(),payload);
 expect(summarize(base,"2025-01")).toMatchObject({income:100000,expenses:100000});
 const one=approveSource(base,a,wa);expect(one.operations.matches).toHaveLength(0);
 const both=approveSource(one,b,wb);
 expect(both.operations.matches[0]).toMatchObject({kind:"Self transfer",origin:"Approved source evidence"});
 expect(both.entries).toEqual(base.entries);
 expect(summarize(both,"2025-01")).toMatchObject({income:0,expenses:0,moneyInTransit:0});
 expect(walletBalances(both).wallets.map(w=>w.paise)).toEqual([-100000,100000]);
 expect(importSanitized(both,payload)).toEqual(both);
 expect(validate(both)).toEqual(both);
 expect(()=>importSanitized(both,packet([row(3,"Income",b)]))).toThrow();
 const undone=undoSourceMatch(both,both.operations.matches[0].id);
 expect(importSanitized(undone,payload).operations.matches[0].kind).toBe("Separate movements");
 expect(summarize(undone,"2025-01")).toMatchObject({income:100000,expenses:100000});
});
it("does not pair equal amounts without correlation, handles pending completion and revocation",()=>{
 const payload=packet([row(1,"Expense",a,null),row(2,"Income",b,null)]);
 const l=approveSource(approveSource(importSanitized(setup(),payload),a,wa),b,wb);
 expect(l.operations.matches).toHaveLength(0);
 const debit=row(3,"Expense",a),credit={...row(4,"Income",b),status:"Pending"};
 const pending=importSanitized(l,packet([debit,credit]));
 expect(pending.operations.matches).toHaveLength(0);
 expect(resolveCapture(pending,id(4),"Confirmed").operations.matches).toHaveLength(1);
 expect(resolveCapture(revokeSource(pending,b),id(4),"Confirmed").operations.matches).toHaveLength(0);
 expect(()=>importSanitized(l,packet([{...row(1,"Expense",a,null),sourceAlias:b}]))).toThrow();
});
it("rejects invalid aliases and preserves strict v4 CSV and legacy import boundaries",()=>{
 const r=row(1,"Expense",a);
 for(const bad of [{...r,sourceAlias:"account 123"},{...r,sourceAlias:null},{...r,transferAlias:a},{...r,receiver:"private"},{...r,method:"Credit card UPI"},{...r,category:"Food"}])expect(()=>importSanitized(setup(),packet([bad]))).toThrow();
 const header="id,date,paise,kind,method,category,source,status,confidence,incomeCategory,sourceAlias,transferAlias";
 expect(importSanitized(setup(),parseSanitizedCsv(header+"\n"+Object.values(r).map(v=>v??"").join(","))).captures[0].evidence).toEqual({sourceAlias:a,transferAlias:t});
 expect(()=>importSanitized(setup(),{...packet([r]),schema_version:3})).toThrow();
});

it("pauses automation for an approved alias that begins reporting conflicting funding types",()=>{
 const base=importSanitized(setup(),packet([row(1,"Expense",a,null),row(2,"Income",b,null)]));
 const l=approveSource(approveSource(base,a,wa),b,wb);
 const credit={...row(4,"Income",b),method:"UPI"};
 const debit=row(3,"Expense",a);
 const conflicting={...row(5,"Expense",a,null),method:"Credit card"};
 const next=importSanitized(l,packet([debit,credit,conflicting]));
 expect(next.operations.matches).toHaveLength(0);
 expect(next.walletState.assignments.some(x=>x.entryId===id(3))).toBe(false);
});

it("creates an anonymous wallet and approves its source in a single explicit action",()=>{
 const base=importSanitized(emptyLedger(),packet([row(1,"Expense",a),row(2,"Income",b)]));
 const one=approveNewSourceWallet(base,a);
 expect(one.walletState.wallets).toHaveLength(1);
 expect(one.walletState.sourceBindings).toHaveLength(1);
 expect(()=>approveNewSourceWallet(one,a)).toThrow();
 const both=approveNewSourceWallet(one,b);
 expect(both.walletState.wallets).toHaveLength(2);
 expect(both.operations.matches).toHaveLength(1);
 expect(summarize(both,"2025-01")).toMatchObject({income:0,expenses:0});
 expect(walletBalances(both).wallets.map(w=>w.paise)).toEqual([-100000,100000]);
});

it("reconciles signed multi-receipt transfers without treating unsettled principal as spending",()=>{
 const signer="a".repeat(64);
 const debit={...row(1,"Expense",a),kind:"Unclassified debit",relation:"Split transfer"};
 const credit={...row(2,"Income",b),kind:"Unclassified credit",paise:40000,relation:"Split transfer"};
 const later={...row(3,"Income",b),kind:"Unclassified credit",paise:60000,relation:"Split transfer"};
 const payload=(entries:unknown[])=>({schema_version:6,currency:"INR",entries});
 const l=approveSource(approveSource(applyImport(setup(),payload([debit,credit]),signer),a,wa),b,wb);
 expect(l.operations.matches).toHaveLength(1);
 expect(summarize(l,"2025-01")).toMatchObject({income:0,expenses:0,moneyInTransit:60000});
 const complete=applyImport(l,payload([later]),signer);
 expect(complete.operations.matches).toHaveLength(2);
 expect(summarize(complete,"2025-01").moneyInTransit).toBe(0);
 expect(applyImport(complete,payload([later]),signer)).toEqual(complete);
 const undone=undoPartialTransfer(complete,complete.operations.matches[1].id);
 expect(applyImport(undone,payload([later]),signer)).toEqual(undone);
 expect(()=>applyImport(complete,payload([{...later,id:id(4)}]),signer)).toThrow();
 const unsigned=approveSource(approveSource(applyImport(setup(),payload([debit,credit])),a,wa),b,wb);
 expect(unsigned.operations.matches).toHaveLength(0);
});

it("failed split legs do not consume principal when an authenticated retry succeeds",()=>{
 const signer="a".repeat(64),p=(entries:unknown[])=>({schema_version:6,currency:"INR",entries});
 const debit={...row(1,"Expense",a),kind:"Unclassified debit",relation:"Split transfer"};
 const credit={...row(2,"Income",b),kind:"Unclassified credit",paise:40000,relation:"Split transfer"};
 const failed={...row(3,"Income",b),kind:"Unclassified credit",paise:60000,status:"Failed",relation:"Split transfer"};
 const retry={...failed,id:id(4),status:"Confirmed"};
 const l=approveSource(approveSource(applyImport(setup(),p([debit,credit,failed]),signer),a,wa),b,wb);
 expect(summarize(l,"2025-01").moneyInTransit).toBe(60000);
 const next=applyImport(l,p([retry]),signer);
 expect(next.operations.matches).toHaveLength(2);
 expect(summarize(next,"2025-01")).toMatchObject({income:0,expenses:0,moneyInTransit:0});
 expect(next.entries.some(e=>e.id===failed.id)).toBe(false);
});

it("reconciles a signed three-source duplicate cluster against one approved wallet and keeps the original root on later arrivals",()=>{
 const signer="a".repeat(64),c=id(15),p=(entries:unknown[])=>({schema_version:6,currency:"INR",entries});
 const first={...row(2,"Expense",a),kind:"Unclassified debit",relation:"Duplicate observation"};
 const second={...row(3,"Expense",b),kind:"Unclassified debit",source:"Sanitized receipt",relation:"Duplicate observation"};
 const third={...row(1,"Expense",c),kind:"Unclassified debit",source:"Sanitized payment notice",relation:"Duplicate observation"};
 let l=approveSource(approveSource(applyImport(setup(),p([first,second]),signer),a,wa),b,wa);
 expect(l.operations.matches).toHaveLength(1);expect(l.operations.matches[0].leftId).toBe(id(2));
 l=approveSource(applyImport(l,p([third]),signer),c,wa);
 expect(l.operations.matches).toHaveLength(2);expect(l.operations.matches.every(m=>m.leftId===id(2))).toBe(true);
 expect(walletBalances(l).wallets.find(w=>w.id===wa)?.paise).toBe(-100000);
 expect(applyImport(l,p([third]),signer)).toEqual(l);
 const undone=undoSourceMatch(l,l.operations.matches[1].id);
 expect(applyImport(undone,p([third]),signer)).toEqual(undone);
 expect(()=>applyImport(l,p([{...third,id:id(9),sourceAlias:id(16),source:"Sanitized manual export",paise:200000}]),signer)).toThrow();
});

it("pins the owner-approved exporter and pauses legacy and conflicting provenance",()=>{
 const signer="a".repeat(64);
 const p=packet([row(1,"Expense",a,null)]);
 let l=approveSource(applyImport(setup(),p,signer),a,wa);
 expect(l.walletState.sourceBindings?.[0]).toMatchObject({sourceAlias:a,walletId:wa,signer});
 expect(sourceReview(l)[0].provenance).toBe(true);
 const legacy=validate({...l,walletState:{...l.walletState,sourceBindings:[{sourceAlias:a,walletId:wa}]}});
 expect(sourceReview(legacy)[0].provenance).toBe(false);
 const next=applyImport(legacy,packet([row(2,"Expense",a,null)]),signer);
 expect(next.walletState.assignments.some(x=>x.entryId===id(2))).toBe(false);
 const renewed=approveSource(next,a,wa);
 expect(sourceReview(renewed)[0].provenance).toBe(true);
 expect(renewed.walletState.assignments.some(x=>x.entryId===id(2))).toBe(true);
 const conflict=applyImport(l,packet([row(3,"Expense",a,null)]),"b".repeat(64));
 expect(sourceReview(conflict)[0].provenance).toBe(false);
 expect(conflict.walletState.assignments.some(x=>x.entryId===id(3))).toBe(false);
});
