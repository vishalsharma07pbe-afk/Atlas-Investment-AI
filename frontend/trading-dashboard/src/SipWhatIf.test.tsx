/** @vitest-environment jsdom */
import {openReport} from "./workspaceTestActions";
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import SipWhatIf,{WhatIfView,type WhatIfResult} from "./SipWhatIf";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
const result:WhatIfResult={years:10,assumed_annual_returns_pct:{careful:"6",middle:"9",hopeful:"12"},
 variants:[
  {variant:"current",monthly:"10000.00",monthly_change:"0.00",contributed:"1200000.00",contributed_change:"0.00",projected_value:{careful:"1639000.00",middle:"1930000.00",hopeful:"2300000.00"},projected_value_change:{careful:"0.00",middle:"0.00",hopeful:"0.00"}},
  {variant:"raised",monthly:"12500.00",monthly_change:"2500.00",contributed:"1500000.00",contributed_change:"300000.00",projected_value:{careful:"2049000.00",middle:"2412000.00",hopeful:"2875000.00"},projected_value_change:{careful:"410000.00",middle:"482000.00",hopeful:"575000.00"}},
  {variant:"lowered",monthly:"7500.00",monthly_change:"-2500.00",contributed:"900000.00",contributed_change:"-300000.00",projected_value:{careful:"1229000.00",middle:"1447000.00",hopeful:"1725000.00"},projected_value_change:{careful:"-410000.00",middle:"-482000.00",hopeful:"-575000.00"}}],
 summary:{raise:"Raising by 2500.00 a month puts in about 300000.00 more over 10 years.",lower:"Lowering by 2500.00 a month puts in about 300000.00 less over 10 years."},
 notice:"Illustrative only. The three return rates are assumptions, not forecasts."};

describe("SIP what-if",()=>{
 it("shows the three plans, the plain summary and the notice",()=>{
  render(<WhatIfView result={result}/>);
  expect(screen.getByText("As it is")).toBeTruthy();
  expect(screen.getByText("If you raise it")).toBeTruthy();
  expect(screen.getByText("If you lower it")).toBeTruthy();
  expect(screen.getByText(/Raising by 2500.00 a month/)).toBeTruthy();
  expect(screen.getByText(/not forecasts/)).toBeTruthy();
 });
 it("keeps the three return cases behind a report button",()=>{
  render(<WhatIfView result={result}/>);
  expect(screen.queryByRole("dialog")).toBeNull();
  openReport("See all three cases");
  expect(screen.getByRole("dialog").textContent).toContain("Careful (6% a year)");
 });
 it("posts the entered numbers and renders the answer",async()=>{
  const fetchMock=vi.fn(async()=>({ok:true,json:async()=>result}));vi.stubGlobal("fetch",fetchMock);
  render(<SipWhatIf/>);
  fireEvent.click(screen.getByText("Show the difference"));
  expect(await screen.findByText("If you raise it")).toBeTruthy();
  const [url,init]=fetchMock.mock.calls[0] as unknown as [string,{body:string}];
  expect(url).toBe("/intelligence/api/v1/intelligence/mutual-funds/sip-what-if");
  expect(JSON.parse(init.body)).toEqual({monthly_contribution:"10000",years:10,raise_pct:"25",lower_pct:"25"});
 });
 it("rejects non-numeric input without calling the server",async()=>{
  const fetchMock=vi.fn();vi.stubGlobal("fetch",fetchMock);
  render(<SipWhatIf/>);
  fireEvent.change(screen.getByLabelText("Monthly SIP now (₹)"),{target:{value:""}});
  fireEvent.click(screen.getByText("Show the difference"));
  expect((await screen.findByRole("alert")).textContent).toContain("numbers");
  expect(fetchMock).not.toHaveBeenCalled();
 });
});
