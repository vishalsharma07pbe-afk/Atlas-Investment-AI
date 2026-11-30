import {describe,expect,it} from "vitest";
import {startAutoSave,resumeAutoSave,type EncryptedStore} from "./localVault";
import {addEntries,emptyLedger} from "./ledger";
const pass="a sufficiently long test phrase";
function memory(){
 let value:string|null=null;
 const store:EncryptedStore={read:async()=>value,replace:async(expected,next)=>{if(expected!==value)throw Error("conflict");value=next;}};
 return store;
}
describe("encrypted automatic local save",()=>{
 it("serializes edits, persists only ciphertext, reopens and rejects a competing writer",async()=>{
  const store=memory(),s=await startAutoSave(pass,store),empty=emptyLedger();
  const next=addEntries(empty,[{id:"00000000-0000-4000-8000-000000000001",date:"2025-01-01",kind:"Expense",method:"Cash",paise:12345,category:"Food"}]);
  await Promise.all([s.save(empty),s.save(next)]);
  expect(await store.read()).not.toContain("12345");expect(await store.read()).not.toContain("entries");
  const a=await resumeAutoSave(pass,store),b=await resumeAutoSave(pass,store);
  expect(a.ledger).toEqual(next);await a.session.save(empty);
  await expect(b.session.save(next)).rejects.toThrow("conflict");
  expect((await resumeAutoSave(pass,store)).ledger).toEqual(empty);
  await expect(resumeAutoSave("wrong password here",store)).rejects.toThrow();
  await expect(startAutoSave(pass,store)).rejects.toThrow();
 },15000);
});

it("erases only the currently owned encrypted session and prevents stale writes",async()=>{
 const store=memory(),s=await startAutoSave(pass,store);
 await s.save(emptyLedger());const other=await resumeAutoSave(pass,store);
 await s.erase();expect(await store.read()).toBeNull();
 await expect(s.save(emptyLedger())).rejects.toThrow("closed");
 await expect(other.session.save(emptyLedger())).rejects.toThrow("conflict");
 await expect(resumeAutoSave(pass,store)).rejects.toThrow("No saved vault");
},15000);
