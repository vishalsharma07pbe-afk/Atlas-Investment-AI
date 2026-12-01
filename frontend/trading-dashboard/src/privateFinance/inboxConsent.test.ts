import {expect,it} from "vitest";
import {emptyLedger,validate} from "./ledger";
import {createInboxKey,setInboxImportConsent} from "./encryptedInbox";
it("requires explicit consent and a recipient, preserves consent in the validated encrypted-ledger shape",async()=>{
 const empty=emptyLedger();expect(()=>setInboxImportConsent(empty,true)).toThrow();
 expect(()=>validate({...empty,operations:{...empty.operations,inboxImportEnabled:true}})).toThrow();
 const key=await createInboxKey(),enabled=setInboxImportConsent(empty,true,key);
 expect(validate(JSON.parse(JSON.stringify(enabled))).operations.inboxImportEnabled).toBe(true);
 const paused=setInboxImportConsent(enabled,false);expect(paused.operations.inboxImportEnabled).toBe(false);
 expect(paused.operations.inboxKey).toEqual(key);
 expect(()=>setInboxImportConsent(enabled,true,key)).toThrow();
});
