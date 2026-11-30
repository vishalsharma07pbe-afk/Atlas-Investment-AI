/** @vitest-environment jsdom */
import {useState} from "react";
import {afterEach,it,expect,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {emptyLedger,type Ledger} from "./ledger";
import FamilyWorkspace from "./FamilyWorkspace";
afterEach(()=>{cleanup();vi.restoreAllMocks();});
it("requires consent, records anonymous participants, then invalidates consent when the plan changes",()=>{
 function Harness(){const [l,setL]=useState<Ledger>(emptyLedger);return <><FamilyWorkspace ledger={l} show={n=>String(n/100)} onChange={setL}/><output aria-label="Actual ledger entries">{l.entries.length}</output></>;}
 render(<Harness/>);
 fireEvent.change(screen.getByLabelText("Monthly household target (₹)"),{target:{value:"1000"}});
 fireEvent.change(screen.getByLabelText("Your intended monthly contribution (₹)"),{target:{value:"400"}});
 fireEvent.click(screen.getByRole("button",{name:"Save household assumptions"}));
 fireEvent.change(screen.getByLabelText("Agreed monthly contribution (₹)"),{target:{value:"200"}});
 const add=screen.getByRole("button",{name:"Add anonymous participant"}) as HTMLButtonElement;
 expect(add.disabled).toBe(true);
 fireEvent.click(screen.getByLabelText(/Consent obtained for this planning assumption/));
 fireEvent.click(add);
 expect(screen.getByText(/Participant 1 · Adult/)).toBeTruthy();
 expect(screen.getByLabelText("Actual ledger entries").textContent).toBe("0");
 vi.spyOn(window,"confirm").mockReturnValue(true);
 fireEvent.change(screen.getByLabelText("Monthly household target (₹)"),{target:{value:"1200"}});
 fireEvent.click(screen.getByRole("button",{name:"Save household assumptions"}));
 expect(screen.queryByText(/Participant 1 · Adult/)).toBeNull();
 expect(screen.getByLabelText("Actual ledger entries").textContent).toBe("0");
});
