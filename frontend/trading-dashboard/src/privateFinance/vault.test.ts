import {describe,it,expect} from "vitest";
import {seal,openVault} from "./vault";
import {emptyLedger} from "./ledger";
describe("encrypted local vault",()=>{
 it("round trips with randomized ciphertext and rejects wrong passwords and tampering",async()=>{
  const p="correct horse battery staple",data=emptyLedger(),a=await seal(data,p),b=await seal(data,p);
  expect(a).not.toBe(b);expect(a).not.toContain("entries");expect(await openVault(a,p)).toEqual(data);
  await expect(openVault(a,"wrong password here")).rejects.toThrow();
  const damaged=JSON.parse(a);damaged.ciphertext=(damaged.ciphertext[0]==="A"?"B":"A")+damaged.ciphertext.slice(1);
  await expect(openVault(JSON.stringify(damaged),p)).rejects.toThrow();
 },15000);
});
