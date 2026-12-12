/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,within} from "@testing-library/react";
import StockCoach from "./StockCoach";
import {requestStock} from "./stockLink";
import {DECISION_ROUTE,DECISION_SCOPE,RESEARCH_ROUTE,type Decisions,type Holding,type Plan,type Research} from "./heldStockCoach";
import {STOCK_FIRST_VIEW_LIMITS,stockFirstView} from "./coachFirstView";
import {MANDATE_ENDPOINT} from "./coachSession";

const fresh={status:"FRESH",as_of:"2026-12-10"};
const first:Holding={id:17,instrument_id:101,exchange:"NSE",isin:"INE000A01018",recorded_symbol:"PAPER",security_name:"North Paper",
 quantity:10,average_cost:80,unrealized_pl_inr:100,unrealized_return_pct:12.5,equity_weight_pct:60,price_evidence:{...fresh,data:{amount_inr:90}},
 research:{domains:{
  history:{...fresh,data:{bars:[{trade_date:"2026-12-09",close:91},{trade_date:"2026-12-10",close:90}]}},
  technical:{...fresh,data:{session_count:253}},
  annual:{status:"PARTIAL",as_of:"2026-03-31",data:{items:[{metric:"REVENUE",latest_period:"2026-03",latest_value:230}]}},
  quarterly:{status:"WITHHELD"},
  business_quality:{status:"PARTIAL",data:{quality:{sector_comparisons:[{metric:"ROCE",company:12.4,sector:9,unit:"PERCENT"}]}}},
  sector_peers:{status:"PARTIAL",data:{sector:"Paper",sector_comparisons:[{metric:"PE",company:16,sector:14,unit:"RATIO"}],
   peers:{metrics:[{metric:"NET_MARGIN",company_value:11,peer_median:9,unit:"PERCENT",period:"2026-03",peer_count:3}]}}},
  governance:{status:"PARTIAL",data:{independent_pledge_evidence:{status:"REPORTED_QUARTERLY_AGGREGATE",
   pledged_percent_of_promoter_shares:0,total_encumbered_percent_of_promoter_shares:1.5,period:"2026-09-30"}}},
 }}};
const second:Holding={id:19,instrument_id:null,isin:null,exchange:null,recorded_symbol:"UNMATCHED",quantity:2,average_cost:null};
const plan:Plan={holding_id:17,instrument_id:101,exchange:"NSE",isin:first.isin,position:{quantity:10,recorded_average_inr:80},
 primary_action:"INSUFFICIENT_EVIDENCE",candidates:[{action:"INSUFFICIENT_EVIDENCE",preferred:true,status:"SUPPORTED_CONDITIONAL_REVIEW"}],
 thesis:{state:"INSUFFICIENT_EVIDENCE",reason:"COMPARABLE_GROWTH_EVIDENCE_REQUIRED"},confidence:{business_quality:"LIMITED"},
 checkpoint:{next_event:"NEXT_COMPARABLE_RESULTS_OR_MATERIAL_DISCLOSURE"},
 price_plan:{status:"NO_SUPPORTED_ENTRY_RANGE",technical_observations:{kind:"MONITORING_ONLY",support_inr:84,resistance_inr:105},
  entry:{lower_inr:777,upper_inr:888,method:"unreviewed"},target:{lower_inr:999,upper_inr:1111,method:"unreviewed"}},
 outlook:{status:"REVIEWED_CURRENT_PER_SHARE_SCENARIOS_REQUIRED",cases:[{case:"BULL",value_per_share_inr:999}]},
 averaging:{no_addition_baseline:{whole_shares_added:0,new_average_before_cost_inr:80}},
};
const research:Research={scope:"OWNER_LOCAL_HELD_EQUITY_ONLY",summary:{holding_count:2,invested_inr:800,
 verified_market_value_inr:900,covered_unrealized_pl_inr:100,priced_count:1,costed_count:1,pnl_count:1},
 holdings:[first,second],coverage:{}};
const decisions:Decisions={scope:DECISION_SCOPE,methodology:"HELD-STOCK-DECISION-2",status:"CURRENT",
 expires_at:"2099-12-10T12:00:00Z",holdings:[plan],previous_revisions:[{revision:41,generated_at:"2026-12-09T13:00:00Z"}],
 portfolio:{cash_status:"OWNER_MANDATE_REQUIRED"}};
const ok=(body:unknown)=>({ok:true,json:async()=>body});
function stub(r:Research|null=research,d:Decisions|null=decisions){
 const fetch=vi.fn(async (url:string)=>{
  if(url===RESEARCH_ROUTE)return r?ok(r):{ok:false,status:503};
  if(url===DECISION_ROUTE)return d?ok(d):{ok:false,status:503};
  if(url===MANDATE_ENDPOINT)return ok({active:false,revision:0,plan:{status:"MANDATE_REQUIRED",allocations:[]}});
  if(url===DECISION_ROUTE+"/41")return ok({scope:DECISION_SCOPE,status:"HISTORICAL_RESEARCH_ONLY",revision:41,
   plan:{holdings:[{...plan,primary_action:"HOLD_MONITOR"}]}});
  if(url===DECISION_ROUTE+"/averaging")return ok({scope:DECISION_SCOPE,status:"OWNER_DEFINED_HYPOTHETICAL",funding_status:"NO_CAPITAL_RESERVED",
   no_addition_baseline:{new_average_before_cost_inr:80},scenario:{whole_shares_added:2,new_average_before_cost_inr:76.67,
    break_even_with_cost_buffer_inr:76.77,cash_required_inr:121.2,stress_cost_buffer_inr:1.2,projected_holding_weight_pct:65}});
  return {ok:false,status:404};
 });
 vi.stubGlobal("fetch",fetch);
 return fetch;
}
async function selectFirst(){
 fireEvent.click(await screen.findByRole("button",{name:/North Paper PAPER/}));
 return screen.getByRole("article",{name:"Selected stock"});
}
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe("Stock Coach",()=>{
 it("opens the stock a notification asked for once holdings have loaded, and ignores unknown symbols",async()=>{
  stub();requestStock("paper");render(<StockCoach revision={0}/>);
  const region=await screen.findByRole("region",{name:"Stock Coach"});
  await screen.findByRole("article",{name:"Selected stock"});
  expect(region.getAttribute("data-selection")).toBe("stock");
  cleanup();stub();requestStock("NOSUCH");render(<StockCoach revision={0}/>);
  expect((await screen.findByRole("region",{name:"Stock Coach"})).getAttribute("data-selection")).toBe("portfolio");
 });
 it("shows equity health at opening and one compact selected-stock view",async()=>{
  stub();render(<StockCoach revision={0}/>);
  expect(await screen.findByRole("region",{name:"Stock Coach"})).toBeTruthy();
  expect((await screen.findByRole("meter",{name:"Verified prices"})).getAttribute("aria-valuenow")).toBe("1");
  expect(screen.getByText("1 of 2 with covered P&L")).toBeTruthy();
  expect(screen.queryByRole("article",{name:"Selected stock"})).toBeNull();
  const detail=await selectFirst();
  expect(within(detail).getByText("Wait for more evidence")).toBeTruthy();
  expect(within(detail).getByRole("img",{name:"Observed daily stock closing prices"})).toBeTruthy();
  expect(within(detail).getByText("₹80")).toBeTruthy();
  expect(within(detail).getByText("+₹100")).toBeTruthy();
  expect(stockFirstView(detail)).toEqual(STOCK_FIRST_VIEW_LIMITS);
  expect(screen.getByRole("heading",{name:"North Paper"})).toBe(document.activeElement);
  fireEvent.change(screen.getByRole("searchbox"),{target:{value:"NOPE"}});
  expect(screen.getByText("No stocks match your search.")).toBeTruthy();
  expect(screen.getByRole("article",{name:"Selected stock"})).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:/Back to holdings/}));
  expect(screen.queryByRole("article",{name:"Selected stock"})).toBeNull();
  expect((screen.getByRole("searchbox") as HTMLInputElement).value).toBe("NOPE");
  expect(document.activeElement).toBe(screen.getByRole("searchbox"));
 });
 it("shows only the selected tool and keeps observations separate from unavailable decisions",async()=>{
  stub();render(<StockCoach revision={0}/>);
  await selectFirst();
  fireEvent.click(screen.getByRole("button",{name:"Price roadmap"}));
  const prices=screen.getByRole("region",{name:"Price roadmap"});
  expect(within(prices).getAllByText("₹84").length).toBeGreaterThan(0);
  expect(prices.textContent).not.toMatch(/₹777|₹999/);
  expect(within(prices).getAllByText("Withheld")).toHaveLength(3);
  fireEvent.click(screen.getByRole("button",{name:"Financials and business"}));
  expect(screen.queryByRole("region",{name:"Price roadmap"})).toBeNull();
  const financials=screen.getByRole("region",{name:"Financials and business"});
  expect(within(financials).getByText("₹230 cr")).toBeTruthy();
  expect(within(financials).getByText("12.4%")).toBeTruthy();
  expect(within(financials).getByText("Under review")).toBeTruthy();
  fireEvent.keyDown(financials,{key:"Escape"});
  expect(screen.queryByRole("region",{name:"Financials and business"})).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("button",{name:"Financials and business"}));
 });
 it("projects provider sector, matched peer and promoter filing values using their reported units",async()=>{
  stub();render(<StockCoach revision={0}/>);
  await selectFirst();
  fireEvent.click(screen.getByRole("button",{name:"Sector and peers"}));
  const peers=screen.getByRole("region",{name:"Sector and peers"});
  expect(within(peers).getByText("16× vs 14×")).toBeTruthy();
  expect(within(peers).getByText("11% vs 9%")).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Ownership and governance"}));
  const ownership=screen.getByRole("region",{name:"Ownership and governance"});
  expect(within(ownership).getByText("0%")).toBeTruthy();
  expect(within(ownership).getByText("1.5%")).toBeTruthy();
 });
 it("keeps the stock workspace available while the optional capital request has not resolved",async()=>{
  vi.stubGlobal("fetch",vi.fn((url:string)=>{
   if(url===MANDATE_ENDPOINT)return new Promise(()=>{});
   return Promise.resolve(ok(url===RESEARCH_ROUTE?research:decisions));
  }));
  render(<StockCoach revision={0}/>);
  const detail=await selectFirst();
  expect(within(detail).getByText("Wait for more evidence")).toBeTruthy();
 });
 it("uses one server request for averaging, clears changed inputs and reads historical revisions",async()=>{
  const fetch=stub();render(<StockCoach revision={0}/>);
  await selectFirst();
  fireEvent.click(screen.getByRole("button",{name:"Averaging"}));
  fireEvent.change(screen.getByLabelText("Additional shares"),{target:{value:"2"}});
  fireEvent.change(screen.getByLabelText("Purchase price (₹)"),{target:{value:"60"}});
  fireEvent.click(screen.getByRole("button",{name:"Compare with no addition"}));
  expect(await screen.findByText("₹121.2")).toBeTruthy();
  const req=fetch.mock.calls.find(call=>call[0]===DECISION_ROUTE+"/averaging") as unknown as [string,RequestInit];
  expect(JSON.parse(String(req[1].body))).toEqual({holdingId:17,wholeShares:2,entryPriceInr:60,adversePriceInr:null});
  fireEvent.change(screen.getByLabelText("Purchase price (₹)"),{target:{value:"62"}});
  expect(screen.queryByText("₹121.2")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"Previous decisions"}));
  fireEvent.click(screen.getByRole("button",{name:"Saved decision: Choose a revision"}));
  fireEvent.click(screen.getByRole("button",{name:/revision 41/}));
  expect(await screen.findByRole("heading",{name:"Historical decision"})).toBeTruthy();
 });
 it("renders reviewed ranges and explicitly reported zero-value scenarios",async()=>{
  const reviewed={...plan,primary_action:"WAIT_BETTER_ENTRY",
   candidates:[{action:"WAIT_BETTER_ENTRY",status:"SUPPORTED_CONDITIONAL_REVIEW",preferred:true}],
   price_plan:{...plan.price_plan,status:"CONDITIONAL_ENTRY_RANGE",
    entry:{lower_inr:81,upper_inr:85,method:"SOURCE_REVIEWED"},
    target:{lower_inr:103,upper_inr:110,method:"SOURCE_REVIEWED"},target_review_kind:"CONDITIONAL_PROFIT_REVIEW"},
   outlook:{status:"REVIEWED_CONDITIONAL_SCENARIOS",model_agreement:true,price_date:"2026-12-10",
    cases:[{case:"BEAR",value_per_share_inr:0},{case:"BASE",value_per_share_inr:100},{case:"BULL",value_per_share_inr:115}]}};
  stub(research,{...decisions,holdings:[reviewed]});render(<StockCoach revision={0}/>);
  await selectFirst();
  fireEvent.click(screen.getByRole("button",{name:"Price roadmap"}));
  expect(screen.getAllByText("₹81 to ₹85").length).toBeGreaterThan(0);
  expect(screen.getAllByText("₹103 to ₹110").length).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("button",{name:"Outlook"}));
  fireEvent.click(screen.getByRole("button",{name:"Bear"}));
  expect(within(screen.getByRole("region",{name:"Outlook"})).getByText("₹0")).toBeTruthy();
 });
 it("rejects expired or mismatched plans and keeps current observed positions",async()=>{
  const stale={...decisions,expires_at:"2000-01-01T00:00:00Z",
   holdings:[{...plan,primary_action:"REDUCE_EXPOSURE",candidates:[{action:"REDUCE_EXPOSURE",status:"SUPPORTED_CONDITIONAL_REVIEW",preferred:true}]}]};
  stub(research,stale);render(<StockCoach revision={0}/>);
  const detail=await selectFirst();
  expect(within(detail).getByRole("heading",{name:"Plan unavailable"})).toBeTruthy();
  expect(within(detail).getByText("+₹100")).toBeTruthy();
  expect(screen.queryByText("Review reducing exposure")).toBeNull();
 });
 it("does not use a preferred label from a different position or an unsupported candidate",async()=>{
  const wrong={...plan,position:{quantity:7,recorded_average_inr:80},primary_action:"CONDITIONAL_ACCUMULATION"};
  stub(research,{...decisions,holdings:[wrong]});render(<StockCoach revision={0}/>);
  const detail=await selectFirst();
  expect(within(detail).getByRole("heading",{name:"Plan unavailable"})).toBeTruthy();
 });
 it("represents loading, unavailable and missing price without zeros",async()=>{
  stub(null);render(<StockCoach revision={0}/>);
  expect(screen.getByRole("status").textContent).toMatch(/Loading/);
  expect(await screen.findByRole("alert")).toBeTruthy();
  cleanup();stub(research,null);render(<StockCoach revision={0}/>);
  fireEvent.click(await screen.findByRole("button",{name:/UNMATCHED/}));
  const detail=screen.getByRole("article",{name:"Selected stock"});
  expect(within(detail).getByText("Current price unavailable")).toBeTruthy();
  expect(within(detail).queryByText("₹0")).toBeNull();
  expect(within(detail).getByText("Verified price history is unavailable.")).toBeTruthy();
 });
 it("opens the existing settings for a missing capital mandate",async()=>{
  stub();render(<StockCoach revision={0}/>);
  fireEvent.click(await screen.findByText("Cash and risk limits"));
  fireEvent.click(screen.getByRole("button",{name:"Configure capital mandate"}));
  expect(await screen.findByRole("heading",{name:/owner capital|capital mandate|background capital/i})).toBeTruthy();
 });
});
