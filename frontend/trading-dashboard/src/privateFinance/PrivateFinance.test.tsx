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
 fireEvent.click(screen.getByRole("button",{name:/Money activity/}));
 expect(screen.getByText("Payments to review · 0")).toBeTruthy();
 fireEvent.change(screen.getByLabelText("Amount (₹)",{exact:true}),{target:{value:"150.25"}});
 fireEvent.click(screen.getByRole("button",{name:"Save activity"}));
 expect(screen.getByText("Payments to review · 1")).toBeTruthy();
 fireEvent.change(screen.getByLabelText("Confirm category"),{target:{value:"Food"}});
 expect(screen.getByText("Payments to review · 0")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:/Financial home/}));
 fireEvent.click(screen.getByRole("button",{name:/Your private file/}));
 expect(screen.getByText("Changes not exported yet.",{exact:false})).toBeTruthy();
});

it("opens a contextual workspace and masks the whole private view",()=>{
 vi.stubGlobal("isSecureContext",true);
 render(<PrivateFinance/>);
 fireEvent.click(screen.getByRole("button",{name:"Open test workspace"}));
 fireEvent.click(screen.getByRole("button",{name:"Start a new vault"}));
 expect(document.getElementById("pf-guidance")).toBeNull();
 fireEvent.click(screen.getByRole("button",{name:/Plan & compare/}));
 expect(document.getElementById("pf-guidance")).not.toBeNull();
 fireEvent.click(screen.getByRole("button",{name:"Hide amounts"}));
 expect(document.querySelector("fieldset")?.hidden).toBe(true);
 expect(screen.getByText("Private details hidden")).toBeTruthy();
 fireEvent.click(screen.getByRole("button",{name:"Show amounts"}));
 expect(document.querySelector("fieldset")?.hidden).toBe(false);
 expect(document.getElementById("pf-guidance")).not.toBeNull();
});

it("keeps automatic source mounted while only the requested workflow is visible",()=>{
 vi.stubGlobal("isSecureContext",true);
 render(<PrivateFinance/>);
 fireEvent.click(screen.getByRole("button",{name:"Open test workspace"}));
 fireEvent.click(screen.getByRole("button",{name:"Start a new vault"}));
 expect(document.getElementById("pf-money")).toBeNull();
 const source=document.getElementById("pf-capture");
 expect(source?.hidden).toBe(true);
 fireEvent.click(screen.getByRole("button",{name:/Payment coverage/}));
 expect(document.getElementById("pf-capture")).toBe(source);
 expect(source?.hidden).toBe(false);
 fireEvent.click(screen.getByRole("button",{name:/Financial home/}));
 expect(source?.hidden).toBe(true);
});

it("searches only workspace names, preserves report filters and masks navigation and notifications",()=>{
 vi.stubGlobal("isSecureContext",true);
 render(<PrivateFinance/>);
 fireEvent.click(screen.getByRole("button",{name:"Open test workspace"}));
 fireEvent.click(screen.getByRole("button",{name:"Start a new vault"}));
 fireEvent.change(screen.getByLabelText("Appearance"),{target:{value:"dark"}});
 expect(document.querySelector("main")?.getAttribute("data-theme")).toBe("dark");
 const search=screen.getByRole("searchbox",{name:"Find a workspace"});
 fireEvent.change(search,{target:{value:"calendar reports"}});
 fireEvent.click(screen.getByRole("button",{name:"Calendar & reports",exact:true}));
 fireEvent.click(screen.getByRole("button",{name:"90 days",exact:true}));
 fireEvent.click(screen.getByRole("button",{name:/Financial home/}));
 fireEvent.click(screen.getByRole("button",{name:/Calendar & reports/}));
 expect(screen.getByRole("button",{name:"90 days",exact:true}).getAttribute("aria-pressed")).toBe("true");
 fireEvent.click(screen.getByRole("button",{name:"Hide amounts"}));
 expect(screen.queryByRole("searchbox")).toBeNull();
 expect(screen.queryByRole("button",{name:"Notifications"})).toBeNull();
 fireEvent.click(screen.getByRole("button",{name:"Show amounts"}));
 expect(screen.getByRole("searchbox")).toBeTruthy();
 fireEvent.change(screen.getByLabelText("Appearance"),{target:{value:"system"}});
});
