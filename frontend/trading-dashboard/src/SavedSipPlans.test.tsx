/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import SavedSipPlans from "./SavedSipPlans";

afterEach(()=>{cleanup();vi.restoreAllMocks();});

describe("SavedSipPlans",()=>{
 it("searches the fund catalog and persists a selected SIP",async()=>{
  const fetcher=vi.spyOn(globalThis,"fetch").mockImplementation(async(input,init)=>{
   const url=String(input);
   if(url.includes("mutual-funds/search"))return new Response(JSON.stringify([{scheme_code:12345,scheme_name:"HDFC Balanced Advantage Fund",nav:510.2,nav_date:"2026-11-23"}]),{status:200,headers:{"Content-Type":"application/json"}});
   if(url.endsWith("/sip-plans/preview"))return new Response(JSON.stringify({start_date:"2026-11-23",rows:[{due:"2026-11-23",navDate:"2026-11-23",nav:510.2,amount:5000,units:9.799,skipped:false}],units:9.799,invested:5000,average_cost:510.2,next_installment_date:"2026-12-23",awaiting_nav:false}),{status:200,headers:{"Content-Type":"application/json"}});
   if(url.endsWith("/sip-plans")&&init?.method==="POST")return new Response(JSON.stringify({saved:true,id:"plan-1",history:{status:"BUILT",installments:4,units:40.123,average_cost:123.45,invested:20000}}),{status:200,headers:{"Content-Type":"application/json"}});
   if(url.endsWith("/sip-plans"))return new Response(JSON.stringify([]),{status:200,headers:{"Content-Type":"application/json"}});
   return new Response("",{status:404});
  });
  render(<SavedSipPlans/>);
  fireEvent.click(screen.getByRole("button",{name:"Choose SIP fund"}));
  fireEvent.change(screen.getByRole("searchbox",{name:"Fund name or scheme code"}),{target:{value:"HDFC"}});
  fireEvent.click(await screen.findByRole("button",{name:/HDFC Balanced Advantage Fund/}));
  fireEvent.click(screen.getByRole("button",{name:"Calculate my SIP"}));
  fireEvent.click(await screen.findByRole("button",{name:"Approve and save"}));
  await waitFor(()=>expect(fetcher.mock.calls.some(([url,init])=>init?.method==="POST"&&String(url).endsWith("/sip-plans"))).toBe(true));
  const request=fetcher.mock.calls.find(([url,init])=>init?.method==="POST"&&String(url).endsWith("/sip-plans"));
  expect(JSON.parse(String(request?.[1]?.body))).toMatchObject({schemeCode:12345,monthlyAmount:5000,active:true,backfill:true,replaceExisting:false});
  expect(await screen.findByText(/4 installments were calculated at official NAVs: 40.123 units/)).toBeTruthy();
 });
 it("asks before replacing saved units with the SIP-calculated holding",async()=>{
  const {saveSipWithHistory}=await import("./sipBackfill");
  const bodies:any[]=[];
  vi.spyOn(globalThis,"fetch").mockImplementation(async(_input,init)=>{
   const body=JSON.parse(String(init?.body));bodies.push(body);
   const history=body.replaceExisting?{status:"BUILT",installments:3,units:30,average_cost:100,invested:3000}:{status:"HOLDING_KEPT",installments:3,units:30,average_cost:100,invested:3000};
   return new Response(JSON.stringify({saved:true,history}),{status:200,headers:{"Content-Type":"application/json"}});
  });
  const asked:string[]=[];
  const message=await saveSipWithHistory({schemeCode:1,schemeName:"X",monthlyAmount:1000,startDate:"2026-09-08"},text=>{asked.push(text);return true;});
  expect(asked).toHaveLength(1);expect(bodies.map(b=>b.replaceExisting)).toEqual([false,true]);expect(message).toMatch(/3 installments/);
  bodies.length=0;
  const kept=await saveSipWithHistory({schemeCode:1,schemeName:"X",monthlyAmount:1000,startDate:"2026-09-08"},()=>false);
  expect(bodies).toHaveLength(1);expect(kept).toMatch(/existing units were kept/);
 });
});
