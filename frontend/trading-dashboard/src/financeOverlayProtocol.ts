// Fixed non-financial UI messages only. Never send ledger, vault state, user identity or source data.
import {isTheme,type AtlasTheme} from "./atlasThemes";
export type FinanceTheme=AtlasTheme;
const parents=new Set(["http://localhost:5173","http://127.0.0.1:5173","http://localhost:8088","http://127.0.0.1:8088"]);
export function financeFrameOrigin(parent:string){
 if(!parents.has(parent))return null;
 return "http://"+new URL(parent).hostname+":5181";
}
export function permittedFinanceParent(origin:string,child:string){return financeFrameOrigin(origin)===child;}
export function frameControl(data:unknown):{type:"atlas:finance:display";visible:boolean;theme:FinanceTheme}|null{
 if(!data||typeof data!=="object"||Object.keys(data).sort().join(",")!=="theme,type,visible")return null;
 const x=data as Record<string,unknown>;
 if(x.type!=="atlas:finance:display"||typeof x.visible!=="boolean"||!isTheme(x.theme))return null;
 return {type:"atlas:finance:display",visible:x.visible,theme:x.theme};
}
export function frameEvent(data:unknown):"ready"|"minimize"|null{
 if(!data||typeof data!=="object"||Object.keys(data).join(",")!=="type")return null;
 const t=(data as Record<string,unknown>).type;
 return t==="atlas:finance:ready"?"ready":t==="atlas:finance:minimize"?"minimize":null;
}
