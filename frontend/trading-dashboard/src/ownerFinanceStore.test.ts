import {expect,it} from "vitest";
import {ownerFinanceStore} from "./ownerFinanceStore";
it("uses only the authenticated endpoint and sends an encrypted envelope with a revision",async()=>{
 let revision=0,envelope:string|null=null;
 const calls:{url:string;method:string;body?:string}[]=[];
 const fetcher=async(input:RequestInfo|URL,init?:RequestInit)=>{
  calls.push({url:String(input),method:init?.method??"GET",body:typeof init?.body==="string"?init.body:undefined});
  expect(init?.credentials).toBe("same-origin");expect(init?.cache).toBe("no-store");
  if(init?.method==="PUT"){const p=JSON.parse(String(init.body));if(p.revision!==revision)return new Response("",{status:409});revision++;envelope=p.envelope;}
  return new Response(JSON.stringify({revision,envelope}),{status:200});
 };
 const first=ownerFinanceStore(fetcher),second=ownerFinanceStore(fetcher);
 expect(await first.read()).toBeNull();expect(await second.read()).toBeNull();
 await first.replace(null,"opaque-test-envelope");
 await expect(second.replace(null,"other")).rejects.toThrow();
 expect(await second.read()).toBe("opaque-test-envelope");
 await second.replace("opaque-test-envelope",null);
 await expect(first.replace("opaque-test-envelope","new")).rejects.toThrow();
 expect(calls.every(c=>c.url==="/api/v1/finance/snapshot")).toBe(true);
 expect(JSON.parse(calls[2].body!)).toEqual({revision:0,envelope:"opaque-test-envelope"});
});
it("does not fall back to local storage or claim an unverified save",async()=>{
 const bad=ownerFinanceStore(async()=>new Response(JSON.stringify({revision:0,envelope:"unexpected"}),{status:200}));
 await expect(bad.read()).rejects.toThrow();
 const unavailable=ownerFinanceStore(async()=>new Response("",{status:401}));
 await expect(unavailable.read()).rejects.toThrow();
});
