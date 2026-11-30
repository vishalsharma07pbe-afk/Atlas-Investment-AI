import {it,expect} from "vitest";
import {emptyLedger,addEntries} from "./ledger";
import {startAutoSave,resumeAutoSave,profileStorageKey,type EncryptedStore} from "./localVault";
const pass="old sufficiently long phrase",nextPass="new sufficiently long phrase";
function memory(){let value:string|null=null;const store:EncryptedStore={read:async()=>value,replace:async(expected,next)=>{if(value!==expected)throw Error("conflict");value=next;}};return store;}
const l=addEntries(emptyLedger(),[{id:"00000000-0000-4000-8000-000000000001",date:"2025-01-01",kind:"Expense",method:"Bank",paise:100,category:"Food"}]);
it("rotates a saved vault with reauthentication, restores validated backups, and closes sessions",async()=>{
 const store=memory(),s=await startAutoSave(pass,store);
 await s.save(l);const backup=await s.snapshot();
 await expect(s.rotate("wrong sufficiently long",nextPass)).rejects.toThrow();
 expect(await s.snapshot()).toBe(backup);
 await s.rotate(pass,nextPass);
 await expect(resumeAutoSave(pass,store)).rejects.toThrow();
 expect((await resumeAutoSave(nextPass,store)).ledger).toEqual(l);
 await s.save(emptyLedger());const before=await s.snapshot();
 await expect(s.restore(backup,"wrong sufficiently long",nextPass)).rejects.toThrow();
 expect(await s.snapshot()).toBe(before);
 expect(await s.restore(backup,pass,nextPass)).toEqual(l);
 expect((await resumeAutoSave(nextPass,store)).ledger).toEqual(l);
 s.close();await expect(s.save(emptyLedger())).rejects.toThrow("closed");
},30000);
it("preserves prior profile and rejects conflicts without overwriting",async()=>{
 const a=memory(),b=memory(),s=await startAutoSave(pass,a),t=await startAutoSave(nextPass,b);
 await s.save(l);await t.save(emptyLedger());const bBefore=await t.snapshot();
 const peer=await resumeAutoSave(pass,a);await peer.session.save(emptyLedger());
 await expect(s.rotate(pass,nextPass)).rejects.toThrow();
 expect(await t.snapshot()).toBe(bBefore);
 expect(profileStorageKey("default")).toBe("encrypted");
 expect(profileStorageKey("00000000-0000-4000-8000-000000000001")).toBe("profile:00000000-0000-4000-8000-000000000001");
 expect(()=>profileStorageKey("private identity")).toThrow();
},30000);