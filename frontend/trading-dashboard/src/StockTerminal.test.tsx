/** @vitest-environment jsdom */
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {afterEach,describe,expect,it,vi} from "vitest";
import StockExplorer,{dailyPriceChange} from "./StockExplorer";
const chartOptions=vi.hoisted(()=>vi.fn());
vi.mock("lightweight-charts",()=>({
 ColorType:{Solid:"solid"},CandlestickSeries:"candles",HistogramSeries:"volume",LineSeries:"line",createSeriesMarkers:vi.fn(),
 createChart: (host:HTMLElement,options:unknown)=>{chartOptions(host,options);return {addSeries:()=>({setData:vi.fn(),priceScale:()=>({applyOptions:vi.fn()})}),subscribeCrosshairMove:vi.fn(),timeScale:()=>({fitContent:vi.fn(),setVisibleRange:vi.fn()}),applyOptions:vi.fn(),remove:vi.fn()};}
}));
vi.mock("./BacktestPanel",()=>({default:()=>null}));
vi.mock("./RiskQualification",()=>({default:()=>null}));
vi.mock("./ResearchAlerts",()=>({default:()=>null}));
vi.mock("./EquityResearchDashboard",()=>({default:({initialQuery}:{initialQuery:string})=><span>Company lookup: {initialQuery}</span>}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const item={id:1,exchange:"NSE",symbol:"TEST",series:"EQ",isin:"INE000000001",security_name:"Test company",listing_status:"ACTIVE",source:"TEST",source_revision:null};
const candles=[{trade_date:"2026-11-24",open:99,high:105,low:98,close:100,volume:1000,adjustment_status:"RAW_UNADJUSTED",source_code:"TEST",received_at:"2026-11-24"},{trade_date:"2026-11-25",open:101,high:111,low:100,close:110,volume:2000,adjustment_status:"RAW_UNADJUSTED",source_code:"TEST",received_at:"2026-11-25"}];
describe("chart-first stock terminal",()=>{
 it("calculates only comparable recorded closes",()=>{
  expect(dailyPriceChange(candles)).toEqual({amount:10,percent:10});
  expect(dailyPriceChange([candles[0],{...candles[1],adjustment_status:"ADJUSTED"}])).toBeNull();
  expect(dailyPriceChange([candles[0],{...candles[1],source_code:"OTHER"}])).toBeNull();
  expect(dailyPriceChange([candles[0]])).toBeNull();
 });
 it("renders the chart ahead of advanced tools and exposes chart controls",async()=>{
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>({ok:true,json:async()=>url.startsWith("/api/v1/instruments?")?[item]:url.endsWith("/summary")?{research:null,notice:"test"}:url.includes("/resolve?")?{subscription_ready:false,blocker:"NOT_CONFIGURED"}:{instrument:item,status:"AVAILABLE",as_of:"2026-11-25",candles,indicators:{},patterns:[]}})));
  render(<StockExplorer/>);
  fireEvent.change(screen.getByRole("textbox",{name:"Instrument search"}),{target:{value:"TEST"}});
  fireEvent.click(await screen.findByRole("button",{name:/NSE:TEST/}));
  fireEvent.click(screen.getByRole("button",{name:"Price & technicals"}));
  const chart=await screen.findByRole("region",{name:"Stock price and volume chart"});
  await waitFor(()=>expect(chartOptions).toHaveBeenCalledWith(expect.any(HTMLElement),expect.objectContaining({localization:expect.objectContaining({locale:"en-IN"})})));
  expect(screen.getByText(/10.00%.*previous recorded close/)).toBeTruthy();
  expect(chart.compareDocumentPosition(screen.getByText("Research alerts"))&Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Line"}));
  expect(screen.getByRole("button",{name:"Line"}).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button",{name:"1M"}));
  expect(screen.getByRole("button",{name:"1M"}).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button",{name:"Price & technicals"}));
  fireEvent.click(screen.getByRole("button",{name:"Expand chart"}));
  expect(screen.getByRole("button",{name:"Reduce chart"})).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Financials"}));
  fireEvent.click(await screen.findByRole("button",{name:"Additional provider research"}));
  await waitFor(()=>expect(screen.getByText("Company lookup: TEST")).toBeTruthy());
 });
});


it("displays an exact exchange archive close independently of the older chart candle",async()=>{
 vi.stubGlobal("fetch",vi.fn(async(url:string)=>({ok:true,json:async()=>url.startsWith("/api/v1/instruments?")?[item]:url.includes("/instrument-close/")?{
  instrument_id:item.id,exchange:item.exchange,isin:item.isin,expected_session:"2026-11-26",status:"INDEPENDENT_CLOSE_MATCH",official_close:123.45,provider_close:123.45,source:"NSE_BHAVCOPY"
 }:url.endsWith("/summary")?{research:null,notice:"test"}:url.includes("/resolve?")?{subscription_ready:false,blocker:"NOT_CONFIGURED"}:{instrument:item,status:"AVAILABLE",as_of:"2026-11-25",candles,indicators:{},patterns:[]}})));
 render(<StockExplorer initialTarget={{id:item.id,isin:item.isin,symbol:item.symbol,exchange:item.exchange}}/>);
 expect(await screen.findByText("Latest exchange close")).toBeTruthy();
 expect(screen.getByText("₹123.45")).toBeTruthy();
 expect(screen.getByText("Exchange and raw provider close match")).toBeTruthy();
});
it("opens only the exact registry identity from the Elite research card",async()=>{
 const fetchMock=vi.fn(async(url:string)=>({ok:true,json:async()=>url.startsWith("/api/v1/instruments?")?[{...item,id:99},item]:url.endsWith("/summary")?{research:null,notice:"test"}:url.includes("/resolve?")?{subscription_ready:false}:{instrument:item,status:"AVAILABLE",as_of:"2026-11-25",candles,indicators:{},patterns:[]}}));
 vi.stubGlobal("fetch",fetchMock);
 render(<StockExplorer initialTarget={{id:1,isin:item.isin,symbol:item.symbol,exchange:item.exchange}}/>);
 await screen.findByRole("region",{name:"Selected stock overview"});
 await waitFor(()=>expect(fetchMock).toHaveBeenCalledWith("/intelligence/api/v1/intelligence/technical/1"));
 expect(fetchMock).not.toHaveBeenCalledWith("/intelligence/api/v1/intelligence/technical/99");
});
it("withholds a preselected stock whose exact identity does not match",async()=>{
 const fetchMock=vi.fn(async()=>({ok:true,json:async()=>[{...item,isin:"INE000000002"}]}));
 vi.stubGlobal("fetch",fetchMock);
 render(<StockExplorer initialTarget={{id:1,isin:item.isin,symbol:item.symbol,exchange:item.exchange}}/>);
 expect(await screen.findByText(/Selected research instrument could not be verified/)).toBeTruthy();
 expect(screen.queryByRole("region",{name:"Selected stock overview"})).toBeNull();
 expect(fetchMock).toHaveBeenCalledTimes(1);
});
