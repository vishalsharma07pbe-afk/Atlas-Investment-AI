// @vitest-environment jsdom
import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import UpstoxVaultCard,{AutomaticHoldingsSync} from "./UpstoxVaultCard";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it("requires explicit opt-in and shows credential recovery without exposing a token",async()=>{
 const base={enabled:false,status:"DISABLED",token_expires_at:null,last_attempt_at:null,last_success_at:null,next_attempt_at:null,error_code:null};
 const fetcher=vi.fn().mockResolvedValueOnce({ok:true,json:async()=>base})
   .mockResolvedValueOnce({ok:true,json:async()=>({...base,enabled:true,status:"REAUTH_REQUIRED"})});
 vi.stubGlobal("fetch",fetcher);
 render(<AutomaticHoldingsSync/>);
 expect(await screen.findByText("Automatic sync: DISABLED")).toBeTruthy();
 expect(fetcher).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole("button",{name:"Enable automatic holdings sync"}));
 await waitFor(()=>expect(screen.getByText("Automatic sync: REAUTH REQUIRED")).toBeTruthy());
 expect(fetcher).toHaveBeenLastCalledWith("/api/v1/broker/upstox/holdings-sync",{
  method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled:true})});
 expect(screen.getByText(/ATLAS cannot renew access on your behalf/)).toBeTruthy();
 expect(screen.getByRole("button",{name:"Disable automatic holdings sync"})).toBeTruthy();
});

it("does not assume consent or display an enabled state when status is unavailable",async()=>{
 vi.stubGlobal("fetch",vi.fn().mockRejectedValue(Error("offline")));
 render(<AutomaticHoldingsSync/>);
 expect(await screen.findByRole("alert")).toBeTruthy();
 expect(screen.queryByRole("button",{name:"Enable automatic holdings sync"})).toBeNull();
 expect(screen.getByRole("button",{name:"Refresh sync status"})).toBeTruthy();
});

it("reads charges only for the explicitly selected date and withholds settlement claims",async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce({ok:true,json:async()=>({enabled:false,status:"DISABLED"})})
   .mockResolvedValueOnce({ok:true,json:async()=>({status:"BROKER_EQ_CHARGES_REPORTED",report_date:"2026-11-30",
     total:154.23,currency:"INR",settlement_verified:false})});
 vi.stubGlobal("fetch",fetcher);
 render(<UpstoxVaultCard/>);
 await screen.findByText("Automatic sync: DISABLED");
 fireEvent.click(screen.getByText("Compare equity executions with your journal"));
 fireEvent.change(screen.getByLabelText("Completed trading date"),{target:{value:"2026-11-30"}});
 expect(fetcher).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByRole("button",{name:"Read reported charges"}));
 expect(await screen.findByText(/₹154.23.*Settlement requires separate evidence/)).toBeTruthy();
 expect(fetcher).toHaveBeenLastCalledWith("/api/v1/portfolio/reconcile/upstox/equity-charges?day=2026-11-30",{method:"POST"});
});
