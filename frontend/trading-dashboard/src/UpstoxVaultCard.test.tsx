// @vitest-environment jsdom
import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {StrictMode} from "react";
import UpstoxVaultCard,{AutomaticExecutionSync,AutomaticHoldingsSync} from "./UpstoxVaultCard";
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

it("opts into background verification only from its own linked-fill preference",async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce({ok:true,json:async()=>({enabled:false,status:"DISABLED"})})
   .mockResolvedValueOnce({ok:true,json:async()=>({enabled:true,status:"NO_PENDING_LINKED_DATES"})});
 vi.stubGlobal("fetch",fetcher);
 render(<AutomaticExecutionSync/>);
 expect(fetcher).not.toHaveBeenCalled();
 fireEvent.click(screen.getByText("Automatic verification of linked equity fills"));
 fireEvent.click(await screen.findByRole("button",{name:"Enable automatic fill verification"}));
 expect(await screen.findByText("No linked dates awaiting verification")).toBeTruthy();
 expect(fetcher).toHaveBeenCalledTimes(2);
 expect(fetcher).toHaveBeenLastCalledWith("/api/v1/broker/upstox/equity-execution-sync",{
  method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({enabled:true})});
});

it("reads charges only for the explicitly selected date and withholds settlement claims",async()=>{
 const fetcher=vi.fn().mockResolvedValueOnce({ok:true,json:async()=>({credential_storage:"AVAILABLE"})})
   .mockResolvedValueOnce({ok:true,json:async()=>({enabled:false,status:"DISABLED"})})
   .mockResolvedValueOnce({ok:true,json:async()=>({status:"BROKER_EQ_CHARGES_REPORTED",report_date:"2026-11-30",
     total:154.23,currency:"INR",settlement_verified:false})});
 vi.stubGlobal("fetch",fetcher);
 render(<UpstoxVaultCard/>);
 fireEvent.click(await screen.findByText("Optional broker account integration"));
 await screen.findByText("Automatic sync: DISABLED");
 fireEvent.click(screen.getByText("Compare equity executions with your journal"));
 fireEvent.change(screen.getByLabelText("Completed trading date"),{target:{value:"2026-11-30"}});
 expect(fetcher).toHaveBeenCalledTimes(2);
 fireEvent.click(screen.getByRole("button",{name:"Read reported charges"}));
 expect(await screen.findByText(/₹154.23.*Settlement requires separate evidence/)).toBeTruthy();
 expect(fetcher).toHaveBeenLastCalledWith("/api/v1/portfolio/reconcile/upstox/equity-charges?day=2026-11-30",{method:"POST"});
});

it("reads owner cash and reconciles folios only on request",async()=>{
 const observed_at="2026-12-02T03:45:00Z";
 const request=vi.fn().mockResolvedValueOnce({ok:true,json:async()=>({credential_storage:"AVAILABLE"})})
   .mockResolvedValueOnce({ok:true,json:async()=>({enabled:false,status:"DISABLED"})})
   .mockResolvedValueOnce({ok:true,json:async()=>({observed_at,status:"BROKER_CASH_REPORTED",currency:"INR",
     cash_available_to_trade:1500,stock_sale_credit:400,withdrawable_amount:1100,settlement_verified:false})})
   .mockResolvedValueOnce({ok:true,json:async()=>({observed_at,status:"BROKER_FOLIO_GROSS_COSTS_MATCH",
     reported_folios:1,quantity_matches:1,gross_cost_matches:1,completed_orders:3,tax_lots_verified:false})});
 vi.stubGlobal("fetch",request);
 render(<UpstoxVaultCard/>);
 fireEvent.click(await screen.findByText("Optional broker account integration"));
 await screen.findByText("Automatic sync: DISABLED");
 fireEvent.click(screen.getByText("Check cash and fund folios"));
 expect(request).toHaveBeenCalledTimes(2);
 fireEvent.click(screen.getByRole("button",{name:"Read broker cash"}));
 expect(await screen.findByText(/Withdrawable ₹1,100.00.*Individual trade settlement/)).toBeTruthy();
 expect(request).toHaveBeenLastCalledWith("/api/v1/portfolio/reconcile/upstox/broker-cash",{method:"POST"});
 fireEvent.click(screen.getByRole("button",{name:"Reconcile fund folios"}));
 expect(await screen.findByText(/Fund units and gross NAV costs match.*Tax lots require separate evidence/)).toBeTruthy();
 expect(request).toHaveBeenLastCalledWith("/api/v1/portfolio/reconcile/upstox/fund-folios",{method:"POST"});
});

it("does not render broker sync controls without the vault key, including after strict remount",async()=>{
 const fetcher=vi.fn(async(_url:string)=>({ok:true,json:async()=>({credential_storage:"UNAVAILABLE_MASTER_KEY"})}));
 vi.stubGlobal("fetch",fetcher);
 render(<StrictMode><UpstoxVaultCard/></StrictMode>);
 expect(await screen.findByText(/Broker credential storage is unavailable/)).toBeTruthy();
 expect(screen.queryByRole("heading",{name:"Automatic holdings synchronization"})).toBeNull();
 expect(screen.queryByLabelText("Upstox access token")).toBeNull();
 expect(fetcher.mock.calls.every(call=>call[0]==="/api/v1/broker/upstox/vault-capability")).toBe(true);
});

it("renders one holdings-sync section under strict remount when vault is available",async()=>{
 const fetcher=vi.fn(async(url:string)=>({ok:true,json:async()=>url.endsWith("vault-capability")
   ?{credential_storage:"AVAILABLE"}:{enabled:false,status:"DISABLED"}}));
 vi.stubGlobal("fetch",fetcher);
 render(<StrictMode><UpstoxVaultCard/></StrictMode>);
 fireEvent.click(await screen.findByText("Optional broker account integration"));
 expect(await screen.findByText("Automatic sync: DISABLED")).toBeTruthy();
 expect(screen.getAllByRole("heading",{name:"Automatic holdings synchronization"})).toHaveLength(1);
});

it("keeps one sync panel through asynchronous parent renders and repeated status updates",async()=>{
 const fetcher=vi.fn(async(url:string)=>({ok:true,json:async()=>url.endsWith("vault-capability")
   ?{credential_storage:"AVAILABLE"}:{enabled:false,status:"DISABLED"}}));
 vi.stubGlobal("fetch",fetcher);
 const view=render(<StrictMode><UpstoxVaultCard onConnected={()=>{}}/></StrictMode>);
 fireEvent.click(await screen.findByText("Optional broker account integration"));
 await screen.findByText("Automatic sync: DISABLED");
 for(let i=0;i<50;i++){
  view.rerender(<StrictMode><UpstoxVaultCard onConnected={()=>{}}/></StrictMode>);
  fireEvent.click(screen.getByRole("button",{name:"Refresh sync status"}));
  await waitFor(()=>expect(screen.getAllByRole("heading",{name:"Automatic holdings synchronization"})).toHaveLength(1));
 }
});
