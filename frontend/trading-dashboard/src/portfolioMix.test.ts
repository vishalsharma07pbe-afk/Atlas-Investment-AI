import {describe,expect,it} from "vitest";
import {buildMix,redirectSip,type MixInput} from "./portfolioMix";

const base:MixInput={
  priced_value:200000,
  asset_exposure:[{label:"MUTUAL_FUND",weight_percent:50},{label:"EQUITY",weight_percent:50}],
  fund_category_exposure:[{label:"Large Cap",weight_percent:60},{label:"Debt",weight_percent:40}],
  fund_category_coverage_percent:100,
};
describe("portfolio mix",()=>{
  it("derives fund value and keeps unknown categories unassigned",()=>{
    const m=buildMix({...base,fund_category_exposure:[{label:"Unknown",weight_percent:30},{label:"Large Cap",weight_percent:70}],fund_category_coverage_percent:70});
    expect(m.fundValue).toBe(100000);
    expect(m.categories.map(c=>[c.label,c.known])).toEqual([["Large Cap",true],["Not classified",false]]);
  });
  it("shows sectors only with dated classified data",()=>{
    expect(buildMix(base).sectors).toEqual([]);
    const m=buildMix({...base,look_through:{portfolio_date:"2026-11-30",sector_classified_portfolio_percent:40,sector_exposures:[{sector:"banks",portfolioPercent:25}]}});
    expect([m.sectors.length,m.sectorDate,m.sectorCoverage]).toEqual([1,"2026-11-30",40]);
  });
  it("redirect gives known-answer before and after with no growth",()=>{
    const r=redirectSip(buildMix(base),1000,12,"Large Cap","Debt")!;
    const get=(s:{label:string;percent:number}[],l:string)=>s.find(x=>x.label===l)!.percent;
    expect(r.added).toBe(12000);
    expect(get(r.before,"Large Cap")).toBeCloseTo(72000/112000*100,6);
    expect(get(r.after,"Debt")).toBeCloseTo(52000/112000*100,6);
    expect(r.after.reduce((a,s)=>a+s.percent,0)).toBeCloseTo(100,6);
  });
  it("refuses redirect without fund value, known categories or sane inputs",()=>{
    const m=buildMix(base);
    expect(redirectSip({...m,fundValue:null},1000,12,"Large Cap","Debt")).toBeNull();
    expect(redirectSip(m,0,12,"Large Cap","Debt")).toBeNull();
    expect(redirectSip(m,1000,12,"Large Cap","Large Cap")).toBeNull();
    expect(redirectSip(m,1000,12,"Large Cap","Gold")).toBeNull();
    expect(redirectSip(m,1000,0,"Large Cap","Debt")).toBeNull();
  });
});
