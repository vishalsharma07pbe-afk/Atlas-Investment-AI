// @vitest-environment jsdom
import {act,cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {beforeEach,afterEach,describe,expect,it,vi} from "vitest";
import MarketIndexStrip,{mergeIndexQuotes,quoteFreshness,displayedIndexQuote} from "./MarketIndexStrip";
const session={phase:"MARKET_HOURS",session_date:"2026-11-19",latest_completed_date:"2026-11-18",latest_completed_close_at:"2026-11-18T10:00:00Z"};
const calendar={NSE:session,BSE:session};
function routeQuotes(handler:(...args:Parameters<typeof fetch>)=>Promise<Response>){return vi.spyOn(globalThis,"fetch").mockImplementation((...args)=>String(args[0]).includes("/session-status")?Promise.resolve({ok:true,json:async()=>calendar} as Response):handler(...args));}
const quoteCalls=(m:{mock:{calls:unknown[][]}})=>m.mock.calls.filter(args=>!String(args[0]).includes("/session-status")).length;

beforeEach(()=>{vi.spyOn(Date,"now").mockReturnValue(Date.parse("2026-11-19T04:30:10Z"));});
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks();vi.unstubAllGlobals();});

describe("MarketIndexStrip",()=>{
 it("renders verified provider values and refreshes on demand",async()=>{
  const fetchMock=routeQuotes(async()=>({ok:true,json:async()=>({
   status:"AVAILABLE",source:"UPSTOX",notice:"Read-only",items:[{
    label:"NIFTY 50",price:25050,change:50,change_percent:.2,
    as_of:"2026-11-18T04:30:00Z",freshness:"LIVE"
   }]
  })} as Response));
  render(<MarketIndexStrip/>);
  expect(await screen.findByText("NIFTY 50")).toBeTruthy();
  expect(screen.getByText("25,050.00")).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Refresh market indices"}));
  await waitFor(()=>expect(quoteCalls(fetchMock)).toBe(2));
 });

 it("does not invent values when authorization expired",async()=>{
  routeQuotes(async()=>({ok:true,json:async()=>({
   status:"UNAVAILABLE",source:"UPSTOX",reason:"PROVIDER_ACCESS_REJECTED",
   items:[],notice:"No values"
  })} as Response));
  render(<MarketIndexStrip/>);
  expect(await screen.findByText("Upstox authorization expired")).toBeTruthy();
  expect(screen.getByText(/Check the configured Analytics Token/)).toBeTruthy();
 });

 it("replaces the snapshot immediately when a pushed quote arrives",async()=>{
  class FakeEventSource{
   static latest:FakeEventSource;
   onopen:(()=>void)|null=null;
   onerror:(()=>void)|null=null;
   listeners=new Map<string,(event:Event)=>void>();
   constructor(public url:string){FakeEventSource.latest=this;}
   addEventListener(name:string,listener:EventListener){this.listeners.set(name,listener);}
   removeEventListener(name:string){this.listeners.delete(name);}
   close(){}
   emit(name:string,value:unknown){this.listeners.get(name)?.({data:JSON.stringify(value)} as MessageEvent<string>);}
  }
  vi.stubGlobal("EventSource",FakeEventSource);
  routeQuotes(async()=>({ok:true,json:async()=>({
   status:"UNAVAILABLE",source:"UPSTOX",items:[],notice:"Waiting"
  })} as Response));
  render(<MarketIndexStrip/>);
  await waitFor(()=>expect(FakeEventSource.latest.url).toBe("/api/v1/live/market-indices"));
  FakeEventSource.latest.emit("quote",{
   status:"AVAILABLE",source:"UPSTOX_V3_STREAM",notice:"Push",items:[{
    label:"NIFTY 50",price:25123.45,change:10,change_percent:.04,
    as_of:"2026-11-19T04:30:00Z",freshness:"LIVE"
   }]
  });
  expect(await screen.findByText("25,123.45")).toBeTruthy();
  expect(screen.getByRole("status",{name:"Market open"})).toBeTruthy();
 });
});

it("keeps streamed quotes when an older HTTP response completes, then marks them last observed on disconnect",async()=>{
 class FakeSource{
  static current:FakeSource;
  onopen:(()=>void)|null=null;
  onerror:(()=>void)|null=null;
  callback:EventListener|null=null;
  constructor(){FakeSource.current=this;}
  addEventListener(_name:string,callback:EventListener){this.callback=callback;}
  removeEventListener(){this.callback=null;}
  close(){}
  emit(body:unknown){this.callback?.({data:JSON.stringify(body)} as MessageEvent<string>);}
 }
 const snapshot=(source:string,price:number,stamp:string)=>({status:"AVAILABLE",source,notice:"test",items:[
  {label:"NIFTY 50",price,change:10,change_percent:.04,as_of:stamp,freshness:"LIVE"}]});
 let finish!:(response:Response)=>void;
 vi.stubGlobal("EventSource",FakeSource);
 routeQuotes(()=>new Promise<Response>(resolve=>{finish=resolve;}));
 render(<MarketIndexStrip/>);
 act(()=>FakeSource.current.emit(snapshot("UPSTOX_V3_STREAM",25123.45,"2026-11-19T04:30:05Z")));
 expect(await screen.findByText("25,123.45")).toBeTruthy();
 await act(async()=>{finish({ok:true,json:async()=>snapshot("UPSTOX",25000,"2026-11-19T04:30:00Z")} as Response);});
 expect(screen.queryByText("25,000.00")).toBeNull();
 expect(screen.getByRole("status",{name:"Market open"})).toBeTruthy();
 act(()=>FakeSource.current.onerror?.());
 expect(screen.getByText(/LAST OBSERVED/)).toBeTruthy();
 expect(screen.queryByText(/^LIVE ·/)).toBeNull();
 expect(screen.getByText("25,123.45")).toBeTruthy();
 act(()=>FakeSource.current.emit(snapshot("UPSTOX_V3_STREAM",25125,"2026-11-19T04:30:06Z")));
 expect(await screen.findByText("25,125.00")).toBeTruthy();
 expect(screen.getByText(/^LIVE ·/)).toBeTruthy();
});

it("recovers an unavailable initial snapshot without pressing refresh",async()=>{
 vi.useFakeTimers();
 vi.spyOn(document,"visibilityState","get").mockReturnValue("visible");
 vi.stubGlobal("EventSource",undefined);
 let requests=0;
 const fetchMock=routeQuotes(async()=>++requests===1?({ok:false,status:503} as Response):({ok:true,json:async()=>({status:"AVAILABLE",source:"UPSTOX",notice:"Recovered",items:[
   {label:"NIFTY 50",price:25050,change:50,change_percent:.2,as_of:"2026-11-18T04:30:00Z",freshness:"DELAYED"}]
  })} as Response));
 render(<MarketIndexStrip/>);
 await act(async()=>{await vi.advanceTimersByTimeAsync(0);});
 expect(screen.getByText("Index quotes unavailable")).toBeTruthy();
 await act(async()=>{await vi.advanceTimersByTimeAsync(14999);});
 expect(quoteCalls(fetchMock)).toBe(1);
 await act(async()=>{await vi.advanceTimersByTimeAsync(1);});
 expect(screen.getByText("25,050.00")).toBeTruthy();
 expect(quoteCalls(fetchMock)).toBe(2);
});

it("rejects older pushed quotes independently per index",()=>{const base={status:"AVAILABLE" as const,source:"UPSTOX",notice:"",items:[{label:"NIFTY 50",price:100,change:0,change_percent:0,as_of:"2026-11-19T04:30:00Z",freshness:"LIVE" as const},{label:"SENSEX",price:200,change:0,change_percent:0,as_of:"2026-11-19T04:30:00Z",freshness:"LIVE" as const}]};const next={...base,items:[{...base.items[0],price:90,as_of:"2026-11-18T04:30:00Z"},{...base.items[1],price:210,as_of:"2026-11-19T04:30:05Z"}]};expect(mergeIndexQuotes(base,next).items.map(q=>q.price)).toEqual([100,210]);});
it("distinguishes market holidays from stale quote observations",()=>{const quote={label:"NIFTY 50",price:100,change:0,change_percent:0,as_of:"2026-11-19T10:00:00Z",freshness:"DELAYED" as const};const holiday={...session,phase:"CLOSED",session_date:"2026-11-21",latest_completed_date:"2026-11-20"};expect(quoteFreshness(quote,holiday,false,false)).toBe("STALE · 2026-11-19");expect(quoteFreshness({...quote,as_of:"2026-11-20T10:00:00Z"},holiday,false,false)).toBe("SESSION OBSERVATION");});

it("shows a dated completed-session OHLC close instead of a different last traded price",()=>{
 const quote={label:"NIFTY 50",price:104,change:4,change_percent:4,as_of:"2026-11-19T10:05:00Z",freshness:"DELAYED" as const,daily_close:{date:"2026-11-19",price:102,change:2,change_percent:2}};
 const closed={...session,phase:"CLOSED",session_date:"2026-11-21",latest_completed_date:"2026-11-19",latest_completed_close_at:"2026-11-19T10:00:00Z"};
 expect(displayedIndexQuote(quote,closed,Date.parse("2026-11-21T05:00:00Z")).item.price).toBe(102);
 expect(displayedIndexQuote(quote,closed,Date.parse("2026-11-19T10:15:00Z")).confirmed).toBe(false);
 expect(displayedIndexQuote(quote,{...closed,latest_completed_date:"2026-11-20"},Date.parse("2026-11-21T05:00:00Z")).confirmed).toBe(false);
 expect(displayedIndexQuote(quote,session,Date.parse("2026-11-19T05:00:00Z")).item.price).toBe(104);
});
