/** @vitest-environment jsdom */
import {chooseValue,openReport} from "../workspaceTestActions";
import {useState} from "react";
import {afterEach,it,expect} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {emptyLedger,type Ledger} from "./ledger";
import PropertyWorkspace from "./PropertyWorkspace";
afterEach(cleanup);
it("saves an explicit state choice, itemized costs and review state locally and restores them on reselection",()=>{
 function Harness(){const [l,setL]=useState<Ledger>(emptyLedger);return <PropertyWorkspace ledger={l} show={v=>String(v/100)} onChange={setL}/>;}
 render(<Harness/>);
 expect(screen.getByRole("button",{name:/State \/ union territory: Choose/})).toBeTruthy();
 chooseValue("State / union territory","Delhi");
 fireEvent.change(screen.getByLabelText("Purchase price / planned owner share (₹)"),{target:{value:"5000000"}});
 fireEvent.click(screen.getByRole("button",{name:"Save local property plan"}));
 expect(screen.getByRole("button",{name:/Property 1/})).toBeTruthy();
 fireEvent.click(screen.getByText("Official state costs and document review"));
 for(const name of ["Stamp duty (₹)","Registration fee (₹)","Legal / brokerage (₹)","Applicable purchase tax (₹)","Other acquisition costs (₹)"])fireEvent.change(screen.getByLabelText(name),{target:{value:"100"}});
 fireEvent.click(screen.getByRole("button",{name:"Record externally assessed costs"}));
 expect(screen.getByText("500",{exact:true})).toBeTruthy();
 chooseValue("Title chain and seller authority","Issue found");
 expect(screen.getByText("Current external reviews · 1 issues")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"New property plan"}));
 fireEvent.click(screen.getByRole("button",{name:/Property 1/}));
 expect(screen.getByRole("button",{name:"State / union territory: Delhi"})).toBeTruthy();
 if(!screen.queryByRole("dialog",{name:"Official state costs and document review"}))openReport("Official state costs and document review");
 expect(screen.getByRole("group",{name:"Title chain and seller authority"}).querySelector('[value="Issue found"]')?.getAttribute("aria-pressed")).toBe("true");
 expect(screen.getByLabelText("Stamp duty (₹)")).toHaveProperty("value","100");
});
