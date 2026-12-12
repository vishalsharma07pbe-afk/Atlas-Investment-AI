/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import HoldingEditor from "./HoldingEditor";

afterEach(()=>{cleanup();vi.restoreAllMocks();});

describe("HoldingEditor",()=>{
 it("suggests stocks from one character and calculates values from a provider quote",async()=>{
  const fetcher=vi.spyOn(globalThis,"fetch").mockImplementation(async input=>{
   const url=String(input);
   if(url.includes("/instruments/search"))return new Response(JSON.stringify([
    {instrument_key:"NSE_EQ|INE002A01018",exchange_code:"NSE",isin:"INE002A01018",trading_symbol:"RELIANCE",instrument_type:"EQ"},
    {instrument_key:"NSE_EQ|INE123456789",exchange_code:"NSE",isin:"INE123456789",trading_symbol:"RBLBANK",instrument_type:"EQ"}
   ]),{status:200,headers:{"Content-Type":"application/json"}});
   return new Response(JSON.stringify({status:"FRESH",price:"2500",as_of:"2026-11-17T06:00:00Z",source:"UPSTOX",live:true,notice:"read only"}),{status:200,headers:{"Content-Type":"application/json"}});
  });
  render(<HoldingEditor busy={false} onSave={vi.fn()}/>);
  const picker=screen.getByRole("button",{name:"Choose stock"});
  fireEvent.click(picker);
  fireEvent.change(screen.getByLabelText("Symbol"),{target:{value:"r"}});
  expect(await screen.findByText("RELIANCE")).toBeTruthy();
  expect(screen.getByRole("dialog",{name:"Choose stock"})).toBeTruthy();
  fireEvent.click(screen.getByText("RELIANCE"));
  expect(screen.queryByRole("dialog",{name:"Choose stock"})).toBeNull();
  expect(document.activeElement).toBe(picker);
  await waitFor(()=>expect((screen.getByLabelText("Last price") as HTMLInputElement).value).toBe("2500"));
  fireEvent.change(screen.getByLabelText("Quantity"),{target:{value:"2"}});
  fireEvent.change(screen.getByLabelText("Average cost"),{target:{value:"2000"}});
  expect(screen.getByText("₹4,000.00")).toBeTruthy();
  expect(screen.getByText("₹5,000.00")).toBeTruthy();
  expect(screen.getByText("₹1,000.00")).toBeTruthy();
  expect(fetcher.mock.calls[0][0]).toContain("q=R");
 });
 it("suggests mutual funds, then calculates a SIP from installments paid for review and approval",async()=>{
  const posted:any[]=[];
  vi.spyOn(globalThis,"fetch").mockImplementation(async(input,init)=>{
   const url=String(input);
   if(url.includes("mutual-funds/search"))return new Response(JSON.stringify([{scheme_code:12345,scheme_name:"HDFC Balanced Advantage Fund - Direct Plan - Growth Option",nav:512.34,nav_date:"2026-11-24"}]),{status:200,headers:{"Content-Type":"application/json"}});
   if(url.endsWith("/sip-plans/preview")){posted.push(["preview",JSON.parse(String(init?.body))]);
    return new Response(JSON.stringify({start_date:"2026-07-08",rows:[
     {due:"2026-07-08",navDate:"2026-07-08",nav:500,amount:7500,units:15,skipped:false},
     {due:"2026-08-08",navDate:"2026-08-10",nav:510,amount:7500,units:14.705,skipped:false}],units:29.705,invested:15000,average_cost:504.9,next_installment_date:"2026-09-08",awaiting_nav:false}),{status:200,headers:{"Content-Type":"application/json"}});}
   if(url.endsWith("/sip-plans")&&init?.method==="POST"){posted.push(["save",JSON.parse(String(init?.body))]);return new Response(JSON.stringify({saved:true,history:{status:"BUILT",installments:2,units:29.705,average_cost:504.9,invested:15000}}),{status:200,headers:{"Content-Type":"application/json"}});}
   return new Response("[]",{status:200});
  });
  const saveHolding=vi.fn(),saved=vi.fn();
  render(<HoldingEditor busy={false} onSave={saveHolding} onSaveSip={vi.fn()} onSipSaved={saved}/>);
  fireEvent.click(screen.getByRole("button",{name:"Mutual fund"}));
  fireEvent.click(screen.getByRole("button",{name:"Choose mutual fund"}));
  fireEvent.change(screen.getByLabelText("Symbol"),{target:{value:"HDFC"}});
  fireEvent.click(await screen.findByText("HDFC Balanced Advantage Fund - Direct Plan - Growth Option"));
  expect((screen.getByLabelText("Last price") as HTMLInputElement).value).toBe("512.34");
  fireEvent.click(screen.getByRole("button",{name:"SIP every month"}));
  fireEvent.change(screen.getByLabelText("Monthly SIP amount"),{target:{value:"7500"}});
  fireEvent.click(screen.getByRole("button",{name:"Installments paid"}));
  fireEvent.change(screen.getByLabelText("Installments paid"),{target:{value:"2"}});
  fireEvent.click(screen.getByRole("button",{name:"Calculate my SIP"}));
  expect(await screen.findByLabelText("Review calculated SIP")).toBeTruthy();
  expect(posted[0][1]).toMatchObject({schemeCode:12345,monthlyAmount:7500,installmentsPaid:2,dayOfMonth:8});
  fireEvent.click(screen.getByRole("button",{name:"Approve and save"}));
  await waitFor(()=>expect(saved).toHaveBeenCalled());
  expect(posted.find(p=>p[0]==="save")![1]).toMatchObject({schemeCode:12345,startDate:"2026-07-08",backfill:true});
  expect(saveHolding).not.toHaveBeenCalled();
 });
});
