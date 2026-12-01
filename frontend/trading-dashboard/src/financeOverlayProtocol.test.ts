import {expect,it} from "vitest";
import {financeFrameOrigin,permittedFinanceParent,frameControl,frameEvent} from "./financeOverlayProtocol";
it("allows only the two standard local research ports on the same host",()=>{
 expect(financeFrameOrigin("http://localhost:5173")).toBe("http://localhost:5181");
 expect(financeFrameOrigin("http://127.0.0.1:8088")).toBe("http://127.0.0.1:5181");
 expect(financeFrameOrigin("http://localhost:1234")).toBeNull();
 expect(financeFrameOrigin("https://localhost:5173")).toBeNull();
 expect(permittedFinanceParent("http://localhost:5173","http://127.0.0.1:5181")).toBe(false);
 expect(permittedFinanceParent("https://example.com","http://localhost:5181")).toBe(false);
});
it("rejects data-bearing or unknown cross-origin messages",()=>{
 expect(frameControl({type:"atlas:finance:display",visible:true,theme:"dark"})).toEqual({type:"atlas:finance:display",visible:true,theme:"dark"});
 expect(frameControl({type:"atlas:finance:display",visible:true,theme:"dark",ledger:{}})).toBeNull();
 expect(frameEvent({type:"atlas:finance:ready",amount:123})).toBeNull();
 expect(frameEvent({type:"atlas:finance:minimize"})).toBe("minimize");
});
