import {describe,it,expect} from "vitest";
import {mergeSource,sourceDigest} from "./sourceRefresh";
import {emptyLedger,summarize} from "./ledger";
const row={id:"00000000-0000-4000-8000-000000000001",date:"2025-01-01",paise:500,kind:"Expense",method:"UPI",category:"Food",source:"Sanitized payment notice",status:"Pending",confidence:"Reported"};
const packet=(r:unknown)=>JSON.stringify({schema_version:2,currency:"INR",entries:[r]});
describe("automatic sanitized source merge",()=>{
 it("does not replay or post pending payments, and posts completion once",()=>{
  const l=mergeSource(emptyLedger(),packet(row),"json").ledger;
  expect(summarize(l,"2025-01").expenses).toBe(0);
  expect(mergeSource(l,packet(row),"json").changed).toBe(false);
  const next=mergeSource(l,packet({...row,status:"Confirmed"}),"json");
  expect(next.changed).toBe(true);expect(summarize(next.ledger,"2025-01").expenses).toBe(500);
  expect(mergeSource(next.ledger,packet(row),"json").changed).toBe(false);
  expect(()=>mergeSource(next.ledger,packet({...row,sender:"private"}),"json")).toThrow();
 });
});

it("distinguishes different same-length snapshots by content",async()=>{
 expect(await sourceDigest("abc")).toBe(await sourceDigest("abc"));
 expect(await sourceDigest("abc")).not.toBe(await sourceDigest("abd"));
});
