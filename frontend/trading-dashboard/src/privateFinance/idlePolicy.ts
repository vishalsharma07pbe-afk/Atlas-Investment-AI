export const PRIVATE_IDLE_MS=300000;
export function idleAction(state:{dirty:boolean;busy:boolean;saving:boolean;hasAutoSession:boolean},idleMs:number):"none"|"mask"|"lock"{
 if(idleMs<PRIVATE_IDLE_MS)return "none";
 if(state.busy||state.saving||state.dirty)return "mask";
 return state.hasAutoSession?"lock":"mask";
}
