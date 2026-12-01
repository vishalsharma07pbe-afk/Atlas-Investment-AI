import {describe,expect,it} from "vitest";
import {checkedJournalCash,checkedRealizedJournal,checkedResearchContext,checkedSips,financeIntent,portfolioContext,sipContext,type HoldingInput,type PortfolioInput} from "./financialContext";
const now=new Date("2026-12-01T10:00:00Z");
const holdings:HoldingInput[]=[{id:1,symbol:"SYNTHETIC",asset_type:"EQUITY",invested:1000,market_value:1100,unrealized_pnl:100,price_as_of:"2026-11-30T10:00:00Z"},{id:2,symbol:"SYNTHETIC FUND",asset_type:"MUTUAL_FUND",invested:2000,market_value:1900,unrealized_pnl:-100,price_as_of:"2026-11-30T10:00:00Z"}];
const summary:PortfolioInput={holdingCount:2,invested:3000,pricedMarketValue:3000,pricedUnrealizedPnl:0,unpricedHoldings:0,valuationComplete:true};
const plans=[{id:"synthetic",scheme_code:123,scheme_name:"SYNTHETIC FUND",monthly_amount:2500,next_installment_date:"2026-12-05",active:true},{id:"paused",scheme_code:456,scheme_name:"OTHER FUND",monthly_amount:5000,next_installment_date:"2026-12-02",active:false}];
describe("unified financial context",()=>{
 it("reuses existing holdings without changing their source or confusing planned contributions with wealth",()=>{
  const before=JSON.stringify(holdings);
  const p=portfolioContext(holdings,summary,false,now);
  expect(p).toMatchObject({state:"ready",value:{marketPaise:300000,costPaise:300000,unrealizedPaise:0,allocation:{equity:110000,fund:190000}}});
  expect(sipContext({state:"ready",value:checkedSips(plans)})).toMatchObject({monthlyPaise:250000,next:"2026-12-05"});
  expect(JSON.stringify(holdings)).toBe(before);
 });
 it("does not substitute zero for unavailable sources or partial valuations",()=>{
  expect(portfolioContext([],null,false,now)).toEqual({state:"loading"});
  expect(portfolioContext(holdings,summary,true,now)).toEqual({state:"unavailable"});
  expect(portfolioContext(holdings,{...summary,pricedMarketValue:4000},false,now)).toEqual({state:"unavailable"});
  const partial=[holdings[0],{...holdings[1],market_value:null,unrealized_pnl:null}];
  expect(portfolioContext(partial,{...summary,pricedMarketValue:1100,pricedUnrealizedPnl:100,unpricedHoldings:1,valuationComplete:false},false,now)).toMatchObject({state:"ready",value:{marketPaise:null,unrealizedPaise:null,allocation:null,unpriced:1}});
  expect(sipContext({state:"unavailable"})).toBeNull();
  expect(sipContext({state:"ready",value:[]})).toMatchObject({monthlyPaise:0,next:null});
 });
 it("flags stale values and rejects duplicate or malformed records",()=>{
  expect(portfolioContext(holdings,summary,false,new Date("2026-12-20T10:00:00Z"))).toMatchObject({state:"ready",value:{freshness:"stale_or_missing"}});
  expect(portfolioContext([holdings[0],holdings[0]],summary,false,now)).toEqual({state:"unavailable"});
  expect(()=>checkedSips([plans[0],plans[0]])).toThrow();
  expect(()=>checkedSips([{...plans[0],next_installment_date:"2026-02-30"}])).toThrow();
  expect(()=>checkedSips([{...plans[0],monthly_amount:-1}])).toThrow();
 });
 it("supports bounded read-only intents, never execution",()=>{
  expect(financeIntent("Review my investments")).toBe("investments");
  expect(financeIntent("Review my taxes")).toBe("tax");
  expect(financeIntent("Show my SIPs")).toBe("sip");
  for(const q of ["Buy stock now","Send ₹5000","Read 123456789","email me at a@example.com"])expect(financeIntent(q)).toBeNull();
 });
});

it("reuses only current research counts matched to the active portfolio",()=>{
 const payload={generated_at:now.toISOString(),holding_count:2,holdings:[{id:1},{id:2}],attention_count:1,data_gap_count:2,portfolio_reassessment:{reassess_count:1,evidence_needed_count:1},opportunity_context:{status:"UNAVAILABLE"}};
 expect(checkedResearchContext(payload,[1,2],now)).toMatchObject({attentionCount:1,dataGapCount:2,reassessCount:1,opportunityStatus:"UNAVAILABLE"});
 expect(checkedResearchContext(payload,[1,3],now)).toBeNull();
 expect(checkedResearchContext({...payload,generated_at:"2026-11-20T10:00:00Z"},[1,2],now)).toBeNull();
});

it("checks fiscal-year realized journal totals without treating missing lots as zero",()=>{
 const empty={year:2025,lot_count:0,cost:null,proceeds:null,gains:null,losses:null,net:null};
 const sale={year:2026,lot_count:2,cost:1000,proceeds:1100,gains:200,losses:100,net:100};
 const journal={status:"PROVISIONAL_RECORDED_JOURNAL",covered_identities:1,recorded_identities:1,closed_identities:1,periods:[empty,sale]};
 expect(checkedRealizedJournal(journal,now)).toMatchObject({closed:1,periods:[{netPaise:null},{netPaise:10000}]});
 expect(checkedRealizedJournal({...journal,periods:[empty,{...sale,net:200}]},now)).toBeNull();
 expect(checkedRealizedJournal({...journal,periods:[{...empty,net:0},sale]},now)).toBeNull();
});

it("validates lifetime and older fiscal periods without inferring missing coverage",()=>{
 const empty={year:2025,lot_count:0,cost:null,proceeds:null,gains:null,losses:null,net:null};
 const old={year:2024,lot_count:1,cost:100,proceeds:160,gains:60,losses:0,net:60};
 const sale={year:2026,lot_count:1,cost:100,proceeds:80,gains:0,losses:20,net:-20};
 const lifetime={lot_count:2,cost:200,proceeds:240,gains:60,losses:20,net:40};
 const journal={status:"PARTIAL_RECORDED_JOURNAL",covered_identities:1,recorded_identities:2,closed_identities:1,periods:[old,empty,sale],lifetime};
 expect(checkedRealizedJournal(journal,new Date("2026-11-30T10:00:00Z"))).toMatchObject({lifetime:{netPaise:4000},periods:[{year:2024},{year:2025},{year:2026}]});
 expect(checkedRealizedJournal({...journal,lifetime:{...lifetime,lot_count:3}},new Date("2026-11-30T10:00:00Z"))).toBeNull();
 expect(checkedRealizedJournal({...journal,lifetime:{...lifetime,proceeds:245,gains:65,net:45}},new Date("2026-11-30T10:00:00Z"))).toBeNull();
});

it("checks attributed cash rows and refuses a combined result on partial evidence",()=>{
 const raw={recorded_rows:2,excluded_rows:0,dividend_rows:1,fee_rows:1,dividends:20,fees:5,cash_adjusted_recorded_result:175};
 const realized={status:"PROVISIONAL_RECORDED_JOURNAL" as const,covered:1,recorded:1,closed:1,periods:[],lifetime:{lotCount:1,costPaise:40000,proceedsPaise:56000,gainsPaise:16000,lossesPaise:0,netPaise:16000}};
 expect(checkedJournalCash(raw,realized)).toMatchObject({adjustedPaise:17500,dividendsPaise:2000,feesPaise:500});
 expect(checkedJournalCash({...raw,cash_adjusted_recorded_result:176},realized)).toBeNull();
 expect(checkedJournalCash({...raw,recorded_rows:3,excluded_rows:1},realized)).toBeNull();
 expect(checkedJournalCash(raw,{...realized,status:"PARTIAL_RECORDED_JOURNAL"})).toBeNull();
});
