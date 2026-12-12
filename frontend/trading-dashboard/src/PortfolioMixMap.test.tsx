// @vitest-environment jsdom
import {openReport} from "./workspaceTestActions";
import {afterEach,describe,expect,it} from "vitest";
import {cleanup,render,screen,fireEvent} from "@testing-library/react";
import PortfolioMixMap from "./PortfolioMixMap";

const data={priced_value:200000,
  asset_exposure:[{label:"MUTUAL_FUND",weight_percent:50}],
  fund_category_exposure:[{label:"Large Cap",weight_percent:60},{label:"Debt",weight_percent:40}],
  fund_category_coverage_percent:100};
afterEach(cleanup);
describe("PortfolioMixMap",()=>{
  it("shows the picture with a text equivalent, a plain sentence and no target claim",()=>{
    render(<PortfolioMixMap diversification={data}/>);
    expect(screen.getByRole("img",{name:/Large Cap 60\.0%, Debt 40\.0%/})).toBeTruthy();
    expect(screen.getByText(/biggest area is Large Cap/)).toBeTruthy();
    expect(screen.getByText(/No target mix has been recorded/)).toBeTruthy();
    expect(screen.queryByText(/overweight|underweight/i)).toBeNull();
  });
  it("states missing industry data instead of inventing it, and shows redirect before and after",()=>{
    render(<PortfolioMixMap diversification={data}/>);
    expect(screen.getByText(/no industry picture is shown/)).toBeTruthy();
  openReport("What if I send future SIP money somewhere else?");
    fireEvent.change(screen.getByLabelText(/Monthly SIP amount/),{target:{value:"1000"}});
    expect(screen.getByText(/add ₹12,000/)).toBeTruthy();
    expect(screen.getByRole("img",{name:"Mix if SIP is redirected: Large Cap 53.6%, Debt 46.4%"})).toBeTruthy();
  });
  it("renders nothing without fund categories",()=>{
    const {container}=render(<PortfolioMixMap diversification={{...data,fund_category_exposure:[]}}/>);
    expect(container.innerHTML).toBe("");
  });
});
