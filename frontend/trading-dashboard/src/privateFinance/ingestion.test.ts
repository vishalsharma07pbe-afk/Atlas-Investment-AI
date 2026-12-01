import {describe,it,expect} from "vitest";
import {createInboxKey,setInboxImportConsent} from "./encryptedInbox";
import {activeEntries,emptyLedger,importSanitized,summarize,undoDuplicate,validate} from "./ledger";
import {coverage,parseSanitizedCsv,pendingDuplicateCandidates,resolveCapture,resolvePendingDuplicate,confirmMerchantExpense,classifyPendingExpense,autoRecordMerchantExpenses} from "./ingestion";
const row={id:"00000000-0000-4000-8000-000000000001",date:"2025-01-01",paise:15000,kind:"Expense",method:"UPI",category:"Food",source:"Sanitized statement",status:"Pending",confidence:"Reported"};
const packet=(entries:unknown[])=>({schema_version:2,currency:"INR",entries});
describe("strict sanitized source ingestion",()=>{
 it("does not post pending or failed payments and preserves exact replay",()=>{
  let l=importSanitized(emptyLedger(),packet([row,row]));
  expect(l.entries).toEqual([]);expect(l.captures).toHaveLength(1);
  expect(coverage(l)[0].pending).toBe(1);
  l=resolveCapture(l,row.id,"Confirmed");expect(summarize(l,"2025-01").expenses).toBe(15000);
  expect(l.captures[0].confidence).toBe("User confirmed");
  expect(importSanitized(l,packet([{...row,status:"Confirmed"}])).entries).toHaveLength(1);
  const failed=resolveCapture(importSanitized(emptyLedger(),packet([row])),row.id,"Failed");
  expect(summarize(failed,"2025-01").expenses).toBe(0);
  expect(()=>importSanitized(failed,packet([{...row,status:"Confirmed"}]))).toThrow();
 });
 it("rejects changed amounts, raw identifiers, and unrelated source data atomically",()=>{
  const l=importSanitized(emptyLedger(),packet([row]));
  for(const bad of [{...row,paise:15001},{...row,receiver:"private"},{...row,source:"someone@example.com"},{...row,status:"unknown"}])expect(()=>importSanitized(l,packet([bad]))).toThrow();
  expect(l.captures).toHaveLength(1);expect(l.entries).toEqual([]);
  expect(()=>validate({...l,captures:[{...l.captures[0],status:"Confirmed"}]})).toThrow();
 });
 it("accepts only the explicit sanitized CSV format",()=>{
  const header="id,date,paise,kind,method,category,source,status,confidence";
  const csv=header+"\n"+Object.values({...row,status:"Confirmed"}).join(",");
  const l=importSanitized(emptyLedger(),parseSanitizedCsv(csv));
  expect(l.entries).toHaveLength(1);expect(coverage(l)[0].confirmed).toBe(1);
  expect(()=>parseSanitizedCsv("account,amount\n12345,2000")).toThrow();
  expect(()=>parseSanitizedCsv(csv.replace("15000","=15000"))).toThrow();
 });
});

it("retains separate SMS evidence and resolves a confirmed duplicate without double booking",()=>{
 const email={...row,kind:"Unclassified debit",category:"Review",source:"Sanitized payment notice"};
 const sms={...email,id:"00000000-0000-4000-8000-000000000002",source:"Sanitized SMS notice"};
 let l=importSanitized(emptyLedger(),packet([email,sms]));
 expect(pendingDuplicateCandidates(l).size).toBe(0);
 l=resolveCapture(l,email.id,"Confirmed");
 expect(pendingDuplicateCandidates(l).get(sms.id)).toEqual([{id:email.id,source:email.source}]);
 l=resolvePendingDuplicate(l,sms.id,email.id);
 expect(l.captures).toHaveLength(2);
 expect(activeEntries(l)).toHaveLength(1);
 expect(l.operations.matches[0]).toMatchObject({kind:"Duplicate",leftId:email.id,rightId:sms.id});
 expect(importSanitized(l,packet([email,sms]))).toEqual(l);
 expect(activeEntries(undoDuplicate(l,l.operations.matches[0].id))).toHaveLength(2);
 const separate=importSanitized(resolveCapture(importSanitized(emptyLedger(),packet([email])),email.id,"Confirmed"),packet([{...sms,paise:sms.paise+1}]));
 expect(pendingDuplicateCandidates(separate).size).toBe(0);
 expect(()=>resolvePendingDuplicate(separate,sms.id,email.id)).toThrow();
});

it("keeps a merchant hint separate from the ledger until explicit expense approval",()=>{
 const hint={...row,kind:"Unclassified debit",source:"Sanitized payment notice",category:"Shopping"};
 const pending=importSanitized(emptyLedger(),packet([hint]));
 expect(pending.entries).toEqual([]);
 expect(pending.captures[0]).toMatchObject({merchantCategory:"Shopping",event:{category:"Review"}});
 const ordinary=resolveCapture(pending,row.id,"Confirmed");
 expect(activeEntries(ordinary)[0]).toMatchObject({kind:"Unclassified debit",category:"Review"});
 const confirmed=confirmMerchantExpense(pending,row.id);
 expect(activeEntries(confirmed)[0]).toMatchObject({kind:"Expense",category:"Shopping"});
 expect(importSanitized(confirmed,packet([hint]))).toEqual(confirmed);
 for(const bad of [{...hint,category:"A private name"},{...hint,category:"Health"},{...hint,status:"Confirmed"},{...hint,source:"Sanitized statement"}])expect(()=>importSanitized(emptyLedger(),packet([bad]))).toThrow();
 expect(()=>importSanitized(pending,packet([{...hint,category:"Food"}]))).toThrow();
});

it("records opted-in recognized email payments once, as reported, and holds nearby collisions",async()=>{
 const key=await createInboxKey();
 const enabled=validate({...setInboxImportConsent(emptyLedger(),true,key),operations:{...setInboxImportConsent(emptyLedger(),true,key).operations,autoMerchantExpenses:true}});
 const hint={...row,kind:"Unclassified debit",source:"Sanitized payment notice",category:"Food"};
 const unknown={...hint,id:"00000000-0000-4000-8000-000000000002",category:"Review",paise:20000};
 const pending=importSanitized(enabled,packet([hint,unknown]));
 const ids=new Set([hint.id,unknown.id]);
 const posted=autoRecordMerchantExpenses(pending,ids);
 expect(activeEntries(posted)).toHaveLength(1);
 expect(activeEntries(posted)[0]).toMatchObject({kind:"Expense",category:"Food"});
 expect(posted.captures.find(c=>c.event.id===hint.id)).toMatchObject({status:"Confirmed",confidence:"Reported"});
 expect(posted.captures.find(c=>c.event.id===unknown.id)?.status).toBe("Pending");
 expect(autoRecordMerchantExpenses(importSanitized(posted,packet([hint,unknown])),ids)).toEqual(posted);
 const classified=classifyPendingExpense(posted,unknown.id,"Shopping");
 expect(summarize(classified,"2025-01").expenses).toBe(35000);
 const duplicate={...hint,id:unknown.id,source:"Sanitized SMS notice"};
 const collision=importSanitized(enabled,packet([hint,duplicate]));
 expect(autoRecordMerchantExpenses(collision,ids).entries).toEqual([]);
 const off=importSanitized(setInboxImportConsent(emptyLedger(),true,key),packet([hint]));
 expect(autoRecordMerchantExpenses(off,ids)).toEqual(off);
 const unrelated=importSanitized(enabled,packet([hint]));
 expect(autoRecordMerchantExpenses(unrelated,new Set())).toEqual(unrelated);
});
