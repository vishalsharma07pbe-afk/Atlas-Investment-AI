// @vitest-environment jsdom
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import MarketIntelligence from "./MarketIntelligence";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe("MarketIntelligence",()=>{
  it("loads only when requested and shows evidence coverage",async()=>{
    const mock=vi.fn().mockResolvedValue({ok:true,json:async()=>({
      status:"RESEARCH_ONLY",universe_size:2,eligible_count:0,
      skipped:{STALE_OR_FUTURE:2},breadth:{advancing:0,declining:0,unchanged:0},
      top_gainers:[],top_losers:[],momentum_leaders:[],volume_leaders:[],anomaly_watch:[],
      notice:"Not a whole-market ranking."
    })});
    vi.stubGlobal("fetch",mock);
    render(<MarketIntelligence/>);
    expect(mock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button",{name:"Analyze daily market"}));
    await waitFor(()=>expect(screen.getByText(/Eligible: 0\/2/)).toBeTruthy());
    expect(mock).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/Not a whole-market ranking/)).toBeTruthy();
  });
  it("does not invent results on provider failure",async()=>{
    vi.stubGlobal("fetch",vi.fn().mockRejectedValue(Error("offline")));
    render(<MarketIntelligence/>);
    fireEvent.click(screen.getByRole("button",{name:"Analyze daily market"}));
    await waitFor(()=>expect(screen.getByRole("alert").textContent).toContain("offline"));
    expect(screen.queryByText("Top gainers in sample")).toBeNull();
  });
});

it("uses the complete returned sample and switches movement periods",async()=>{
 const row={id:3,symbol:"MID",exchange:"NSE",as_of:"2026-11-27",close:100,change_1d_percent:1.25,momentum_20d_percent:8.5,relative_volume_20:1,rsi_14:55,trend:"UP",atr_percent_of_close:2,flags:[]};
 vi.stubGlobal("fetch",vi.fn().mockResolvedValue({ok:true,json:async()=>({status:"RESEARCH_ONLY",universe_size:1,eligible_count:1,skipped:{},breadth:{advancing:1,declining:0,unchanged:0},sample_movements:[row],top_gainers:[],top_losers:[],momentum_leaders:[],volume_leaders:[],anomaly_watch:[],notice:"Sample only"})}));
 render(<MarketIntelligence/>);
 fireEvent.click(screen.getByRole("button",{name:"Analyze daily market"}));
 expect(await screen.findByText("MID")).toBeTruthy();
 expect(screen.getByText("+1.25%")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"20D"}));
 expect(screen.getByText("+8.50%")).toBeTruthy();
});
