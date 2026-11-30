import {categories,day} from "./ledger";
import type {Query} from "./localQuestions";
const tools=["spending","income","wealth","goals","upcoming","reserve","review","budget","saving","debt","calendar","investment"] as const;
export function localModelAvailable(){
 return location.origin==="http://127.0.0.1:5182"&&document.querySelector('meta[name="atlas-private-local-ai"]')?.getAttribute("content")==="enabled";
}
export function checkedRoute(v:unknown,now=day()):Query|null{
 if(v===null)return null;
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="category,month,tool")throw Error("Invalid route");
 const q=v as Record<string,unknown>;
 if(typeof q.tool!=="string"||!(tools as readonly string[]).includes(q.tool)||typeof q.month!=="string"||!/^20\d\d-(0[1-9]|1[0-2])$/.test(q.month)||q.month>now.slice(0,7)||q.category!==null&&(q.tool!=="spending"||!categories.includes(q.category as typeof categories[number])||q.category==="Review"))throw Error("Invalid route");
 return {tool:q.tool as Query["tool"],month:q.month,category:q.category as Query["category"]};
}
export async function modelRoute(question:string,signal:AbortSignal):Promise<Query|null>{
 if(!localModelAvailable()||!question.trim()||question.length>180||/[@<>]|https?:|[0-9]{7,}|[\r\n]/i.test(question))throw Error("Local model unavailable");
 const headers={"Content-Type":"application/json","X-Atlas-Local-Request":"1"};
 const session=await fetch("/api/local-assistant/session",{method:"POST",headers,body:"{}",signal,credentials:"omit",redirect:"error",cache:"no-store"});
 if(!session.ok)throw Error("Local session unavailable");
 const s:unknown=await session.json();
 if(!s||typeof s!=="object"||Object.keys(s).join(",")!=="token"||typeof (s as {token?:unknown}).token!=="string"||!/^[A-Za-z0-9_-]{43}$/.test((s as {token:string}).token))throw Error("Invalid session");
 const response=await fetch("/api/local-assistant/route",{method:"POST",headers:{...headers,"X-Atlas-Local-Session":(s as {token:string}).token},body:JSON.stringify({question}),signal,credentials:"omit",redirect:"error",cache:"no-store"});
 if(!response.ok)throw Error("Local model unavailable");
 const data:unknown=await response.json();
 if(!data||typeof data!=="object"||Object.keys(data).join(",")!=="route")throw Error("Invalid response");
 return checkedRoute((data as {route:unknown}).route);
}
