import {describe,it,expect} from "vitest";
import {emptyLedger,importSanitized,summarize,validate} from "./ledger";
import {coverage,parseSanitizedCsv,resolveCapture} from "./ingestion";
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
