import {it,expect,vi} from "vitest";
import {emptyLedger,addEntries} from "./ledger";
import {generateRecoveryKey,recoverySnapshot,verifyRecoverySnapshot} from "./recovery";
import {openVault} from "./vault";
import {isNativeVault,nativeStore,nativeProfiles} from "./nativeStore";
it("creates a separately encrypted recovery snapshot and verifies without a write",async()=>{
 const l=addEntries(emptyLedger(),[{id:"00000000-0000-4000-8000-000000000001",kind:"Expense",method:"Cash",category:"Food",date:"2025-01-01",paise:100}]);
 const key=generateRecoveryKey();expect(key).toMatch(/^[0-9a-f]{64}$/);
 const raw=await recoverySnapshot(l,key);
 expect(raw).not.toContain("Food");expect(await verifyRecoverySnapshot(raw,key)).toBe(true);expect(await openVault(raw,key)).toEqual(l);
 await expect(verifyRecoverySnapshot(raw,"incorrect-password")).rejects.toThrow();
 await expect(recoverySnapshot(l,"bad")).rejects.toThrow();
},30000);
it("uses only opaque native bridge messages and fails closed when unavailable",async()=>{
 vi.stubGlobal("__ATLAS_NATIVE__",true);
 try{
 const postMessage=vi.fn().mockResolvedValueOnce(null).mockResolvedValueOnce(true).mockResolvedValueOnce(["default"]);
 vi.stubGlobal("webkit",{messageHandlers:{atlasVault:{postMessage}}});
 expect(isNativeVault()).toBe(true);const s=nativeStore("default");expect(await s.read()).toBeNull();
 await expect(s.replace(null,JSON.stringify({private:"plaintext"}))).rejects.toThrow();expect(postMessage).toHaveBeenCalledTimes(1);
 const raw=JSON.stringify({version:1,salt:"AAAAAAAAAAAAAAAAAAAAAA==",iv:"AAAAAAAAAAAAAAAA",ciphertext:"AAAAAAAAAAAAAAAAAAAAAA=="});
 await s.replace(null,raw);
 expect(postMessage).toHaveBeenCalledWith({op:"replace",profile:"default",expected:null,next:raw});
 expect(await nativeProfiles()).toEqual(["default"]);
 vi.stubGlobal("webkit",undefined);await expect(s.read()).rejects.toThrow();
 }finally{vi.unstubAllGlobals();}
});
