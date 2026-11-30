import {describe,it,expect} from "vitest";
import {portfolioPacket,validatePortfolioPacket} from "../portfolioSnapshot";
import {applyPortfolioSnapshot} from "./portfolioImport";
import {emptyLedger} from "./ledger";
const now=new Date("2025-01-10T12:00:00Z"),id=()=>"00000000-0000-4000-8000-000000000001";
const row={asset_type:"EQUITY",market_value:123.45,price_as_of:"2025-01-09T12:00:00Z",symbol:"not exported",notes:"not exported"};
const a={holdingCount:1,unpricedHoldings:0,valuationComplete:true,pricedMarketValue:123.45};
describe("one-way aggregate portfolio transfer",()=>{
 it("exports only the permitted total and date and replaces rather than duplicates",()=>{
  const p=portfolioPacket([row],a,now)!;
  expect(p).toEqual({schema_version:1,currency:"INR",kind:"ATLAS recorded portfolio",valued_on:"2025-01-09",paise:12345});
  const l=applyPortfolioSnapshot(emptyLedger(),p,id,now);
  expect(applyPortfolioSnapshot(l,p,id,now)).toBe(l);
  const next=applyPortfolioSnapshot(l,{...p,paise:15000},id,now);
  expect(next.assets).toHaveLength(1);expect(next.assets[0].valuePaise).toBe(15000);
  expect(()=>validatePortfolioPacket({...p,symbol:"private"},now)).toThrow();
 });
 it("withholds partial, stale, unsupported and inconsistent snapshots",()=>{
  expect(portfolioPacket([row],{...a,valuationComplete:false},now)).toBeNull();
  expect(portfolioPacket([{...row,price_as_of:"2024-12-01"}],a,now)).toBeNull();
  expect(portfolioPacket([{...row,asset_type:"OTHER"}],a,now)).toBeNull();
  expect(portfolioPacket([row],{...a,pricedMarketValue:999},now)).toBeNull();
 });
});
