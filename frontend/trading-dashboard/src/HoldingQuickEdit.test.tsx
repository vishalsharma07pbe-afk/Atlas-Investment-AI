/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import HoldingQuickEdit from "./HoldingQuickEdit";

afterEach(cleanup);

describe("HoldingQuickEdit",()=>{
 it("recalculates invested amount, value and gain automatically and saves only units and average price",async()=>{
  const onSave=vi.fn().mockResolvedValue(undefined);
  render(<HoldingQuickEdit holding={{symbol:"RELIANCE",asset_type:"EQUITY",quantity:10,average_cost:100,last_price:120}} onSave={onSave}/>);
  fireEvent.click(screen.getByRole("button",{name:"Edit"}));
  fireEvent.change(screen.getByLabelText("Quantity"),{target:{value:"20"}});
  fireEvent.change(screen.getByLabelText("Average cost"),{target:{value:"90"}});
  expect(screen.getByText("₹1,800.00")).toBeTruthy();
  expect(screen.getByText("₹2,400.00")).toBeTruthy();
  expect(screen.getByText("₹600.00")).toBeTruthy();
  fireEvent.click(screen.getByRole("button",{name:"Save changes"}));
  await waitFor(()=>expect(onSave).toHaveBeenCalledWith(expect.objectContaining({symbol:"RELIANCE",quantity:20,averageCost:90,lastPrice:120})));
 });
});
