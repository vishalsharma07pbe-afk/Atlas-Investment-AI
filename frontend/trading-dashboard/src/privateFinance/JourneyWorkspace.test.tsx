/** @vitest-environment jsdom */
import {chooseValue} from "../workspaceTestActions";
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
 chooseValue("What do you want to do?","property");
 expect(screen.getByRole("button",{name:/Applicable state \/ UT:/})).toBeTruthy();
 chooseValue("Applicable state / UT","Delhi");
 fireEvent.click(screen.getByRole("button",{name:"Start guided case"}));
 chooseValue("Step status — Check cash available, reserve, loan cost and purchase costs","Reviewed");
 expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("1");
 fireEvent.click(screen.getByRole("button",{name:"Open related financial workspace"}));
 expect(onOpen).toHaveBeenCalledWith("pf-guidance");
 fireEvent.click(screen.getByRole("button",{name:"Archive case"}));
 fireEvent.click(screen.getByRole("button",{name:"Resume archived case"}));
 expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("1");
});
