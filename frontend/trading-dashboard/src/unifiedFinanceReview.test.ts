import {expect,it} from "vitest";
import {emptyLedger,addEntries} from "./privateFinance/ledger";
import {portfolioContext,type HoldingInput,type PortfolioInput,type Source,type SipPlan} from "./financialContext";
import {portfolioProjection,combinedReview,combinedAnswers,combinedTax} from "./unifiedFinanceReview";
const now="2026-11-30",date=new Date("2026-11-30T12:00:00Z");
const holdings:HoldingInput[]=[{id:1,symbol:"SYNTHETIC",asset_type:"EQUITY",invested:1000,market_value:1100,unrealized_pnl:100,price_as_of:"2026-11-30T10:00:00Z"}];
const summary:PortfolioInput={holdingCount:1,invested:1000,pricedMarketValue:1100,pricedUnrealizedPnl:100,unpricedHoldings:0,valuationComplete:true};
const p=portfolioContext(holdings,summary,false,date);
const s:Source<SipPlan[]>={state:"ready",value:[{id:"test",scheme_code:123,scheme_name:"SYNTHETIC",monthly_amount:500,next_installment_date:"2026-12-03",active:true}]};
it("replaces rather than adds a legacy portfolio total, without mutating records",()=>{
 const l=emptyLedger();l.assets=[{id:"00000000-0000-4000-8000-000000000001",kind:"Existing stocks & funds (total)",valuePaise:99000,valuedOn:"2026-11-28",maturityOn:null},{id:"00000000-0000-4000-8000-000000000002",kind:"Fixed deposit",valuePaise:50000,valuedOn:"2026-11-28",maturityOn:null}];
 const before=JSON.stringify(l),projected=portfolioProjection(l,p);
 expect(projected?.assets).toHaveLength(2);
 expect(projected?.assets.find(x=>x.kind==="Existing stocks & funds (total)")?.valuePaise).toBe(110000);
 expect(combinedReview(l,p,s,now)[0].rows.find(x=>x.label==="Combined recorded net value")?.amount).toBe(160000);
 expect(JSON.stringify(l)).toBe(before);
});
it("withholds wealth and capacity if sources are missing without discarding expense reviews",()=>{
 const l=addEntries(emptyLedger(),[{id:"00000000-0000-4000-8000-000000000003",date:"2026-11-28",paise:15000,kind:"Expense",method:"Cash",category:"Food"}]);
 const missing={state:"unavailable"} as const;
 expect(portfolioProjection(l,missing)).toBeNull();
 expect(combinedReview(l,missing,s,now)[0].rows.find(x=>x.label==="Combined recorded net value")?.text).toContain("evidence");
 expect(combinedAnswers({kind:"tools",queries:[{tool:"spending",month:"2026-11",category:"Food"}]},l,missing,s,now)[0].rows[0].amount).toBe(15000);
 expect(combinedAnswers({kind:"afford",paise:10000},l,missing,s,now)[0].rows).toEqual([]);
 expect(combinedTax(l,now)[0].note).toContain("No confirmed annual tax facts");
});

it("shows loan and SIP context on compound affordability without certifying capacity",()=>{
 const result=combinedAnswers({kind:"afford",paise:120000000},emptyLedger(),p,s,now);
 expect(result[0].rows.some(r=>r.text==="Needs SIP and cash-flow reconciliation"||r.text==="Needs reconciled records")).toBe(true);
 expect(result[1].rows.find(r=>r.label==="Saved monthly SIP commitments")?.amount).toBe(50000);
});
