/** @vitest-environment jsdom */
import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import PersonalAlerts from "./PersonalAlerts";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it("does not mistake an offline alert service for no notifications and recovers",async()=>{
 const mock=vi.fn().mockRejectedValue(Error("offline"));
 vi.stubGlobal("fetch",mock);
 render(<PersonalAlerts/>);
 expect(await screen.findByRole("alert")).toBeTruthy();
 expect(screen.queryByText("No alert has triggered from validated data.")).toBeNull();
 mock.mockResolvedValue({ok:true,json:async()=>[]});
 fireEvent.click(screen.getByRole("button",{name:"Retry alerts"}));
 expect(await screen.findByText("No alert has triggered from validated data.")).toBeTruthy();
});
