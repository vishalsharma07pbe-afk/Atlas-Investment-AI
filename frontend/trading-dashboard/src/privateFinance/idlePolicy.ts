export const PRIVATE_IDLE_MS=300000;
export function idleAction(state:{dirty:boolean;busy:boolean;saving:boolean;hasAutoSession:boolean},idleMs:number,timeout=PRIVATE_IDLE_MS):"none"|"mask"|"lock"{
 if(idleMs<timeout)return "none";
 if(state.busy||state.saving||state.dirty)return "mask";
 return state.hasAutoSession?"lock":"mask";
}
