/** @vitest-environment jsdom */
import {afterEach,expect,it} from "vitest";
import {cleanup,render,screen,within} from "@testing-library/react";
import SectorPriceView from "./SectorPriceView";
afterEach(cleanup);
it("shows only measured peer differences and preserves unavailable industry data",()=>{
 const w={stock_return_percent:5,peer_median_return_percent:2,difference_pp:3,peer_count:5,peers_below:3,peers_equal:0,peers_above:2,peer_percentile:60,first_date:"2026-10-01",last_date:"2026-11-27",calendar_status:"MATCHED_STORED_NSE_INDEX_SESSIONS",source_code:"TEST"};
 render(<SectorPriceView report={{exchange:"NSE",isin:"INE002A01018",id:1,as_of:"2026-11-27",sector:"Energy",industry:null,sector_windows:{"20":w},industry_windows:{},notice:"Sample only"}}/>);
 const chart=screen.getByLabelText("20 observations · relative peer performance");
 expect(within(chart).getByText("3.00 pp")).toBeTruthy();
 expect(within(chart).getByText("—")).toBeTruthy();
});
