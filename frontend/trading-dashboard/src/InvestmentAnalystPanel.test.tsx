/** @vitest-environment jsdom */
import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import InvestmentAnalystPanel,{type InvestmentAnalysis} from "./InvestmentAnalystPanel";
import {HoldingDecision,OwnerInvestmentPlan} from "./InvestmentPlan";
afterEach(cleanup);
it("presents supported research, price scenario and navigation without a new scan",()=>{
 const open=vi.fn();
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-11-28",
 stocks:[{id:1,isin:"INE002A01018",symbol:"RELIANCE",exchange:"NSE",as_of:"2026-11-27",close:100,tier:"ADJUSTED_JOINT",horizon:"ELITE",score:80,reasons:["Reported earnings growth"],limitations:["Unverified valuation"],qualified:false,action:"RESEARCH_FOR_ENTRY",price_plan:{reference:100,stop_scenario:96,target_scenario:108,reward_risk:2,notice:"Scenario only"}}],
 funds:[{category:"LARGE_CAP",items:[{identifier:"123456",name:"Test Fund",nav_date:"2026-11-27",score:80,tier:"HISTORICAL_ONLY",action:"WATCH_FOR_CONFIRMATION",reasons:["Historical observation"],limitations:["Future growth not verified"],qualified:false,
   fund_evidence:{benchmark_context:{benchmark:"NIFTY 100 TRI",three_year_difference_pp:1,rolling_outperformance_percent:55,active_volatility_percent:4,
     notice:"Matched weekly observations",matched_weekly_risk:{fund_annualized_volatility_percent:12,benchmark_annualized_volatility_percent:14,beta:.9,
       fund_maximum_drawdown_percent:-24,benchmark_maximum_drawdown_percent:-20,upside_capture:{weeks:60,capture_percent:80}}}}}]}],
 next_steps:["Review current price"],notice:"Research only"};
 render(<InvestmentAnalystPanel report={report} onOpenStock={open} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 expect(screen.getByText("RELIANCE")).toBeTruthy();
 expect(screen.getByText("Illustrative swing risk plan")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Funds"}));
 expect(screen.getByText(/Test Fund/)).toBeTruthy();
 expect(screen.getByText(/Historical peer evidence only/)).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"View fund research"}));
 fireEvent.click(screen.getByRole("button",{name:"Matched benchmark performance"}));
 expect(screen.getByText(/Annualized weekly volatility 12.0% fund, 14.0% benchmark/)).toBeTruthy();
 expect(screen.getByText(/Upside capture 80.0% over 60 matched weeks/)).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);fireEvent.click(screen.getByRole("button",{name:"Stocks"}));
 fireEvent.click(screen.getByRole("button",{name:"Open company research"}));
 expect(open).toHaveBeenCalledWith({id:1,isin:"INE002A01018",symbol:"RELIANCE",exchange:"NSE"});
});
it("shows a conditional owner-local plan",()=>{
 render(<><OwnerInvestmentPlan analysis={{methodology:"OWNER-INVESTMENT-ANALYST-1",scope:"OWNER_LOCAL",status:"CONDITIONAL_PLAN",next_steps:["Review exposure"],action_counts:{},notice:"Research only"}}/><HoldingDecision analysis={{methodology:"OWNER-INVESTMENT-ANALYST-1",action:"REVIEW_REDUCTION",reasons:["Thesis change"],next_move:"Verify official evidence",qualified:false}}/></>);
 expect(screen.getByText("Review exposure")).toBeTruthy();
 expect(screen.getByText("Review potential reduction")).toBeTruthy();
 expect(screen.getByText("Verify official evidence")).toBeTruthy();
});

it("shows a strategy-specific channel exit without calling it a certified target",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-11-28",
 stocks:[{id:1,isin:"INE002A01018",symbol:"RELIANCE",exchange:"NSE",as_of:"2026-11-27",close:100,tier:"MULTI_STRATEGY_RESEARCH",horizon:"RESEARCH",score:null,reasons:["Research match"],limitations:["Not qualified"],qualified:false,action:"WATCH_FOR_CONFIRMATION",price_plan:{reference:100,entry_trigger:99,stop_scenario:96,target_scenario:108,reward_risk:2,channel_exit:94,risk_per_share:4,strategy:"TURTLE_LONG_BREAKOUT",exit_rule:"20_SESSION_LOW_OR_2N_STOP",notice:"No fixed profit target"}}],funds:[],next_steps:[],notice:"Research only"};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 expect(screen.getByText("Illustrative strategy risk plan")).toBeTruthy();
 expect(screen.getByText("Observed channel exit")).toBeTruthy();
 expect(screen.getByText("No fixed profit target")).toBeTruthy();
});

it("shows reported balance dates and official NSE archive leads with valuation still pending",()=>{
 const archive="https://nsearchives.nseindia.in/corporate/filing.pdf";
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-11-28",
 stocks:[{id:1,isin:"INE002A01018",symbol:"RELIANCE",exchange:"NSE",as_of:"2026-11-27",close:100,tier:"MULTI_STRATEGY_RESEARCH",horizon:"RESEARCH",score:null,reasons:[],limitations:[],qualified:false,action:"WATCH_FOR_CONFIRMATION",
   automated_valuation:{status:"AWAITING_EVIDENCE",reason:"PRICE_DATE_CASH_DEBT_BRIDGE_REQUIRED",
      reported_cash_debt_checkpoints:{fiscal_close:{period:"2026-03-31",audit_status:"Audited",cash_cr:115,debt_cr:35,net_debt_cr:-80},
       latest_interim:{period:"2026-09-30",audit_status:"Unaudited",cash_cr:12,debt_cr:33,net_debt_cr:21},reference_date:"2026-11-27",tail_days:58}}}],
 funds:[],next_steps:[],notice:"Research only",source_discovery:{status:"LEADS_AVAILABLE",links:[archive,"https://nseindia.in.example.org/filing.pdf"],notice:"Official document leads"}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"View research"}));
 expect(screen.getByText("Reported cash and debt checkpoints")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Reported cash and debt checkpoints"}));
 expect(screen.getByText("2026-09-30 · unaudited")).toBeTruthy();
 expect(screen.getByText(/latest reported balance by 58 days/)).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText(/Valuation awaiting reviewed changes through the reference price date/)).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);fireEvent.click(screen.getByRole("button",{name:"AI reviews"}));fireEvent.click(screen.getByRole("button",{name:"Validation"}));
 fireEvent.click(screen.getByRole("button",{name:/Official document leads/}));
 expect(screen.getByText(archive).getAttribute("href")).toBe(archive);
 expect(screen.queryByText(/example.org/)).toBeNull();
});

it("shows aggregate annual cash scenarios without a stock recommendation",()=>{
 const archive="https://nsearchives.nseindia.in/corporate/ixbrl/filing.html";
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"NO_SUPPORTED_CANDIDATES",research_date:"2026-11-28",
   stocks:[],funds:[],next_steps:[],notice:"Research only",reported_cash_flow_research:{authorized_annual_filings:3,
     status_counts:{ILLUSTRATIVE_POST_CAPEX_CASH_STREAM:1,NONPOSITIVE_REPORTED_POST_CAPEX_CASH:1},
     notice:"Equity value requires independently reviewed inputs.",items:[{isin:"INE002A01018",period:"2026-03-31",source_url:archive,
       status:"ILLUSTRATIVE_POST_CAPEX_CASH_STREAM",reported_operating_cash_cr:100,reported_gross_capex_cr:20,reported_post_capex_cash_cr:80,
       scenarios:[{case:"BASE",growth_percent:5,discount_percent:12,terminal_growth_percent:3,hypothetical_cash_stream_pv_cr:1000}]}]}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Financials"}));fireEvent.click(screen.getByRole("button",{name:"Official annual cash-flow research"}));
 expect(screen.getByText("2 of 3 authorized annual filings reconciled")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:/INE.*202/}));
 expect(screen.getByText("Cash stream PV (₹ crore)")).toBeTruthy();
 expect(screen.getByText("Reported post-capex cash ₹80 crore")).toBeTruthy();
 expect(screen.getByRole("link",{name:"View official NSE filing"}).getAttribute("href")).toBe(archive);
});

it("shows recovered source observations and preserves conflicts",()=>{
 const archive="https://nsearchives.nseindia.in/corporate/ixbrl/reported.html";
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-02",
   stocks:[],funds:[],next_steps:[],notice:"Research only",source_discovery:{status:"UNVERIFIED_SOURCE_LEADS",notice:"Source lead validation",links:[archive],
     search_objectives:[{identity:"INE002A01018",objective:"ANNUAL_AUDITED",status:"LEADS_FOUND",last_attempt_at:null}],
     recovered_filings:[{identity:"INE002A01018",period:"2026-03-31",qualified:false,status:"REPORTED_ARCHIVE_STATEMENT",
       objective:"ANNUAL_AUDITED",scope:"CONSOLIDATED",units:"INR_CRORE",revenue_crore:1234.5,url:archive},
       {identity:"INE009A01021",period:"2026-09-30",qualified:false,status:"CONFLICT_REVIEW"}]}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"AI reviews"}));fireEvent.click(screen.getByRole("button",{name:"Validation"}));
 fireEvent.click(screen.getByRole("button",{name:/Official document leads/}));
 expect(screen.getByText(/annual audited · leads found/)).toBeTruthy();
 expect(screen.getByText(/Consolidated annual revenue ₹1,234.5 crore/)).toBeTruthy();
 expect(screen.getByText(/Conflicting filing evidence/)).toBeTruthy();
 expect(screen.getByRole("link",{name:"View source statement"}).getAttribute("href")).toBe(archive);
});

it("displays research-only financial valuation models and their dated fiscal anchors",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-11-28",
 stocks:[{id:1,isin:"INE002A01018",symbol:"TEST",exchange:"NSE",as_of:"2026-11-27",close:100,tier:"MULTI_STRATEGY_RESEARCH",horizon:"RESEARCH",score:null,reasons:[],limitations:[],qualified:false,action:"WATCH_FOR_CONFIRMATION",
   automated_valuation:{status:"RECONCILED_FINANCIAL_CONDITIONAL_SCENARIOS",qualified:false,models:{
     RESIDUAL_INCOME:{model:"RESIDUAL_INCOME",qualified:false,price_inr:100,price_date:"2026-11-27",book_reference_date:"2026-03-31",
       scenarios:[{case:"BASE",conditional_value_per_share:90,upside_downside_percent:-10}],notice:"Conditional"},
     DIVIDEND_DISCOUNT:{model:"DIVIDEND_DISCOUNT",qualified:false,price_inr:100,price_date:"2026-11-27",dividend_reference_period:"2026-03-31",annual_common_dividends_cr:18,
       scenarios:[{case:"BASE",conditional_value_per_share:80,upside_downside_percent:-20}],notice:"Conditional"}},notice:"Signed scenario research only"}}],
 funds:[],next_steps:[],notice:"Research only"};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"View research"}));
 expect(screen.getByText("Financial-sector valuation scenarios · research only")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Financial-sector valuation scenarios · research only"}));
 expect(screen.getByText("Residual income")).toBeTruthy();
 expect(screen.getByText("Dividend discount")).toBeTruthy();
 expect(screen.getByText(/Fiscal common-equity anchor · 2026-03-31/)).toBeTruthy();
 expect(screen.getByText(/Fiscal common-dividend anchor · 2026-03-31/)).toBeTruthy();
 expect(screen.getByText(/not current regulatory capital, a qualified recommendation/)).toBeTruthy();
 expect(screen.queryByText("Reconciled FCFF & FCFE scenarios")).toBeNull();
});

it("shows shared-capital chronological evaluation without certification",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-11-28",
 stocks:[],funds:[],next_steps:[],notice:"Research only",multi_strategy:{status:"RESEARCH_AVAILABLE",coverage:{matched_companies:2},
 historical_validation:{status:"DESCRIPTIVE_SAMPLE_AVAILABLE",companies:2,lanes:{},blockers:[],notice:"Research only",
 shared_cash_fixed_lane_replay:{companies:2,start:"2026-01-01",end:"2026-10-01",lanes:{},notice:"Shared cash",qualified:false,
 chronological_validation:{status:"DESCRIPTIVE_FROZEN_POLICY_EVALUATION",complete_windows:3,unused_tail_sessions:11,
 selected_policy:"CASH",qualified:false,notice:"No certification.",summary:[{cost_bps_per_side:60,windows:2,positive_windows:0,
 completed_trades:0,mean_net_return_percent:0,worst_drawdown_percent:0,mean_difference_vs_matched_control_pp:-1}]}}}}};
 render(<InvestmentAnalystPanel report={report} onOpenStock={()=>{}} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Strategies"}));fireEvent.click(screen.getByRole("button",{name:/Multi-strategy discovery/}));fireEvent.click(screen.getByRole("button",{name:"Shared-capital fixed price strategy comparison"}));fireEvent.click(screen.getByRole("button",{name:"Portfolio chronological validation and family comparison"}));
 expect(screen.getByText(/Earlier-window selected policy: cash/)).toBeTruthy();
 expect(screen.getByText("-1.00 pp")).toBeTruthy();
 expect(screen.getByText("No certification.")).toBeTruthy();
});

it("distinguishes packet-level candidate coverage and blocked recovery routes",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-09",
 stocks:[],funds:[],next_steps:[],notice:"Research only",autonomous_workflow:{methodology:"AUTONOMOUS-WORKFLOW-1",
 status:"CURRENT_RESEARCH",qualified:false,notice:"No investment certification.",
 stages:[{name:"INDEPENDENT_MODEL_REVIEW",status:"PARTIAL_OR_UNAVAILABLE",observed:1,total:5},
 {name:"CONDITIONAL_CAPITAL_RESEARCH",status:"NO_ELIGIBLE_CASES",observed:0}],
 recovery:{scheduled_routes:2,waiting_or_failed_routes:1,manual_review_routes:1,disabled_routes:1}}};
 render(<InvestmentAnalystPanel report={report} onOpenStock={()=>{}} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Data evidence"}));
 expect(screen.getByText("Autonomous evidence-to-decision workflow")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Autonomous evidence-to-decision workflow"}));
 expect(screen.getByText("1 / 5")).toBeTruthy();
 expect(screen.getByText("no eligible cases")).toBeTruthy();
 expect(screen.getByText(/2 scheduled routes.*1 waiting or failed.*1 manual review.*1 disabled or unauthorized/)).toBeTruthy();
 expect(screen.getByText("No investment certification.")).toBeTruthy();
});

it("distinguishes recorded review coverage and historical stress from future forecasts",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-09",stocks:[],funds:[],next_steps:[],notice:"Research only",
 long_history_validation:{status:"OPERATOR_ATTESTED_BASELINE_COMPARISON",momentum_top10:{cagr_percent:12,max_drawdown_percent:-20,annualized_sharpe_rf_zero:1,total_return_percent:100,max_underwater_sessions:20,calmar_ratio:.6,period_profit_factor:1.3},resampled_path_stress:{momentum_top10:{status:"HISTORICAL_BLOCK_STRESS",qualified:false,notice:"Historical only",horizon_sessions:60,block_sessions:5,resamples:512,terminal_return_p05_percent:-10,terminal_return_p50_percent:1,terminal_return_p95_percent:15,drawdown_p05_percent:-12,negative_terminal_resamples_percent:40}}},
 committee:{status:"PARTIAL",reviewed_providers:1,configured_reviewers:4,notice:"Evidence only",coverage:{packet_candidates:5,reviewed_candidates:2,all_configured_review_candidates:0,local_risk_review_candidates:1,disagreement_candidates:1,deferred_candidates:3,provider_candidate_counts:{OLLAMA:2}},provider_diagnostics:{CHATGPT_PLAN:"TOKEN_REQUIRED"}}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Validation"}));fireEvent.click(screen.getByRole("button",{name:"Long-history baseline validation"}));
 expect(screen.getByText(/20 underwater sessions/)).toBeTruthy();
 expect(screen.getByText("Historical block stress · not a forecast")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);fireEvent.click(screen.getByRole("button",{name:"AI reviews"}));fireEvent.click(screen.getByRole("button",{name:"AI evidence review coverage"}));
 expect(screen.getByText(/2\/5 candidates reviewed/)).toBeTruthy();
 expect(screen.getByText("TOKEN_REQUIRED")).toBeTruthy();
});

it("shows historical risk and chronological forecast diagnostics without certification",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-10",stocks:[],funds:[],next_steps:[],notice:"Research only",long_history_validation:{status:"OPERATOR_ATTESTED_BASELINE_COMPARISON",historical_diagnostics:{momentum:{status:"OBSERVED_HISTORICAL_DIAGNOSTICS",qualified:false,notice:"Historical only",ulcer_index_percent:4,monthly_returns:[{month:"2025-02",return_percent:2}]}},probabilistic_walk_forward:{momentum:{status:"DESCRIPTIVE_WALK_FORWARD",qualified:false,notice:"Historical experiment",test_windows:20,observed_interval_coverage_percent:75,median_forecast_mae_pp:2,zero_return_baseline_mae_pp:3,loss_event_brier:.2}}}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Validation"}));fireEvent.click(screen.getByRole("button",{name:"Long-history baseline validation"}));
 expect(screen.getByText("Historical risk and monthly returns")).toBeTruthy();
 expect(screen.getByText("Probabilistic walk-forward validation")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Probabilistic walk-forward validation"}));
 expect(screen.getByText(/20 nonoverlapping test windows/)).toBeTruthy();
});

it("renders descriptive daily adjusted evidence separately from strict technical acceptance",()=>{
 const pending={state:"EVIDENCE_REQUIRED",observations:0,conflicts:0,remaining_requirement:"CURRENT_MATCHED_ADJUSTED_HISTORY_AND_ACTION_EVIDENCE",qualified:false as const};
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-10",stocks:[],funds:[],next_steps:[],notice:"Research only",
 source_capabilities:{status:"CURRENT_SAMPLE_AUDIT",qualified:false,notice:"No investment qualification",funds:{},stocks:{
 adjusted_technical_by_venue:{NSE:pending},
 daily_adjusted_history_by_venue:{NSE:{...pending,state:"RESEARCH_SAMPLE_OBSERVED",observations:5,remaining_requirement:"DESCRIPTIVE_DAILY_ONLY_STRICT_TECHNICAL_EVIDENCE_SEPARATE",regular_session_observations:2,official_special_session_observations:3}}
 }}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Data evidence"}));fireEvent.click(screen.getByRole("button",{name:"Evidence readiness by capability"}));
 expect(screen.getByText("daily adjusted history by venue · NSE")).toBeTruthy();
 expect(screen.getByText("adjusted technical by venue · NSE")).toBeTruthy();
 expect(screen.getByText("RESEARCH SAMPLE OBSERVED")).toBeTruthy();
 expect(screen.getByText("EVIDENCE REQUIRED")).toBeTruthy();
 expect(screen.getByText(/2 regular \/ 3 special/)).toBeTruthy();
});

it("shows imported Yahoo daily research without treating it as qualified or exchange OHLCV",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-10",stocks:[],funds:[],next_steps:[],notice:"Research only",supplementary_history:{methodology:"YAHOO-LOCAL-DAILY-RESEARCH-1",status:"REPORTED_HISTORY_AVAILABLE",qualified:false,notice:"Not independently verified exchange OHLCV",items:[{isin:"INE002A01018",instrument_id:1,exchange:"BSE",symbol:"RELIANCE",as_of:"2026-12-09",observations:253,adjusted_return_252_sessions_percent:12.3,annualized_observed_volatility_percent:20,above_200_session_mean:true,qualified:false}]}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Financials"}));
 expect(screen.getByText(/Yahoo Finance · supplementary adjusted-close research/)).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:/Yahoo Finance · supplementary adjusted-close research/}));
 expect(screen.getByText("12.30%")).toBeTruthy();
 expect(screen.getByText("Not independently verified exchange OHLCV")).toBeTruthy();
});

it("shows functional QSA missing weight and matched daily research separately from strict decisions",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-10",stocks:[],funds:[],next_steps:[],notice:"Research only",qsa_functional:{methodology:"ATLAS-QSA-FUNCTIONAL-1",status:"FUNCTIONAL_RESEARCH_AVAILABLE",qualified:false,notice:"Missing weights are not normalized",items:[{isin:"INE002A01018",instrument_id:1,symbol:"RELIANCE",exchange:"NSE",horizon:"SWING",as_of:"2026-12-09",sector:"Energy",price_basis:"RAW_UNADJUSTED",close:100,status:"PARTIAL_RESEARCH_AVAILABLE",qualified:false,financial_conflict:false,ownership_conflict:false,earned_weight:10,observed_weight:20,comparison_rank:null,comparison_count:0,domains:[{domain:"VALUATION",weight:20,earned_weight:10,observed_weight:20,criteria:[{criterion:"REPORTED_PE",status:"MET",observed:12,basis:"UNDATED_PROVIDER",period:null}]}],annual_metrics:[],quarterly:{status:"UNAVAILABLE",latest_period:null},ownership:{status:"UNAVAILABLE",latest_period:null,categories:[]},detail_rows:[]}],daily_adjusted_samples:[{isin:"INE002A01018",instrument_id:1,symbol:"RELIANCE",exchange:"NSE",as_of:"2026-12-09",calendar_basis:"OFFICIAL_SPECIAL",observations:253,return_252_percent:12.3,annualized_volatility_percent:20,max_drawdown_percent:-10,above_sma200:true,qualified:false}]}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Financials"}));
 expect(screen.getByText("Quant Stock Analyzer · functional research")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Quant Stock Analyzer · functional research"}));
 expect(screen.getByText("10.0 / 100")).toBeTruthy();
 expect(screen.getByText("20.0 / 100")).toBeTruthy();
 expect(screen.getByText("No matched cohort")).toBeTruthy();
 fireEvent.click(screen.getAllByRole("button",{name:"Close report"}).slice(-1)[0]);
 expect(screen.getByText(/Calendar-matched daily adjusted research/)).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:/Calendar-matched daily adjusted research/}));
 expect(screen.getByText("OFFICIAL SPECIAL")).toBeTruthy();
});

it("shows dated issuer filings when the current shortlist has no stocks",()=>{
 const report:InvestmentAnalysis={methodology:"INVESTMENT-ANALYST-1",status:"RESEARCH_AVAILABLE",research_date:"2026-12-11",
  stocks:[],funds:[],next_steps:[],notice:"Research only",qsa_functional:{methodology:"ATLAS-QSA-FUNCTIONAL-1",
   status:"NO_CURRENT_RESEARCH",qualified:false,notice:"Research only",items:[],issuer_statements:[{
    isin:"INE002A01018",annual:{period:"2026-03-31",retrieved_at:"2026-12-10T12:00:00Z",facts_cr:{REVENUE:120},source_sha256:"a".repeat(64)},
    quarter:null,cash_sensitivity:null,conflicts:["QUARTERLY"],qualified:false}]}};
 render(<InvestmentAnalystPanel report={report} onFunds={()=>{}} onPortfolio={()=>{}}/>);
 fireEvent.click(screen.getByRole("button",{name:"Financials"}));
 expect(screen.getByText("Issuer filings · 1 annual · 0 quarterly")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:/Issuer filings/}));fireEvent.click(screen.getByRole("button",{name:/^INE/}));
 expect(screen.getByText("Audited annual · 2026-03-31")).toBeTruthy();
 expect(screen.getByText("Conflicting quarterly filings require review.")).toBeTruthy();
 expect(screen.queryByText("Quant Stock Analyzer · functional research")).toBeNull();
});
