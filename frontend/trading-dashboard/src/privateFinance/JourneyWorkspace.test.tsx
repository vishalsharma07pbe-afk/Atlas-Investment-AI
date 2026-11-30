/** @vitest-environment jsdom */
import {useState} from "react";
import {afterEach,it,expect,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {emptyLedger,type Ledger} from "./ledger";
import JourneyWorkspace from "./JourneyWorkspace";
afterEach(cleanup);
it("starts a scoped case, records and resumes progress, and opens its related workspace",()=>{
 const onOpen=vi.fn();
 function Harness(){const [l,setL]=useState<Ledger>(emptyLedger);return <JourneyWorkspace ledger={l} show={String} onChange={setL} onOpen={onOpen}/>;}
 render(<Harness/>);
 fireEvent.change(screen.getByLabelText("What do you want to do?"),{target:{value:"property"}});
 expect(screen.getByLabelText("Applicable state / UT")).toBeTruthy();
 fireEvent.change(screen.getByLabelText("Applicable state / UT"),{target:{value:"Delhi"}});
 fireEvent.click(screen.getByRole("button",{name:"Start guided case"}));
 const field=screen.getByLabelText(/Step status — Check cash available/);
 fireEvent.change(field,{target:{value:"Reviewed"}});
 expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("1");
 fireEvent.click(screen.getByRole("button",{name:"Open related financial workspace"}));
 expect(onOpen).toHaveBeenCalledWith("pf-guidance");
 fireEvent.click(screen.getByRole("button",{name:"Archive case"}));
 fireEvent.click(screen.getByRole("button",{name:"Resume archived case"}));
 expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("1");
});
