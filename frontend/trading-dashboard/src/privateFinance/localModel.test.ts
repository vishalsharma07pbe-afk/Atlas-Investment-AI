import {expect,it} from "vitest";
import {checkedRoute} from "./localModel";
it("accepts only read-only typed routes and rejects arbitrary model tools",()=>{
 expect(checkedRoute({tool:"spending",month:"2025-01",category:"Food"},"2025-01-15")).toEqual({tool:"spending",month:"2025-01",category:"Food"});
 for(const x of [{tool:"execute",month:"2025-01",category:null},{tool:"wealth",month:"2025-01",category:"Food"},{tool:"income",month:"2025-02",category:null},{tool:"income",month:"2025-01",category:null,url:"private"}])expect(()=>checkedRoute(x,"2025-01-15")).toThrow();
});
