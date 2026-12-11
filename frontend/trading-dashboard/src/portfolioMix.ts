/** Pure helpers for the portfolio mix map. Arithmetic on recorded values only. */
export type MixInput={
  priced_value?:number;
  asset_exposure:{label:string;weight_percent:number}[];
  fund_category_exposure:{label:string;weight_percent:number}[];
  fund_category_coverage_percent:number|null;
  look_through?:{
    portfolio_date?:string;
    sector_classified_portfolio_percent?:number;
    sector_exposures?:{sector:string;portfolioPercent:number}[];
  };
};
export type Slice={label:string;percent:number;known:boolean};
export type Mix={
  fundValue:number|null;
  categories:Slice[];
  categoryCoverage:number|null;
  sectors:Slice[];
  sectorCoverage:number|null;
  sectorDate:string|null;
};
export const UNKNOWN_LABEL="Not classified";
const finite=(n:unknown):n is number=>typeof n==="number"&&Number.isFinite(n);

export function buildMix(d:MixInput):Mix{
  const fundWeight=d.asset_exposure.find(a=>a.label==="MUTUAL_FUND")?.weight_percent;
  const fundValue=finite(d.priced_value)&&finite(fundWeight)&&fundWeight>0?d.priced_value*fundWeight/100:null;
  const categories=d.fund_category_exposure.filter(c=>finite(c.weight_percent)&&c.weight_percent>0)
    .map(c=>c.label==="Unknown"?{label:UNKNOWN_LABEL,percent:c.weight_percent,known:false}:{label:c.label,percent:c.weight_percent,known:true})
    .sort((a,b)=>Number(b.known)-Number(a.known)||b.percent-a.percent);
  const lt=d.look_through;
  const sectors=(lt?.sector_exposures??[]).filter(s=>finite(s.portfolioPercent)&&s.portfolioPercent>0)
    .map(s=>({label:s.sector,percent:s.portfolioPercent,known:true}));
  return {fundValue,categories,categoryCoverage:d.fund_category_coverage_percent,sectors,
    sectorCoverage:sectors.length&&finite(lt?.sector_classified_portfolio_percent)?lt!.sector_classified_portfolio_percent!:null,
    sectorDate:sectors.length&&lt?.portfolio_date?lt.portfolio_date:null};
}

export type Redirect={months:number;added:number;before:Slice[];after:Slice[]};
/**
 * Compares two futures for the same new money: keep sending it to `from`, or send it to `to`.
 * No growth is assumed and nothing is sold. Returns null when the inputs cannot support it.
 */
export function redirectSip(mix:Mix,monthly:number,months:number,from:string,to:string):Redirect|null{
  if(mix.fundValue==null||!(monthly>0)||!Number.isInteger(months)||months<1||months>120||from===to)return null;
  const known=mix.categories.filter(c=>c.known);
  if(!known.some(c=>c.label===from)||!known.some(c=>c.label===to))return null;
  const added=monthly*months,total=mix.fundValue+added;
  const place=(target:string):Slice[]=>mix.categories.map(c=>({...c,
    percent:(mix.fundValue!*c.percent/100+(c.label===target?added:0))*100/total}))
    .sort((a,b)=>Number(b.known)-Number(a.known)||b.percent-a.percent);
  return {months,added,before:place(from),after:place(to)};
}
