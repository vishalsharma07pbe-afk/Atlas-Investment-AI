import {describe,it,expect} from "vitest";
import {activeEntries,addEntries,correct,voidedEntries,restoreVoidedEntry,undoDuplicate,resolveMatch,setExpenseSplit,importSanitized,emptyLedger,postings,summarize,toPaise,validate,type Entry} from "./ledger";
const date="2025-01-01";
function e(n:number,kind:Entry["kind"],paise:number,method:Entry["method"]="Cash",category:Entry["category"]="Review"):Entry{return {id:"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),date,kind,paise,method,category};}
describe("private ledger",()=>{
 it("rejects identities, malformed amounts and duplicate conflicts",()=>{
  const r=e(1,"Expense",100);
  expect(()=>addEntries(emptyLedger(),[{...r,receiver:"private"}])).toThrow();
  expect(()=>addEntries(emptyLedger(),[{...r,paise:0.1}])).toThrow();
  expect(()=>addEntries(emptyLedger(),[{...r,date:"2025-02-30"}])).toThrow();
  const l=addEntries(emptyLedger(),[r,r]);expect(l.entries.length).toBe(1);
  expect(()=>addEntries(l,[{...r,paise:200}])).toThrow();
  expect(toPaise("12.03")).toBe(1203);expect(()=>toPaise("1.001")).toThrow();
 });
 it("balances transfers, income, refunds and expenses without double counting",()=>{
  const rows=[e(1,"Opening online",100000),e(2,"Cash withdrawal",50000),e(3,"Expense",15000,"Cash","Food"),e(4,"Refund",2000,"Cash","Food"),e(5,"Income",50000,"Bank"),e(6,"Investment",20000,"Bank")];
  rows.forEach(r=>expect(postings(r).reduce((sum,p)=>sum+p[1],0)).toBe(0));
  const l=validate({...addEntries(emptyLedger(),rows),budgets:[{month:"2025-01",category:"Food",paise:12000}]});
  const s=summarize(l,"2025-01");
  expect(s.balances).toEqual({cash:37000,online:80000,card:0});expect(s.expenses).toBe(13000);expect(s.income).toBe(50000);expect(s.invested).toBe(20000);expect(s.budgets[0].status).toBe("Over limit");
 });
 it("requires a versioned INR sanitized envelope and rejects raw source data",()=>{
  const row=e(1,"Expense",100);
  expect(importSanitized(emptyLedger(),{schema_version:1,currency:"INR",entries:[row]}).entries).toEqual([row]);
  for(const input of [[row],{schema_version:2,currency:"INR",entries:[row]},{schema_version:1,currency:"USD",entries:[row]},{schema_version:1,currency:"INR",entries:[row],email:"private"},{schema_version:1,currency:"INR",entries:[{...row,account_number:"private"}]}])expect(()=>importSanitized(emptyLedger(),input)).toThrow();
 });
 it("separates card charges from repayment and keeps imported records immutable",()=>{
  const rows=[e(1,"Opening online",100000),e(2,"Expense",20000,"Credit card","Review"),e(3,"Credit card payment",20000,"Bank")];
  let l=addEntries(emptyLedger(),rows);
  expect(summarize(l,"2025-01").balances).toEqual({cash:0,online:80000,card:0});
  expect(summarize(l,"2025-01").expenses).toBe(20000);
  l=correct(l,{id:e(4,"Income",1).id,entryId:rows[1].id,date,action:"Category",category:"Food"});
  expect(activeEntries(l)[1].category).toBe("Food");
  expect(addEntries(l,rows).entries.length).toBe(3);
  expect(l.entries[1].category).toBe("Review");
  l=correct(l,{id:e(5,"Income",1).id,entryId:rows[1].id,date,action:"Void",category:null});
  expect(summarize(l,"2025-01").expenses).toBe(0);
  expect(l.entries.length).toBe(3);
  expect(()=>correct(l,{id:e(6,"Income",1).id,entryId:rows[1].id,date,action:"Category",category:"Food"})).toThrow();
 });
});

it("restores voided records without erasing history, and prevents duplicate resurrection on replay",()=>{
 const rows=[e(1,"Expense",1000,"Cash","Food"),e(2,"Expense",1000,"Cash","Food")];
 const base=addEntries(emptyLedger(),rows);
 const removed=correct(base,{id:e(3,"Income",1).id,entryId:rows[0].id,date,action:"Void",category:null});
 expect(voidedEntries(removed)).toEqual([rows[0]]);
 expect(addEntries(removed,rows)).toEqual(removed);
 const restored=restoreVoidedEntry(removed,rows[0].id);
 expect(restored.entries).toEqual(rows);
 expect(restored.corrections.map(c=>c.action)).toEqual(["Void","Restore void"]);
 expect(summarize(restored,"2025-01")).toEqual(summarize(base,"2025-01"));
 expect(()=>restoreVoidedEntry(restored,rows[0].id)).toThrow();
 const duplicate=resolveMatch(base,{id:e(4,"Income",1).id,leftId:rows[0].id,rightId:rows[1].id,kind:"Duplicate"});
 expect(()=>restoreVoidedEntry(duplicate,rows[1].id)).toThrow();
 const undone=undoDuplicate(duplicate,e(4,"Income",1).id);
 expect(undone.operations.matches[0].kind).toBe("Different payments");
 expect(summarize(undone,"2025-01").expenses).toBe(2000);
 expect(validate(undone)).toEqual(undone);
});
it("rejects restoration when a new opening would conflict",()=>{
 const base=addEntries(emptyLedger(),[e(1,"Opening cash",1000)]);
 const removed=correct(base,{id:e(2,"Income",1).id,entryId:e(1,"Income",1).id,date,action:"Void",category:null});
 const replacement=addEntries(removed,[e(3,"Opening cash",2000)]);
 expect(()=>restoreVoidedEntry(replacement,e(1,"Income",1).id)).toThrow();
});
it("checks posting conservation and replay across generated valid amounts and reconciliations",()=>{
 // Reproducible generated cases, including one-paise parts and upper bounds.
 let seed=1949;
 for(let i=0;i<64;i++){
  seed=(Math.imul(seed,1664525)+1013904223)>>>0;
  const principal=2+seed%1000000,fee=1+seed%100,part=1+seed%(principal-1);
  const rows=[e(1,"Opening online",10000000),e(2,"Expense",principal,"Cash","Food"),e(3,"Refund",part,"Cash","Food"),e(4,"Unclassified debit",principal+fee,"Bank"),e(5,"Unclassified credit",principal,"Bank"),e(6,"Expense",principal,"Credit card","Food"),e(7,"Credit card payment",principal,"Bank")];
  let l=addEntries(emptyLedger(),rows);
  l=setExpenseSplit(l,rows[1].id,[{category:"Food",paise:part},{category:"Groceries",paise:principal-part}]);
  l=resolveMatch(l,{id:e(8,"Income",1).id,leftId:rows[1].id,rightId:rows[2].id,kind:"Refund",allocation:[{category:"Food",paise:part}]});
  l=resolveMatch(l,{id:e(9,"Income",1).id,leftId:rows[3].id,rightId:rows[4].id,kind:"Transfer with fee"});
  expect(activeEntries(l).every(r=>postings(r).every(([,p])=>Number.isSafeInteger(p))&&postings(r).reduce((n,[,p])=>n+p,0)===0)).toBe(true);
  const s=summarize(l,"2025-01");
  expect(s.expenses).toBe(2*principal-part+fee);
  expect(s.income).toBe(0);expect(s.moneyInTransit).toBe(0);expect(s.balances.card).toBe(0);
  expect(addEntries(l,rows)).toEqual(l);
 }
});

it("reverses a duplicate card settlement without silently classifying the restored credit",()=>{
 const rows=[e(1,"Opening online",10000,"Bank"),e(2,"Expense",4000,"Credit card","Food"),e(3,"Credit card payment",4000,"Bank"),e(4,"Unclassified credit",4000,"Credit card")];
 const l=addEntries(emptyLedger(),rows),matchId=e(5,"Income",1).id;
 const duplicate=resolveMatch(l,{id:matchId,leftId:rows[2].id,rightId:rows[3].id,kind:"Card settlement duplicate"});
 expect(summarize(duplicate,"2025-01").balances.card).toBe(0);
 const restored=undoDuplicate(duplicate,matchId);
 expect(restored.operations.matches[0].kind).toBe("Rejected card duplicate");
 expect(summarize(restored,"2025-01")).toMatchObject({expenses:4000,income:0,unclassifiedCount:1,balances:{card:4000}});
 expect(restored.corrections.map(c=>c.action)).toEqual(["Void","Restore void"]);
 expect(addEntries(restored,rows)).toEqual(restored);
 expect(validate(restored)).toEqual(restored);
 expect(()=>undoDuplicate(restored,matchId)).toThrow();
});
