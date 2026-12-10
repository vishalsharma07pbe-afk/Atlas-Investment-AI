// @vitest-environment jsdom
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import StockPriceExperiment from "./StockPriceExperiment";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe("StockPriceExperiment",()=>{
 it("does not fetch until asked and displays withheld evidence",async()=>{
  const fetcher=vi.fn().mockResolvedValue({ok:true,json:async()=>({instrument_id:1,isin:"INE002A01018",exchange:"NSE",qualified:false,status:"WITHHELD",horizons:[],blockers:["MINIMUM_ADJUSTED_HISTORY_REQUIRED"],notice:"No estimates substituted."})});
  vi.stubGlobal("fetch",fetcher);render(<StockPriceExperiment instrumentId={1} isin="INE002A01018" exchange="NSE"/>);
  expect(fetcher).not.toHaveBeenCalled();fireEvent.click(screen.getByRole("button",{name:"Run experiment"}));
  await waitFor(()=>expect(screen.getByText(/minimum adjusted history required/i)).toBeTruthy());
  expect(fetcher).toHaveBeenCalledTimes(1);
 });
 it("rejects a mismatched instrument response",async()=>{
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>({instrument_id:2,qualified:false,horizons:[]})}));
  render(<StockPriceExperiment instrumentId={1} isin="INE002A01018" exchange="NSE"/>);
  fireEvent.click(screen.getByRole("button",{name:"Run experiment"}));
  await waitFor(()=>expect(screen.getByRole("alert").textContent).toMatch(/unavailable/i));
 });
});
