// One-way, user-initiated export of an aggregate recorded portfolio valuation.
// Never exports symbols, positions, account identities, costs or notes.
export type PortfolioPacket={schema_version:1;currency:"INR";kind:"ATLAS recorded portfolio";valued_on:string;paise:number};
type Holding={asset_type:string;market_value:number|null;price_as_of:string|null};
type Analysis={holdingCount:number;unpricedHoldings:number;valuationComplete:boolean;pricedMarketValue:number};
const MAX=100000000000;
function indiaDay(date:Date){
 const p=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(date);
 return ["year","month","day"].map(t=>p.find(x=>x.type===t)?.value).join("-");
}
export function validatePortfolioPacket(v:unknown,now=new Date()):PortfolioPacket{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="currency,kind,paise,schema_version,valued_on")throw Error("Invalid portfolio packet");
 const a=v as Record<string,unknown>;
 if(a.schema_version!==1||a.currency!=="INR"||a.kind!=="ATLAS recorded portfolio"||typeof a.paise!=="number"||!Number.isSafeInteger(a.paise)||a.paise<0||a.paise>MAX||typeof a.valued_on!=="string"||!/^20\d\d-\d\d-\d\d$/.test(a.valued_on))throw Error("Invalid portfolio packet");
 const date=new Date(a.valued_on+"T00:00:00Z");
 if(!Number.isFinite(+date)||date.toISOString().slice(0,10)!==a.valued_on||a.valued_on>indiaDay(now)||a.valued_on<indiaDay(new Date(+now-7*86400000)))throw Error("Portfolio valuation is stale or invalid");
 return {schema_version:1,currency:"INR",kind:"ATLAS recorded portfolio",valued_on:a.valued_on,paise:a.paise};
}
export function portfolioPacket(holdings:Holding[],analysis:Analysis|null,now=new Date()):PortfolioPacket|null{
 if(!analysis||!analysis.valuationComplete||analysis.unpricedHoldings!==0||analysis.holdingCount!==holdings.length||!holdings.length||!Number.isFinite(analysis.pricedMarketValue))return null;
 let paise=0,oldest=+now;
 for(const h of holdings){
  if(!["EQUITY","MUTUAL_FUND"].includes(h.asset_type)||typeof h.market_value!=="number"||!Number.isFinite(h.market_value)||h.market_value<0||!h.price_as_of)return null;
  const asOf=Date.parse(h.price_as_of);
  if(!Number.isFinite(asOf)||asOf>+now||asOf<+now-7*86400000)return null;
  oldest=Math.min(oldest,asOf);paise+=Math.round(h.market_value*100);
 }
 // Permit independent rounding per holding, never export a materially
 // inconsistent portfolio summary from two different API snapshots.
 if(Math.abs(paise-Math.round(analysis.pricedMarketValue*100))>holdings.length||!Number.isSafeInteger(paise)||paise>MAX)return null;
 return validatePortfolioPacket({schema_version:1,currency:"INR",kind:"ATLAS recorded portfolio",valued_on:indiaDay(new Date(oldest)),paise},now);
}

export type PortfolioObservation={schema_version:2;currency:"INR";observed_at:string;valuation:PortfolioPacket|null};
export function portfolioObservation(packet:PortfolioPacket|null,now=new Date()):PortfolioObservation{
 let valuation:PortfolioPacket|null=null;
 if(packet)try{valuation=validatePortfolioPacket(packet,now);}catch{/* stale source is unavailable, not zero */}
 return {schema_version:2,currency:"INR",observed_at:now.toISOString(),valuation};
}
export function validatePortfolioObservation(raw:unknown,now=new Date()):PortfolioObservation{
 if(!raw||typeof raw!=="object"||Array.isArray(raw)||Object.keys(raw).sort().join(",")!=="currency,observed_at,schema_version,valuation")throw Error("Invalid local portfolio observation");
 const p=raw as Record<string,unknown>;
 if(p.schema_version!==2||p.currency!=="INR"||typeof p.observed_at!=="string")throw Error("Invalid local portfolio observation");
 const t=new Date(p.observed_at);
 if(!Number.isFinite(+t)||t.toISOString()!==p.observed_at||+t>+now+5000||+t<+now-600000)throw Error("Portfolio source is stale");
 return {schema_version:2,currency:"INR",observed_at:p.observed_at,valuation:p.valuation===null?null:validatePortfolioPacket(p.valuation,now)};
}
