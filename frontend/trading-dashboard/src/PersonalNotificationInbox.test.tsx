/** @vitest-environment jsdom */
import {afterEach,expect,it,vi} from "vitest";
import {act,cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import PersonalNotificationInbox from "./PersonalNotificationInbox";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it("reads owner history and marks read only after a successful server response",async()=>{
 const fetchMock=vi.fn(async(_url:string,init?:RequestInit)=>({ok:true,json:async()=>init?.method==="PATCH"?{read:true}:[{id:"risk-1",title:"Portfolio review needs attention",message:"Recorded risk",event_type:"PORTFOLIO_RISK",occurred_at:"2026-11-24T10:00:00Z",read_at:null}]}));
 vi.stubGlobal("fetch",fetchMock);const onRead=vi.fn();
 render(<PersonalNotificationInbox onRead={onRead}/>);
 expect(await screen.findByText("Portfolio review needs attention")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Mark read"}));
 await waitFor(()=>expect(onRead).toHaveBeenCalledOnce());
 expect(fetchMock).toHaveBeenCalledWith("/api/v1/research-workspace/notifications/risk-1/read",{method:"PATCH"});
 expect(screen.getByText("Read")).toBeTruthy();
});

it("keeps a successful read acknowledgement when an older inbox poll returns",async()=>{
 const row={id:"risk-2",title:"Risk review",message:"Observed",event_type:"PORTFOLIO_RISK",occurred_at:"2026-11-24T10:00:00Z",read_at:null};
 let reads=0;
 let resolve:(value:unknown)=>void=()=>{};
 const mock=vi.fn((url:string,init?:RequestInit)=>{
  if(url.includes("held-stock-automation"))return Promise.resolve({ok:false});
  if(init?.method==="PATCH")return Promise.resolve({ok:true});
  if(++reads===1)return Promise.resolve({ok:true,json:async()=>[row]});
  return new Promise(done=>{resolve=done;});
 });
 vi.stubGlobal("fetch",mock);
 const onRead=vi.fn();render(<PersonalNotificationInbox onRead={onRead}/>);
 expect(await screen.findByText("Risk review")).toBeTruthy();
 fireEvent(document,new Event("visibilitychange"));
 await waitFor(()=>expect(reads).toBe(2));
 fireEvent.click(screen.getByRole("button",{name:"Mark read"}));
 await waitFor(()=>expect(onRead).toHaveBeenCalledOnce());
 await act(async()=>{resolve({ok:true,json:async()=>[row]});});
 expect(screen.getByText("Read")).toBeTruthy();
 expect(screen.queryByRole("button",{name:"Mark read"})).toBeNull();
});

const AUTOMATION_ROW={id:"auto-1",title:"Daily portfolio briefing",message:"One development. Research only, not a trade instruction.",event_type:"PORTFOLIO_RISK",
 occurred_at:"2026-12-12T12:30:00Z",read_at:null,source_code:"ATLAS_HELD_STOCK_AUTOMATION",details:{event_ids:[7,8],symbols:["INFY"]}};
const PREFS={immediate_enabled:true,daily_briefing_enabled:true,weekly_summary_enabled:false};

it("acknowledges the briefing's events, then marks it read, and opens the stock without a new notification system",async()=>{
 const calls:string[]=[];
 vi.stubGlobal("fetch",vi.fn(async(url:string,init?:RequestInit)=>{
  calls.push((init?.method??"GET")+" "+url);
  if(url.endsWith("/held-stock-automation"))return {ok:true,json:async()=>({preferences:PREFS})};
  if(init?.method==="POST"||init?.method==="PATCH")return {ok:true,json:async()=>({})};
  return {ok:true,json:async()=>[AUTOMATION_ROW]};
 }));
 const onRead=vi.fn(),onNavigate=vi.fn(),seen=vi.fn();window.addEventListener("atlas:open-stock",seen);
 render(<PersonalNotificationInbox onRead={onRead} onNavigate={onNavigate}/>);
 fireEvent.click(await screen.findByRole("button",{name:"Open INFY"}));
 expect(seen).toHaveBeenCalledOnce();expect(onNavigate).toHaveBeenCalledOnce();
 fireEvent.click(screen.getByRole("button",{name:"Acknowledge"}));
 await waitFor(()=>expect(onRead).toHaveBeenCalledOnce());
 expect(calls).toContain("POST /api/v1/portfolio/held-stock-automation/events/7/acknowledge");
 expect(calls).toContain("POST /api/v1/portfolio/held-stock-automation/events/8/acknowledge");
 expect(calls.indexOf("PATCH /api/v1/research-workspace/notifications/auto-1/read")).toBeGreaterThan(calls.indexOf("POST /api/v1/portfolio/held-stock-automation/events/8/acknowledge"));
 window.removeEventListener("atlas:open-stock",seen);
});

it("shows the preferences, saves a change, and restores it when saving fails",async()=>{
 let fail=false;const bodies:string[]=[];
 vi.stubGlobal("fetch",vi.fn(async(url:string,init?:RequestInit)=>{
  if(init?.method==="PUT"){bodies.push(String(init.body));return {ok:!fail,json:async()=>({})};}
  if(url.endsWith("/held-stock-automation"))return {ok:true,json:async()=>({preferences:PREFS})};
  return {ok:true,json:async()=>[]};
 }));
 render(<PersonalNotificationInbox onRead={()=>{}}/>);
 const weekly=await screen.findByLabelText("Weekly summary") as HTMLInputElement;
 expect(weekly.checked).toBe(false);
 fireEvent.click(weekly);
 await waitFor(()=>expect(bodies).toHaveLength(1));
 expect(JSON.parse(bodies[0])).toEqual({immediateEnabled:true,dailyBriefingEnabled:true,weeklySummaryEnabled:true});
 expect(weekly.checked).toBe(true);
 fail=true;fireEvent.click(weekly);
 await waitFor(()=>expect(screen.getByRole("alert").textContent).toContain("could not be saved"));
 expect(weekly.checked).toBe(true);
});

it("offers no acknowledgement or stock link on notifications from other sources",async()=>{
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>[{...AUTOMATION_ROW,source_code:"OTHER"}]})));
 render(<PersonalNotificationInbox onRead={()=>{}}/>);
 await screen.findByText("Daily portfolio briefing");
 expect(screen.queryByRole("button",{name:"Acknowledge"})).toBeNull();
 expect(screen.queryByRole("button",{name:/Open INFY/})).toBeNull();
});
