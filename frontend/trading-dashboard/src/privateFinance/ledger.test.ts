import {describe,it,expect} from "vitest";
import {activeEntries,addEntries,correct,importSanitized,emptyLedger,postings,summarize,toPaise,validate,type Entry} from "./ledger";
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
