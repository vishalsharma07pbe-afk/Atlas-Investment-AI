/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import PortfolioDoctor from "./PortfolioDoctor";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe("portfolio doctor",()=>{
 it("automatically displays holding risks without requesting evidence input",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-24T10:00:00Z",holding_count:1,attention_count:1,data_gap_count:1,notice:"Research only",holdings:[{id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"REVIEW_REQUIRED",weight_percent:100,recorded_return_percent:-20,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:["Review concentration."],missing_evidence:["No history"]}]})})));
  render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
  expect(await screen.findByText("Review concentration.")).toBeTruthy();
  expect(screen.getByText("TEST",{selector:"strong"})).toBeTruthy();
  expect(screen.getByText("Needs review")).toBeTruthy();
  expect(fetch).toHaveBeenCalledWith("/api/v1/portfolio/review",expect.objectContaining({cache:"no-store"}));
 });
 it("shows an explicit failure instead of claiming portfolio health",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:false})));
  render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
  expect(await screen.findByRole("alert")).toBeTruthy();
 });
});

it("renders exact-scheme history and local-only company review without a manual research call",async()=>{
 const base={status:"MONITOR",weight_percent:50,recorded_return_percent:10,evidence_date:"2026-11-23",history_count:50,change_20_observations_percent:1,recent_peak_change_percent:0,findings:[],missing_evidence:[]};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-24T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[
 {...base,id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",thesis_evidence:{status:"EVIDENCE_AVAILABLE",company_evidence:null,news_evidence:null,ai_status:"AVAILABLE",ai_review:{provider:"OLLAMA",findings:[{statement:"Sector comparison needs further evidence.",evidence_ids:["LIMITS"]}],notice:"Local commentary"}}},
 {...base,id:2,symbol:"123456",asset_type:"MUTUAL_FUND",exchange:null,fund_history_evidence:{scheme_name:"Example exact scheme",nav:100,nav_date:"2026-11-23",cagr_3y_percent:12,drawdown_3y_percent:-10,sources:["AMFI","MFAPI"],notice:"Historical only"}}
 ]})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 fireEvent.click(await screen.findByRole("button",{name:"TEST"}));
 fireEvent.click(await screen.findByRole("button",{name:"Company thesis & local AI review"}));
 expect(await screen.findByText("Local AI · OLLAMA")).toBeTruthy();
 expect(screen.getByText(/Sector comparison needs further evidence/)).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 fireEvent.click(await screen.findByRole("button",{name:"Example exact scheme"}));
 fireEvent.click(await screen.findByRole("button",{name:"Exact scheme historical evidence"}));
 expect(screen.getByText(/Example exact scheme · NAV/)).toBeTruthy();
 expect(screen.getByText("+12.00%")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows the recorded SIP cash comparison when the owner has no holdings",async()=>{
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-12-02T03:45:00Z",holding_count:0,
  attention_count:0,data_gap_count:0,notice:"Research only",holdings:[],sip_comparison:{status:"RECORDED_SIP_ALTERNATIVES",items:[
   {scheme_code:123456,scheme_name:"Example saved SIP",next_installment:"2026-12-08",monthly_installment:1000,
    twelve_installments:12000,status:"MATCHED_OFFICIAL_NAV_REPLAY",redirect_scheme_name:"Comparison fund",
    historical_replay:{firstPurchase:"2025-12-08",lastValuation:"2026-11-30",continuingValue:12400,
     redirectingValue:12200,cashValue:12000,modeledPurchaseDuty:0.60}}
  ]}})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("Compare recorded SIP installments")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"Compare recorded SIP installments"}));
 expect(screen.getByText(/Redirect future installments to Comparison fund/)).toBeTruthy();
 expect(screen.getByText(/switch or redemption requires separate lot, tax and exit-load evidence/)).toBeTruthy();
});

it("prioritizes thesis review prompts and explains evidence gaps automatically",async()=>{
 const base={status:"MONITOR",asset_type:"EQUITY",exchange:"NSE",weight_percent:10,recorded_return_percent:2,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const summary={status:"REVIEW_EVIDENCE",risks:[],observations:[],review_prompts:[{statement:"P/E 25.00 vs sector 15.00.",source:"Upstox provider ratios"}],gaps:["Official filings unverified."],notice:"Partial research synthesis."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-24T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,thesis_review_count:1,notice:"Research only",holdings:[
 {...base,id:1,symbol:"FIRST"},
 {...base,id:2,symbol:"REVIEW",thesis_summary:summary}
 ]})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 fireEvent.click(await screen.findByRole("button",{name:"Investment research summary"}));
 expect(await screen.findByText(/P\/E 25.00 vs sector 15.00/)).toBeTruthy();
 expect(screen.getByText("Upstox provider ratios",{exact:false})).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name: /Unverified or missing evidence/}));
 expect(screen.getByText("Official filings unverified.")).toBeTruthy();
 expect(screen.getAllByRole("article")[0].textContent).toContain("REVIEW");
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("automatically displays partial diversification coverage and missing adjusted history",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const diversification={status:"PARTIAL_COVERAGE",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:1,top_three_resolved_weight_percent:100,asset_exposure:[{label:"EQUITY",weight_percent:100}],direct_equity_sector_exposure:[{label:"Unknown",weight_percent:100}],fund_category_exposure:[],sector_coverage_percent:0,fund_category_coverage_percent:null,review_prompts:["Complete missing classification."],notice:"Underlying fund exposure unknown."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-24T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],diversification,equity_correlation:{status:"UNAVAILABLE",comparable_pairs:0,attempted_pairs:0,pairs:[],notice:"Adjusted prices required."}})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Diversification & concentration"})).toBeTruthy();
 expect(screen.getByText("Complete missing classification.")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"Historical equity correlation"}));
 expect(screen.getByText("Comparable adjusted return history unavailable.")).toBeTruthy();
 expect(screen.getByText("Partial classification or pricing coverage.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows portfolio research context without promoting historical watches into recommendations",async()=>{
 const holding={id:1,symbol:"HELD",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const opportunity_context={status:"WATCH_CONTEXT_AVAILABLE",held_excluded_count:1,ready_sections:["NSE","LARGE_CAP"],blocked_sections:["BSE"],notice:"Research only.",equities:[{isin:"INE009A01021",symbol:"WATCH",exchange:"NSE",horizon:"LONG_TERM",as_of:"2026-11-23",sector:"energy",sector_weight_percent:55,context:"EXISTING_SECTOR_CONCENTRATION",identity_status:"NO_EXACT_HELD_IDENTITY_MATCH",adjustment_status:"RAW_UNADJUSTED",blockers:["FUNDAMENTALS_NOT_VERIFIED"]}],funds:[{scheme_code:"123456",name:"Example fund",category:"LARGE_CAP",as_of:"2026-11-23",cagr_3y_percent:12,drawdown_3y_percent:-20,context:"EXISTING_FUND_CATEGORY",identity_status:"NO_EXACT_HELD_IDENTITY_MATCH"}]};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-24T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],opportunity_context})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Research beyond your recorded holdings"})).toBeTruthy();
 expect(screen.getByText("WATCH · NSE")).toBeTruthy();
 expect(screen.getByText("Example fund")).toBeTruthy();
 expect(screen.getByText(/Not buy recommendations/)).toBeTruthy();
 expect(screen.getByText(/fundamentals not verified/)).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows a compact risk-first summary without loading detailed research panels",async()=>{
 const base={asset_type:"EQUITY",exchange:"NSE",weight_percent:10,recorded_return_percent:2,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,missing_evidence:[]};
 const holdings=[{...base,id:1,symbol:"MONITOR",status:"MONITOR",findings:[]},{...base,id:2,symbol:"RISK",status:"REVIEW_REQUIRED",findings:["Review recorded loss."]}];
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({holding_count:2,attention_count:1,data_gap_count:0,generated_at:"2026-11-24T10:00:00Z",holdings})})));
 render(<PortfolioDoctor compact revision={0} onSettings={()=>{}} onOpenPortfolio={()=>{}}/>);
 expect(await screen.findByText("Review recorded loss.")).toBeTruthy();
 expect(screen.getByText("RISK")).toBeTruthy();
 expect(screen.queryByText("MONITOR")).toBeNull();
 expect(screen.getByRole("button",{name:"Open full review"})).toBeTruthy();
 expect(screen.queryByText("Company thesis & local AI review")).toBeNull();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("surfaces newly reported financial deterioration ahead of unchanged holdings",async()=>{
 const base={status:"MONITOR",asset_type:"EQUITY",exchange:"NSE",weight_percent:10,recorded_return_percent:2,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,thesis_changed_count:1,notice:"Research only",holdings:[
 {...base,id:1,symbol:"FIRST"},
 {...base,id:2,symbol:"DETERIORATION",thesis_changes:[{metric:"NET_PROFIT",previous_period:"March 2025",current_period:"March 2026",previous_direction:"IMPROVING",current_direction:"DECLINING",observed_at:"2026-11-25T10:00:00Z"}]}
 ]})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("Recently observed financial direction changes")).toBeTruthy();
 expect(screen.getByText(/March 2025 \(improving\) → March 2026 \(declining\)/)).toBeTruthy();
 expect(screen.getAllByRole("article")[0].textContent).toContain("DETERIORATION");
 expect(screen.getByText("Needs review")).toBeTruthy();
});

it("shows exact held fund secondary disclosures and composition without a recommendation ranking",async()=>{
 const holding={id:1,symbol:"118955",asset_type:"MUTUAL_FUND",exchange:null,status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[],fund_thesis_evidence:{
 status:"SECONDARY_REPORTED_EVIDENCE",notice:"Not independently verified.",disclosure:{scheme_name:"Held Example Fund",source:"TIGZIG_AMFI_DERIVED",plan:"REGULAR",ter_percent:1.4,riskometer:"VERY_HIGH"},portfolio:{portfolio_date:"2026-10-31",source:"TIGZIG_AMC_DERIVED",exact_listed_equity_weight_percent:90,top_10_exact_equity_weight_percent:40,top_holdings:[{isin:"INE002A01018",name:"Example Company",weight_percent:10}],underlying_research:{status:"REPORTED_HISTORICAL_DRIVERS_ONLY",annual_statement_weight_percent:60,deterioration_review_weight_percent:25,notice:"Historical only."},notice:"Reported composition."}}};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding]})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 fireEvent.click(await screen.findByRole("button",{name:"Fund disclosures and portfolio quality"}));
 expect(await screen.findByText("Held Example Fund · REGULAR")).toBeTruthy();
 expect(screen.getByText(/1.40%/)).toBeTruthy();
 expect(screen.getByText(/Underlying deterioration observations: 25.00%/)).toBeTruthy();
 expect(screen.getByText(/Example Company · 10.00%/)).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("prioritizes dated fund disclosure changes and does not treat lower fees as recovery",async()=>{
 const base={asset_type:"MUTUAL_FUND",exchange:null,status:"MONITOR",weight_percent:50,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const change={metric:"TER",previousDate:"2026-11-24",currentDate:"2026-11-25",previousValue:"0.7",currentValue:"0.9",attention:"REVIEW",observedAt:"2026-11-25T10:00:00Z"};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,fund_thesis_changed_count:2,fund_thesis_attention_count:1,notice:"Research only",holdings:[
 {...base,id:1,symbol:"LOWERFEE",fund_thesis_changes:[{...change,previousValue:"0.9",currentValue:"0.7",attention:"OBSERVE"}]},
 {...base,id:2,symbol:"HIGHERFEE",fund_thesis_changes:[change]}
 ]})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("HIGHERFEE",{selector:"strong"})).toBeTruthy();
 expect(screen.getAllByRole("article")[0].textContent).toContain("HIGHERFEE");
 expect(screen.getByText(/0.7% \(2026-11-24\) → 0.9% \(2026-11-25\)/)).toBeTruthy();
 expect(screen.getByText(/Review required. Secondary reported evidence/)).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"LOWERFEE"}));
 expect(screen.getByText(/Observation only. Secondary reported evidence/)).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"HIGHERFEE"}));
 expect(screen.getByText("Needs review")).toBeTruthy();
});

it("prioritizes recent quarterly ownership declines without implying trades",async()=>{
 const base={asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:50,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const change={category:"promoters",previousDate:"2026-06-30",currentDate:"2026-09-30",previousPercent:50,currentPercent:48,changePp:-2,attention:"REVIEW",observedAt:"2026-11-25T10:00:00Z"};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,ownership_changed_count:1,ownership_attention_count:1,notice:"Research only",holdings:[
 {...base,id:1,symbol:"UNCHANGED"},
 {...base,id:2,symbol:"OWNERSHIP",ownership_changes:[change]}
 ]})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("Recently observed quarterly ownership changes")).toBeTruthy();
 expect(screen.getAllByRole("article")[0].textContent).toContain("OWNERSHIP");
 expect(screen.getByText(/50.00% \(2026-06-30\) → 48.00% \(2026-09-30\)/)).toBeTruthy();
 expect(screen.getByText(/not proof of trades/)).toBeTruthy();
});

it("surfaces portfolio-level benchmark lag without requiring a flagged individual holding",async()=>{
 const holding={id:1,symbol:"EXAMPLE",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:2,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],
 portfolio_level_risk:{benchmark_status:"COMPARABLE_PRICE_REFERENCE",concentration_status:"INSUFFICIENT_EVIDENCE",sector_status:"INSUFFICIENT_EVIDENCE",attention:[{kind:"BENCHMARK_RELATIVE_LAG",label:"13-week lag versus NIFTY 50 price index",value:-6,threshold:-5,unit:"PP",evidenceThrough:"2026-11-25"}],notice:"Price reference, not TRI."}})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("Portfolio-level risk monitoring")).toBeTruthy();
 expect(screen.getByText("-6.00 pp")).toBeTruthy();
 expect(screen.getByText("Price reference, not TRI.")).toBeTruthy();
});

it("displays automatic allocation alternatives without manual targets or extra requests",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const allocation_research={status:"HYPOTHETICAL_SCENARIOS_AVAILABLE",recorded_value:1000,current_largest_percent:100,current_top_three_percent:100,single_identity_review_threshold_percent:25,top_three_review_threshold_percent:60,scenarios:[{hypotheticalNewIdentities:5,additionalCapital:3000,equalNewInvestmentAmount:600,projectedLargestPercent:25,projectedTopThreePercent:55,hypotheticalRedistributedCapital:750,redistributedPercent:75}],notice:"Before fees, taxes and execution constraints."};
 const diversification={status:"CLASSIFIED_PRICED_HOLDINGS",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:1,top_three_resolved_weight_percent:100,asset_exposure:[],direct_equity_sector_exposure:[],fund_category_exposure:[],sector_coverage_percent:100,fund_category_coverage_percent:null,review_prompts:[],notice:"Recorded prices.",allocation_research};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],diversification})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Automatic allocation research"})).toBeTruthy();
 expect(screen.getByText("₹3,000")).toBeTruthy();
 expect(screen.getByText("₹750 (75.00%)")).toBeTruthy();
 expect(screen.getByText("25.00% / 55.00%")).toBeTruthy();
 expect(screen.getByText("Before fees, taxes and execution constraints.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("displays independent automatic exposure stress results and withheld scenarios",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const exposure_stress={status:"PARTIAL_SCENARIO_COVERAGE",recorded_value:1000,scenarios:[{kind:"DIRECT_EQUITY_SELL_OFF",title:"Direct equity sell-off",shocks:[{exposure:"DIRECT_EQUITY",label:"Direct equity",assumedChangePercent:-20,recordedExposure:1000,valueChange:-200}],changeAmount:-200,changePercent:-20,stressedValue:800}],withheld:["SECTOR_SHOCK_REQUIRES_COMPLETE_DIRECT_EQUITY_CLASSIFICATION"],notice:"Not a forecast."};
 const diversification={status:"PARTIAL_COVERAGE",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:1,top_three_resolved_weight_percent:100,asset_exposure:[],direct_equity_sector_exposure:[],fund_category_exposure:[],sector_coverage_percent:0,fund_category_coverage_percent:null,review_prompts:[],notice:"Recorded prices.",exposure_stress};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],diversification})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Automatic portfolio stress research"})).toBeTruthy();
 expect(screen.getByText("Direct equity sell-off")).toBeTruthy();
 expect(screen.getByText("₹800")).toBeTruthy();
 expect(screen.getByText("Largest sector scenario requires complete direct-equity sector classification.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows mapped combined equity exposure and same-date overlap without extra API calls",async()=>{
 const holding={id:1,symbol:"123456",asset_type:"MUTUAL_FUND",exchange:null,status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const look_through={status:"DATED_PARTIAL_EQUITY_EXPOSURE_ESTIMATE",portfolio_date:"2026-10-31",risk_observation_count:3,sector_status:"PARTIAL_CLASSIFIED_EXPOSURE",sector_classified_portfolio_percent:59,sector_unclassified_mapped_value:280,sector_count:1,sector_review_count:1,sector_exposures:[{sector:"energy",directValue:200,indirectValue:390,estimatedValue:590,portfolioPercent:59,reviewConcentration:true}],sector_notice:"Whole recorded portfolio denominator.",matched_fund_value_percent:100,mapped_portfolio_percent:87,unmodeled_value:130,matched_scheme_count:2,mapped_equity_count:2,overlap_pair_count:1,exposures:[{isin:"INE002A01018",directValue:200,indirectValue:390,estimatedValue:590,portfolioPercent:59,contributingSchemes:2}],overlap_pairs:[{schemeA:"123456",schemeB:"123457",sameUnderlyingFund:false,commonEquities:2,sharedWeightPercent:50,coverageA:80,coverageB:90}],notice:"Dated secondary disclosures."};
 const diversification={status:"PARTIAL_COVERAGE",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:1,top_three_resolved_weight_percent:100,asset_exposure:[],direct_equity_sector_exposure:[],fund_category_exposure:[],sector_coverage_percent:0,fund_category_coverage_percent:100,review_prompts:[],notice:"Recorded prices.",look_through};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],diversification})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Combined equity exposure and fund overlap"})).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:/Largest combined equity exposures/}));
 expect(screen.getByText("₹590")).toBeTruthy();
 expect(screen.getByText("59.00%")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 fireEvent.click(await screen.findByRole("button",{name:/Same-date fund overlap/}));
 
 expect(screen.getByText("50.00%")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText("Dated secondary disclosures.")).toBeTruthy();
 expect(screen.getByText("3 hidden concentration or high overlap review observations.")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:/Combined sector exposure/}));
 expect(screen.getByText("energy · Review")).toBeTruthy();
 expect(screen.getByText("1 sectors exceed the illustrative 40% portfolio review threshold.")).toBeTruthy();
 expect(screen.getByText("Whole recorded portfolio denominator.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows historical fixed-weight alternatives and observed variability automatically",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const historical_allocation={status:"HISTORICAL_COMPARISON_AVAILABLE",observations:60,cost_sensitivity:{status:"ILLUSTRATIVE_COST_SENSITIVITY",basis_points_per_side:[10,50,100],scenarios:[{label:"EQUAL_WEIGHTS",purchaseNotional:300,saleNotional:300,grossNotional:600,additionalCashBeforeCost:0,estimates:[{basisPointsPerSide:50,hypotheticalCost:3,costPercentOfRecordedValue:0.3,additionalCashIncludingCost:3}]}],notice:"Hypothetical transaction charges."},chronological_validation:{status:"CONDITIONAL_HOLDOUT_AVAILABLE",selection_count:40,holdout_count:20,selection_from:"2026-09-01",selection_through:"2026-10-11",holdout_from:"2026-10-11",holdout_through:"2026-10-31",selected_kind:"EQUAL_WEIGHTS",comparison:"HIGHER_OBSERVED_HOLDOUT_VARIABILITY",holdout_volatility_difference_pp:0.48,metrics:[{kind:"EQUAL_WEIGHTS",selectionVolatilityPercent:0.4,holdoutVolatilityPercent:1.3,holdoutMeanPercent:0.02}],notice:"Conditional on current holdings, not a point-in-time backtest."},first_date:"2026-10-15",last_date:"2026-11-24",lowest_observed_variability:"EQUAL_WEIGHTS",alternatives:[{kind:"EQUAL_WEIGHTS",sampleMeanPercent:0.12,sampleVolatilityPercent:0.82,largestWeightPercent:50,oneWayTurnoverPercent:30,weights:[{isin:"INE002A01018",symbol:"TEST",weightPercent:50}]}],notice:"In-sample only."};
 const diversification={status:"CLASSIFIED_PRICED_HOLDINGS",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:1,top_three_resolved_weight_percent:100,asset_exposure:[],direct_equity_sector_exposure:[],fund_category_exposure:[],sector_coverage_percent:100,fund_category_coverage_percent:null,review_prompts:[],notice:"Recorded prices."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],diversification,equity_correlation:{status:"AVAILABLE",historical_allocation,notice:"Adjusted history."}})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Historical allocation alternatives"})).toBeTruthy();
 expect(screen.getByText("0.82%")).toBeTruthy();
 expect(screen.getByText("30.00%")).toBeTruthy();
 expect(screen.getByText("In-sample only.")).toBeTruthy();
 expect(screen.getByText("One-time transaction cost sensitivity")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"One-time transaction cost sensitivity"}));
 expect(screen.getByText("₹600")).toBeTruthy();
 expect(screen.getByText("0.3000%")).toBeTruthy();
 expect(screen.getByText("Hypothetical transaction charges.")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText("Chronological allocation validation")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"Chronological allocation validation"}));
 expect(screen.getByText(/higher observed holdout variability/)).toBeTruthy();
 expect(screen.getByText("Conditional on current holdings, not a point-in-time backtest.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("renders mixed stock and fund allocation comparisons with their NAV sources",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:80,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const cross_asset_allocation={status:"HISTORICAL_COMPARISON_AVAILABLE",observations:40,first_date:"2026-10-15",last_date:"2026-11-24",equity_identity_count:1,fund_identity_count:1,nav_sources:{"AMFI:123456":"MFAPI"},lowest_observed_variability:"EQUAL_WEIGHTS",alternatives:[{kind:"EQUAL_WEIGHTS",sampleMeanPercent:0.11,sampleVolatilityPercent:0.72,largestWeightPercent:50,oneWayTurnoverPercent:30,weights:[{identity:"INE002A01018",symbol:"TEST",weightPercent:50},{identity:"AMFI:123456",symbol:"123456",weightPercent:50}]}],notice:"Mixed sample only."};
 const diversification={status:"CLASSIFIED_PRICED_HOLDINGS",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:2,top_three_resolved_weight_percent:100,asset_exposure:[],direct_equity_sector_exposure:[],fund_category_exposure:[],sector_coverage_percent:100,fund_category_coverage_percent:100,review_prompts:[],notice:"Recorded prices."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding,{...holding,id:2,symbol:"123456",asset_type:"MUTUAL_FUND",exchange:null,weight_percent:20}],diversification,equity_correlation:{status:"UNAVAILABLE",cross_asset_allocation,notice:"Adjusted history."}})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Mixed stock and fund allocation alternatives"})).toBeTruthy();
 expect(screen.getByText("0.72%")).toBeTruthy();
 expect(screen.getByText(/NAV history sources: AMFI:123456 · MFAPI/)).toBeTruthy();
 expect(screen.getByText("Mixed sample only.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows provisional recorded acquisition dates and reconciliation gaps",async()=>{
 const base={status:"MONITOR",weight_percent:50,recorded_return_percent:10,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const holdings=[{...base,id:1,symbol:"LOTTEST",asset_type:"EQUITY",exchange:"NSE"},{...base,id:2,symbol:"MISSING",asset_type:"EQUITY",exchange:"NSE"}];
 const sale_research={status:"SCENARIO_RESEARCH_AVAILABLE",scenarios:[
  {scope:"DIRECT_EQUITY_ALLOCATION",kind:"EQUAL_WEIGHTS",status:"PROVISIONAL_SALE_EVIDENCE",grossProceeds:300,provisionalOpenCost:180,grossGainOrLoss:120,taxReference:{status:"CONDITIONAL_REFERENCE_ONLY",taxYear:"2026-27",shortPositiveGains:20,shortGrossLosses:0,longPositiveGains:100,longGrossLosses:0,baseTaxIfFullThresholdUnused:4,baseTaxIfThresholdAlreadyUsed:16.5,withheld:[]},sales:[{identity:"INE002A01018",symbol:"LOTTEST",assetType:"EQUITY",hypotheticalQuantity:3,grossProceeds:300,provisionalOpenCost:180,grossGainOrLoss:120,youngestCalendarDays:100,oldestCalendarDays:400}],withheld:[]},
  {scope:"CONCENTRATION_REDISTRIBUTION",kind:"5 new identities",status:"INSUFFICIENT_SALE_EVIDENCE",grossProceeds:null,provisionalOpenCost:null,grossGainOrLoss:null,taxReference:{status:"INSUFFICIENT_SALE_EVIDENCE",taxYear:"2026-27",withheld:["Missing tax evidence"]},sales:[],withheld:["MISSING: reconciled journal acquisition lots required"]}],notice:"No actual tax liability estimate."};
 const journal_lot_reconciliation={status:"PARTIAL_JOURNAL_RECONCILIATION",reconciled_count:1,holdings:[
  {symbol:"LOTTEST",assetType:"EQUITY",status:"PROVISIONAL_JOURNAL_RECONCILED",recordedQuantity:2,journalQuantity:2,recordedCost:200,journalOpenCost:200,openLots:[{acquired:"2025-10-21",quantity:2,unitPrice:100,calendarDaysHeld:400}]},
  {symbol:"MISSING",assetType:"EQUITY",status:"NO_RECORDED_TRADES",recordedQuantity:3,journalQuantity:null,recordedCost:300,journalOpenCost:null,openLots:[]}],notice:"Provisional journal evidence, not verified tax lots."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:2,attention_count:0,data_gap_count:0,notice:"Research only",holdings,journal_lot_reconciliation,sale_research})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Recorded acquisition history"})).toBeTruthy();
 expect(screen.getByText("Provisionally reconciled")).toBeTruthy();
 expect(screen.getByText("No recorded trades")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:/LOTTEST · .*provisional open lots/}));
 expect(screen.getByText("2025-10-21")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText("Provisional journal evidence, not verified tax lots.")).toBeTruthy();
 expect(screen.getByRole("heading",{name:"Hypothetical sale gain and loss research"})).toBeTruthy();
 expect(screen.getAllByText("₹120")).toHaveLength(1);
 fireEvent.click(await screen.findByRole("button",{name:/direct equity allocation.*equal weights.*evidence/i}));
 expect(screen.getAllByText("₹120")).toHaveLength(2);
 expect(screen.getByText("100–400")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getAllByText("Withheld")).toHaveLength(3);
 fireEvent.click(await screen.findByRole("button",{name:/concentration redistribution.*evidence/i}));
 expect(screen.getByText("MISSING: reconciled journal acquisition lots required")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText("Conditional listed-equity tax reference")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"Conditional listed-equity tax reference"}));
 expect(screen.getByText("₹16.5")).toBeTruthy();
 expect(screen.getByText(/Missing tax evidence/)).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows conditional current fund exit loads and withholds unsupported scenario totals",async()=>{
 const holding={id:1,symbol:"123456",asset_type:"MUTUAL_FUND",exchange:null,status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const fund_exit_load_research={status:"FUND_EXIT_LOAD_RESEARCH",scenarios:[{scope:"CONCENTRATION_REDISTRIBUTION",kind:"5 new identities",status:"INCOMPLETE_EXIT_LOAD_EVIDENCE",hypotheticalFundExitLoad:null,funds:[{schemeCode:"123456",status:"CONDITIONAL_CURRENT_TERMS",disclosureDate:"2026-10-31",disclosureText:"1% if redeemed on or before 365 days from the date of allotment. Nil thereafter.",hypotheticalLoad:4,proceedsAfterLoad:796,reason:null},{schemeCode:"654321",status:"EXIT_LOAD_WITHHELD",disclosureDate:"2026-10-31",disclosureText:"Unknown terms",hypotheticalLoad:null,proceedsAfterLoad:null,reason:"Complex or incomplete terms require official scheme review."}]}],notice:"Current secondary terms only."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],fund_exit_load_research})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Conditional fund exit-load research"})).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:/concentration redistribution · 5 new identities · Withheld/}));
 expect(screen.getByText("₹796")).toBeTruthy();
 expect(screen.getByText("Complex or incomplete terms require official scheme review.")).toBeTruthy();
 expect(screen.getAllByText("Withheld")).toHaveLength(2);
 expect(screen.getByText("Current secondary terms only.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows combined funding components without treating unknown fund tax as zero",async()=>{
 const holding={id:1,symbol:"123456",asset_type:"MUTUAL_FUND",exchange:null,status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const rebalancing_funding={status:"FUNDING_COMPARISONS_AVAILABLE",comparisons:[{scope:"MIXED_ALLOCATION",kind:"EQUAL_WEIGHTS",status:"PARTIAL_COMPONENTS",purchaseNotional:10000,saleNotional:10000,additionalCashBeforeCost:0,conditionalExitLoad:25,conditionalTaxIfThresholdUnused:null,conditionalTaxIfThresholdUsed:null,estimates:[{basisPointsPerSide:50,transactionCost:100,additionalCashIncludingTransactionCost:100,additionalCashWithKnownExitLoad:125,conditionalCashIfThresholdUnused:null,conditionalCashIfThresholdUsed:null}],evidenceGaps:["Fund tax classification and applicable acquisition-specific treatment are not verified."]}],notice:"Conditional funding only."};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],rebalancing_funding})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Combined rebalancing funding research"})).toBeTruthy();
 expect(screen.getByText("₹125")).toBeTruthy();
 expect(screen.getByText("Unavailable / Unavailable")).toBeTruthy();
 expect(screen.getByText(/Fund tax classification and applicable acquisition-specific treatment/)).toBeTruthy();
 expect(screen.getByText("Conditional funding only.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("shows automatic no-sale monthly contribution research without asking for a budget",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"MONITOR",weight_percent:100,recorded_return_percent:1,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[]};
 const monthly_contribution_research={status:"MONTHLY_ILLUSTRATIONS_AVAILABLE",plans:[{kind:"NEW_DISTINCT_IDENTITIES",months:12,hypotheticalNewIdentities:5,monthlyContribution:250,totalContribution:3000,monthlyChargeAt50Bps:1.25,monthlyCashAt50Bps:251.25,midpointLargestPercent:40,midpointTopThreePercent:64,finalLargestPercent:25,finalTopThreePercent:55,meetsIllustrativeLimits:true,allocations:[{identity:"HYPOTHETICAL:1",label:"New identity 1",monthlyAmount:50}]}],notice:"No assumed budget."};
 const diversification={status:"CLASSIFIED_PRICED_HOLDINGS",unpriced_count:0,unresolved_identity_count:0,resolved_identity_count:1,top_three_resolved_weight_percent:100,asset_exposure:[],direct_equity_sector_exposure:[],fund_category_exposure:[],sector_coverage_percent:100,fund_category_coverage_percent:100,review_prompts:[],notice:"Recorded prices.",monthly_contribution_research};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-25T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:0,notice:"Research only",holdings:[holding],diversification})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByRole("heading",{name:"Automatic monthly contribution research"})).toBeTruthy();
 expect(screen.getByText("₹251.25")).toBeTruthy();
 expect(screen.getByText(/25.0000% \/ 55.0000% · Within illustrative limits/)).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"5 hypothetical new identities · monthly breakdown"}));
 expect(screen.getByText("New identity 1: ₹50")).toBeTruthy();
 expect(screen.getByText("No assumed budget.")).toBeTruthy();
 expect(fetch).toHaveBeenCalledTimes(1);
});

it("prioritizes non-price business evidence in the compact summary",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"REVIEW_REQUIRED",weight_percent:10,recorded_return_percent:-15,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:["Recorded loss"],missing_evidence:[],thesis_summary:{status:"REVIEW_EVIDENCE",risks:[{statement:"Recorded loss",source:"Local portfolio review"}],review_prompts:[{statement:"Reported operating cash flow fell between matched annual periods.",source:"Dated company statements"}],observations:[],gaps:["Official filing unverified"],notice:"Partial research"}};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({holding_count:1,attention_count:1,data_gap_count:1,generated_at:"2026-11-24T10:00:00Z",holdings:[holding]})})));
 render(<PortfolioDoctor compact revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("Reported operating cash flow fell between matched annual periods.")).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:"Review holding"}));
 fireEvent.click(await screen.findByRole("button",{name:"Evidence"}));
 expect(screen.getByText(/Dated company statements/)).toBeTruthy();
 fireEvent.click(await screen.findByRole("button",{name:/Unverified or missing evidence/}));
 expect(screen.getByText("Official filing unverified")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText("Business evidence review")).toBeTruthy();
 expect(screen.queryByText("Next research step")).toBeNull();
 expect(screen.queryByText("Recorded loss")).toBeNull();
});

it("renders the evidence-gated score and synthesis without a recommendation",async()=>{
 const holding={id:1,symbol:"TEST",asset_type:"EQUITY",exchange:"NSE",status:"EVIDENCE_GAP",weight_percent:null,recorded_return_percent:null,evidence_date:null,history_count:0,change_20_observations_percent:null,recent_peak_change_percent:null,findings:[],missing_evidence:[],reassessment:{status:"SCORE_WITHHELD",score:null,review_state:"COLLECT_EVIDENCE",methodology:"HELD_EQUITY_DIRECTIONAL_1",components:[{factor:"QUARTERLY_REVENUE_YOY",weight:25,points:null}],missing_factors:["QUARTERLY_REVENUE_YOY"],notice:"Not a rating."}};
 vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({generated_at:"2026-11-24T10:00:00Z",holding_count:1,attention_count:0,data_gap_count:1,notice:"Research only",holdings:[holding],portfolio_reassessment:{status:"EVIDENCE_INCOMPLETE",holding_count:1,scored_count:0,reassess_count:0,evidence_needed_count:1,monitor_count:0,notice:"Research only."}})})));
 render(<PortfolioDoctor revision={0} onSettings={()=>{}}/>);
 expect(await screen.findByText("Portfolio research synthesis")).toBeTruthy();
 expect(screen.getByText("Preliminary holding research score: Withheld")).toBeTruthy();
});
