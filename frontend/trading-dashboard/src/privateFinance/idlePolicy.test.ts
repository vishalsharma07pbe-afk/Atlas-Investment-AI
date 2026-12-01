import {expect,it} from "vitest";
import {idleAction,PRIVATE_IDLE_MS} from "./idlePolicy";
it("locks only a saved automatic session, never discards dirty or busy work",()=>{
 const saved={dirty:false,busy:false,saving:false,hasAutoSession:true};
 expect(idleAction(saved,PRIVATE_IDLE_MS-1)).toBe("none");
 expect(idleAction(saved,PRIVATE_IDLE_MS)).toBe("lock");
 for(const x of [{dirty:true},{busy:true},{saving:true},{hasAutoSession:false}])expect(idleAction({...saved,...x},PRIVATE_IDLE_MS)).toBe("mask");
});

it("supports a bounded integrated session while preserving dirty-work protection",()=>{
 const saved={dirty:false,busy:false,saving:false,hasAutoSession:true};
 expect(idleAction(saved,PRIVATE_IDLE_MS,900000)).toBe("none");
 expect(idleAction(saved,899999,900000)).toBe("none");
 expect(idleAction(saved,900000,900000)).toBe("lock");
 expect(idleAction({...saved,dirty:true},900000,900000)).toBe("mask");
});
