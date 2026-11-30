/** @vitest-environment jsdom */
import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import PrivateFinance from "./PrivateFinance";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it("requires explicit preview acknowledgment, records an unknown cash expense and reviews the category",()=>{
 vi.stubGlobal("isSecureContext",true);
 vi.stubGlobal("crypto",{randomUUID:vi.fn().mockReturnValueOnce("00000000-0000-4000-8000-000000000001").mockReturnValueOnce("00000000-0000-4000-8000-000000000002")});
 render(<PrivateFinance/>);
 expect(screen.queryByText("Start a new vault")).toBeNull();
 fireEvent.click(screen.getByRole("button",{name:"Open test workspace"}));
 fireEvent.click(screen.getByRole("button",{name:"Start a new vault"}));
 expect(screen.getByText("Payments to review · 0")).toBeTruthy();
 fireEvent.change(screen.getByLabelText("Amount (₹)",{exact:true}),{target:{value:"150.25"}});
 fireEvent.click(screen.getByRole("button",{name:"Save activity"}));
 expect(screen.getByText("Payments to review · 1")).toBeTruthy();
 fireEvent.change(screen.getByLabelText("Confirm category"),{target:{value:"Food"}});
 expect(screen.getByText("Payments to review · 0")).toBeTruthy();
 expect(screen.getByText("Changes not exported yet.",{exact:false})).toBeTruthy();
});
