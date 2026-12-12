// @vitest-environment jsdom
import {chooseValue} from "./workspaceTestActions";
import {act, cleanup, fireEvent, render, screen, waitFor} from "@testing-library/react";
import {afterEach, expect, it, vi} from "vitest";
import OwnerCapitalPlan from "./OwnerCapitalPlan";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("withdraws expired allocations before the next server poll", async () => {
  vi.useFakeTimers();
  const now = new Date("2026-11-30T10:00:00Z");
  vi.setSystemTime(now);
  const read = vi.fn().mockResolvedValue({
    ok:true,
    json:async () => ({
      revision:1, active:true, expiresAt:new Date(now.getTime()+2000).toISOString(),
      plan:{status:"CONDITIONAL_RESEARCH_BUDGET", reserved:80000,
        allocations:[{identity:"F:123456", label:"Example fund", amount:20000}]},
    }),
  });
  vi.stubGlobal("fetch",read);
  render(<OwnerCapitalPlan/>);
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText(/Example fund/)).toBeTruthy();
  await act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  expect(screen.queryByText(/Example fund/)).toBeNull();
  expect(screen.getByText("Waiting for a current background calculation.")).toBeTruthy();
  expect(read).toHaveBeenCalledTimes(1);
});

it("shows remaining cash and the stress reserve comparison after modeled costs",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>({revision:1,active:true,
    expiresAt:new Date(Date.now()+60_000).toISOString(),plan:{status:"CONDITIONAL_RESEARCH_BUDGET",reserved:80000,
      remainingCashAfterCharges:79940,allocations:[{identity:"F:123456",label:"Example fund",amount:20000}],
      afterCostComparisons:[{kind:"POLICY_BUDGET",purchaseAmount:20000,illustrativeCosts:60,cashAfterCosts:79940,
        cashAtHigherCosts:79800,reserveHeadroom:59940,equityValue:0,fundValue:20000,largestDirectPositionPercent:100,
        combinedShockLoss:2000,postShockValueIncludingCash:97940,allocations:[]}]}})}));
  render(<OwnerCapitalPlan/>);
  expect(await screen.findByText(/Cash after modeled charges ₹79,940/)).toBeTruthy();
  fireEvent.click(screen.getByText("Compare costs, reserves and downside"));
  expect(screen.getByText(/Cash at higher cost ₹79,800.*Cash above reserve ₹59,940/)).toBeTruthy();
  expect(screen.getByText(/Modeled market loss ₹2,000.*Post-shock value including cash ₹97,940/)).toBeTruthy();
});

it("shows broker independent manual alternatives even when new allocation is held",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>({revision:2,active:true,
    expiresAt:new Date(Date.now()+60_000).toISOString(),plan:{status:"OWNER_EVIDENCE_INCOMPLETE",
      reserved:0,allocations:[],manual_choices:{scope:"OWNER_LOCAL_RESEARCH_ONLY",
        status:"CONDITIONAL_COMPARISONS_AVAILABLE",notice:"Recorded holdings only; statutory basis unverified.",
        nextInstallmentBudget:{status:"RECORDED_CASH_COVERS_NEXT_INSTALLMENTS",planCount:1,installmentTotal:1000,cashAfterInstallments:7000},
        choices:[{kind:"MAINTAIN_RECORDED_HOLDINGS",status:"BASELINE",qualification:"RESEARCH_ONLY"},
          {kind:"REBALANCE_HYPOTHETICAL",scope:"DIRECT_EQUITY_ALLOCATION",scenario:"EQUAL_WEIGHTS",
            status:"PARTIAL_COMPONENTS",qualification:"RESEARCH_ONLY_PROVISIONAL",purchaseNotional:10000,
            saleNotional:10000,conditionalTaxIfThresholdUsed:null,fundingStatus:"SALE_SETTLEMENT_REQUIRED",recordedCashBudget:8000,
            costSensitivity:[{basisPointsPerSide:10,additionalCashIncludingTransactionCost:100,
              conditionalCashIfThresholdUsed:null}]},
          {kind:"SIP_CONTINUE_OR_PAUSE",scope:"RECORDED_SIP",schemeCode:123456,monthlyInstallment:1000,
            status:"MATCHED_OFFICIAL_NAV_REPLAY",qualification:"RESEARCH_ONLY_PROVISIONAL",
            alternativeSchemeCode:234567,historicalReplay:{continuingValue:12000,redirectingValue:12100,cashValue:12000}}]}}})}));
  render(<OwnerCapitalPlan/>);
  fireEvent.click(await screen.findByText("Manual portfolio alternatives"));
  expect(screen.getByText(/Maintain recorded holdings and cash/)).toBeTruthy();
  expect(screen.getByText(/Next recorded installments: ₹1,000 across 1 plans/)).toBeTruthy();
  expect(screen.getByText(/Complete after-tax cost unavailable/)).toBeTruthy();
  expect(screen.getByText(/Sale settlement is unverified; sale proceeds are not counted/)).toBeTruthy();
  expect(screen.getByText(/cash including conditional tax unverified/)).toBeTruthy();
  expect(screen.getByText(/Historical values: continue ₹12,000, redirect ₹12,100, cash ₹12,000/)).toBeTruthy();
  expect(screen.queryByRole("button",{name:/Mark .* reviewed/})).toBeNull();
});

it("shows prioritized portfolio review without creating new actionable allocations",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>({revision:1,active:true,
    expiresAt:new Date(Date.now()+60000).toISOString(),plan:{status:"PUBLIC_POLICY_UNAVAILABLE",
      reserved:10000,allocations:[],portfolio_decision_review:{scope:"OWNER_LOCAL_RESEARCH_ONLY",
        status:"REVIEW_AVAILABLE",notice:"Independent research alternatives.",
        queue:[{rank:1,kind:"HOLDING",label:"Review holding TEST",state:"REVIEW_REDUCTION"},
          {rank:2,kind:"REBALANCE",label:"Review whole-portfolio rebalance",state:"CONDITIONAL_EVIDENCE_REQUIRED"}],
        rebalancing:{status:"CONDITIONAL_EVIDENCE_REQUIRED",selectedKind:"EQUAL_WEIGHTS",
          blockers:["Actual settlement and statutory tax lots are unverified."]}}}})}));
  render(<OwnerCapitalPlan/>);
  fireEvent.click(await screen.findByText("Integrated portfolio review"));
  expect(screen.getByText("Review holding TEST")).toBeTruthy();
  expect(screen.getByText(/Actual settlement and statutory tax lots are unverified/)).toBeTruthy();
  expect(screen.queryByRole("button",{name:/Mark .* reviewed/})).toBeNull();
});

it("shows conditional monthly funding without creating an actionable allocation",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>({revision:1,active:true,
    expiresAt:new Date(Date.now()+60000).toISOString(),plan:{status:"PUBLIC_POLICY_UNAVAILABLE",reserved:10000,allocations:[],
      contribution_funding:{status:"CONDITIONAL_CASH_RUNWAY_AVAILABLE",scope:"OWNER_LOCAL_RESEARCH_ONLY",
        notice:"No future income assumed.",cashAfterReserve:8000,reserveShortfall:0,contributionCoverage:"MONTHLY_ILLUSTRATIONS_AVAILABLE",
        scenarios:[{kind:"NEW_DISTINCT_IDENTITIES",months:6,hypotheticalNewIdentities:5,monthlyCashRequired:1505,
          totalCashRequired:9030,additionalFundingRequired:1030,fullyFundedMonths:5}]}}})}));
  render(<OwnerCapitalPlan/>);
  fireEvent.click(await screen.findByText("Monthly contribution funding"));
  expect(screen.getByText("No future income assumed.")).toBeTruthy();
  expect(screen.getByText("₹1,030")).toBeTruthy();
  expect(screen.getByText("5 of 6")).toBeTruthy();
  expect(screen.queryByRole("button",{name:/Mark .* reviewed/})).toBeNull();
});

it("acknowledges a current item and links an existing owner journal entry", async () => {
  const plan = {
    revision:1, active:true, planId:15, expiresAt:new Date(Date.now()+60000).toISOString(),
    plan:{status:"CONDITIONAL_RESEARCH_BUDGET", reserved:80000,
      allocations:[{identity:"F:123456",label:"Example fund",amount:20000}],
      research_actions:[{rank:1,identity:"F:123456",label:"Example fund",amount:20000}]},
  };
  const action = {plan_id:15,identity:"F:123456",label:"Example fund",status:"REVIEWED"};
  const result = (data:unknown) => ({ok:true,json:async()=>data});
  const request = vi.fn()
    .mockResolvedValueOnce(result(plan))
    .mockResolvedValueOnce(result({...plan,acknowledgedActions:[action]}))
    .mockResolvedValueOnce(result([{id:"journal-id",transaction_date:"2026-11-30",cash_amount:100,quantity:2}]))
    .mockResolvedValueOnce(result({...plan,acknowledgedActions:[{...action,status:"OWNER_JOURNAL_LINKED",transaction_date:"2026-11-30",cash_amount:100}]}));
  vi.stubGlobal("fetch",request);
  render(<OwnerCapitalPlan/>);
  fireEvent.click(await screen.findByRole("button",{name:"Mark Example fund reviewed"}));
  const history = await screen.findByText("Reviewed research items");
  fireEvent.click(history);
  fireEvent.click(screen.getByRole("button",{name:"Find journal entries for Example fund"}));
  await screen.findByRole("group",{name:"Recorded purchase for Example fund"});
  chooseValue("Recorded purchase for Example fund","journal-id");
  fireEvent.click(screen.getByRole("button",{name:"Link journal entry"}));
  await waitFor(()=>expect(screen.getByText(/Journal entry linked/)).toBeTruthy());
  const path = "/api/v1/portfolio/capital-plan/15/actions/F%3A123456";
  expect(request).toHaveBeenCalledWith(path,{method:"PUT"});
  expect(request).toHaveBeenCalledWith(path+"/journal",expect.objectContaining({method:"PUT",body:'{"transactionId":"journal-id"}'}));
});
