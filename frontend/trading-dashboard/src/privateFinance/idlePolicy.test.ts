import {expect,it} from "vitest";
import {idleAction,PRIVATE_IDLE_MS} from "./idlePolicy";
it("locks only a saved automatic session, never discards dirty or busy work",()=>{
 const saved={dirty:false,busy:false,saving:false,hasAutoSession:true};
 expect(idleAction(saved,PRIVATE_IDLE_MS-1)).toBe("none");
 expect(idleAction(saved,PRIVATE_IDLE_MS)).toBe("lock");
 for(const x of [{dirty:true},{busy:true},{saving:true},{hasAutoSession:false}])expect(idleAction({...saved,...x},PRIVATE_IDLE_MS)).toBe("mask");
});
