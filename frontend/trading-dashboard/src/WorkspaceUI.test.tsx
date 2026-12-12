/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,within} from "@testing-library/react";
import {FinancialChange,ReportDialog,WorkspaceChoicePicker,WorkspaceSections} from "./WorkspaceUI";
afterEach(cleanup);
describe("shared visual workspace",()=>{
 it("shows only the selected content and never stacks reports",()=>{
  const {container}=render(<WorkspaceSections label="Research sections" sections={[{id:"market",label:"Market",content:<p>Market snapshot</p>},{id:"funds",label:"Funds",content:<p>Fund list</p>}]}/>);
  expect(screen.getByText("Market snapshot")).toBeTruthy();
  expect(screen.queryByText("Fund list")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"Funds"}));
  expect(screen.queryByText("Market snapshot")).toBeNull();
  expect(screen.getByText("Fund list")).toBeTruthy();
  expect(screen.getByRole("button",{name:"Funds"}).getAttribute("aria-pressed")).toBe("true");
  expect(container.querySelector("details")).toBeNull();
 });
 it("mounts a full list only in a modal and restores the trigger and page scrolling",()=>{
  const original=document.body.style.overflow;
  render(<ReportDialog title="All funds"><p>Fourth fund</p></ReportDialog>);
  const trigger=screen.getByRole("button",{name:"All funds"});
  expect(screen.queryByText("Fourth fund")).toBeNull();
  fireEvent.click(trigger);
  const modal=screen.getByRole("dialog",{name:"All funds"});
  expect(within(modal).getByText("Fourth fund")).toBeTruthy();
  expect(document.body.style.overflow).toBe("hidden");
  fireEvent.click(within(modal).getByRole("button",{name:"Close report"}));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.body.style.overflow).toBe(original);
  expect(document.activeElement).toBe(trigger);
 });
 it("distinguishes gains, losses and unavailable financial observations",()=>{
  render(<><FinancialChange value={2}/><FinancialChange value={-3}/><FinancialChange value={null}/></>);
  expect(screen.getByText("+2.0%").className).toBe("atlas-gain");
  expect(screen.getByText("-3.0%").className).toBe("atlas-loss");
  expect(screen.getByText("—").className).toBe("");
 });
});

it("uses a searchable choice dialog for long lists and confirms exactly one selection",()=>{
 const select=vi.fn();const options=Array.from({length:12},(_,i)=>({id:String(i),label:"Option "+i}));
 const {container}=render(<WorkspaceChoicePicker label="Choose category" value="" options={options} onChange={select}/>);
 expect(container.querySelector("select")).toBeNull();
 expect(screen.queryByRole("dialog")).toBeNull();
 fireEvent.click(screen.getByRole("button",{name:"Choose category: Choose"}));
 const modal=screen.getByRole("dialog",{name:"Choose category"});
 fireEvent.change(within(modal).getByRole("searchbox"),{target:{value:"Option 11"}});
 expect(within(modal).queryByRole("button",{name:"Option 1"})).toBeNull();
 fireEvent.click(within(modal).getByRole("button",{name:"Option 11"}));
 expect(select).toHaveBeenCalledExactlyOnceWith("11");
 expect(screen.queryByRole("dialog")).toBeNull();
});

it("closes only the topmost nested search dialog on Escape and restores each opener",()=>{
 const overflow=document.body.style.overflow;
 render(<ReportDialog title="Edit holding"><ReportDialog title="Choose stock" focusSearch><input type="search" aria-label="Symbol"/></ReportDialog></ReportDialog>);
 const editor=screen.getByRole("button",{name:"Edit holding"});
 fireEvent.click(editor);
 const outer=screen.getByRole("dialog",{name:"Edit holding"});
 const picker=within(outer).getByRole("button",{name:"Choose stock"});
 fireEvent.click(picker);
 const inner=screen.getByRole("dialog",{name:"Choose stock"});
 const search=within(inner).getByRole("searchbox",{name:"Symbol"});
 expect(document.activeElement).toBe(search);
 fireEvent.keyDown(search,{key:"Escape",code:"Escape"});
 expect(screen.queryByRole("dialog",{name:"Choose stock"})).toBeNull();
 expect(screen.getByRole("dialog",{name:"Edit holding"})).toBe(outer);
 expect(document.activeElement).toBe(picker);
 expect(document.body.style.overflow).toBe("hidden");
 fireEvent.keyDown(picker,{key:"Escape",code:"Escape"});
 expect(screen.queryByRole("dialog")).toBeNull();
 expect(document.activeElement).toBe(editor);
 expect(document.body.style.overflow).toBe(overflow);
});
it("keeps a controlled report in sync with Escape",()=>{
 const change=vi.fn();
 const {rerender}=render(<ReportDialog title="Controlled" open={true} onOpenChange={change}><p>Content</p></ReportDialog>);
 fireEvent.keyDown(screen.getByRole("dialog",{name:"Controlled"}),{key:"Escape"});
 expect(change).toHaveBeenCalledExactlyOnceWith(false);
 rerender(<ReportDialog title="Controlled" open={false} onOpenChange={change}><p>Content</p></ReportDialog>);
 expect(screen.queryByRole("dialog")).toBeNull();
});
