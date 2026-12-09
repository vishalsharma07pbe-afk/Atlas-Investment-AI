/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import OwnerAcceptanceCard from "./OwnerAcceptanceCard";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const checks={owner_review_contract:"PASS",recorded_holdings:"OBSERVED",journal_lots:"PROVISIONAL",
 owner_cash_journal:"PROVISIONAL",gross_broker_executions:"DEFERRED_OWNER_AUTHORIZATION",broker_folio_gross_cost:"DEFERRED_OWNER_AUTHORIZATION",
 sip_same_cash_comparison:"PROVISIONAL",broker_settled_cash:"DEFERRED_OWNER_AUTHORIZATION",statutory_tax_lots:"BLOCKED",
 tax_qualified_after_cost_decisions:"BLOCKED"};

describe("owner acceptance",()=>{
 it("runs only on the owner action and displays a redacted blocked report",async()=>{
  const fetcher=vi.fn(async()=>({ok:true,json:async()=>({methodology:"OWNER_LOCAL_ACCEPTANCE_V2",
   scope:"OWNER_LOCAL_RESEARCH_ONLY",operating_mode:"MANUAL_HOLDINGS",broker_verification:"DEFERRED_OWNER_AUTHORIZATION",
   engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT",
   generated_at:"2026-12-03T04:00:00Z",status:"BLOCKED",checks,
   private_balance:999999,owner_id:"PRIVATE"})}));
  vi.stubGlobal("fetch",fetcher);
  render(<OwnerAcceptanceCard/>);
  expect(fetcher).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Run owner acceptance"}));
  expect(await screen.findByText(/Manual portfolio observed/)).toBeTruthy();
  expect(fetcher).toHaveBeenCalledWith("/api/v1/portfolio/acceptance",expect.objectContaining({
   method:"POST",credentials:"same-origin",cache:"no-store"}));
  expect(document.body.textContent).not.toContain("PRIVATE");
  expect(document.body.textContent).not.toContain("999999");
  expect(screen.getByText("statutory tax lots: BLOCKED")).toBeTruthy();
  expect(screen.getByText("broker settled cash: DEFERRED_OWNER_AUTHORIZATION")).toBeTruthy();
 });
 it("does not claim an observation when the owner review is blocked",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({methodology:"OWNER_LOCAL_ACCEPTANCE_V2",
   scope:"OWNER_LOCAL_RESEARCH_ONLY",operating_mode:"MANUAL_HOLDINGS",broker_verification:"DEFERRED_OWNER_AUTHORIZATION",
   engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT",generated_at:"2026-12-09T04:00:00Z",status:"BLOCKED",
   checks:{...checks,owner_review_contract:"BLOCKED",recorded_holdings:"BLOCKED",journal_lots:"BLOCKED",
     owner_cash_journal:"BLOCKED",sip_same_cash_comparison:"BLOCKED"}})})));
  render(<OwnerAcceptanceCard/>);
  fireEvent.click(screen.getByRole("button",{name:"Run owner acceptance"}));
  expect(await screen.findByText(/Current owner evidence is incomplete/)).toBeTruthy();
  expect(screen.queryByText(/Manual portfolio observed/)).toBeNull();
 });
 it("rejects falsely promoted tax evidence",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({methodology:"OWNER_LOCAL_ACCEPTANCE_V2",
   scope:"OWNER_LOCAL_RESEARCH_ONLY",operating_mode:"MANUAL_HOLDINGS",broker_verification:"DEFERRED_OWNER_AUTHORIZATION",
   engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT",generated_at:"2026-12-09T04:00:00Z",status:"BLOCKED",
   checks:{...checks,statutory_tax_lots:"PASS"}})})));
  render(<OwnerAcceptanceCard/>);
  fireEvent.click(screen.getByRole("button",{name:"Run owner acceptance"}));
  expect(await screen.findByRole("alert")).toBeTruthy();
 });
 it("rejects a malformed or unrecognized status report",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({methodology:"OWNER_LOCAL_ACCEPTANCE_V2",
   scope:"OWNER_LOCAL_RESEARCH_ONLY",operating_mode:"MANUAL_HOLDINGS",broker_verification:"DEFERRED_OWNER_AUTHORIZATION",
   engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT",
   generated_at:"2026-12-03T04:00:00Z",status:"PASS",checks})})));
  render(<OwnerAcceptanceCard/>);
  fireEvent.click(screen.getByRole("button",{name:"Run owner acceptance"}));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(screen.queryByText(/Download redacted report/)).toBeNull();
 });
 it("rejects a report that tries to replace deferred owner authorization with broker data",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>({methodology:"OWNER_LOCAL_ACCEPTANCE_V2",
   scope:"OWNER_LOCAL_RESEARCH_ONLY",operating_mode:"MANUAL_HOLDINGS",broker_verification:"PRIVATE_ACCOUNT_123",
   engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT",
   generated_at:"2026-12-03T04:00:00Z",status:"BLOCKED",checks})})));
  render(<OwnerAcceptanceCard/>);
  fireEvent.click(screen.getByRole("button",{name:"Run owner acceptance"}));
  expect(await screen.findByRole("alert")).toBeTruthy();
  expect(document.body.textContent).not.toContain("PRIVATE_ACCOUNT_123");
 });
});
