/** Home summary logic for the Portfolio Doctor (CO-23). Pure functions over what the review already holds. */
import type {CoachCard} from "./FundCoachCard";
import type {FundMovesSummary} from "./coachSession";

export const HOME_ATTENTION_LIMIT=3;
export type Tag=CoachCard["health"]["tag"];
export const TAG_ORDER:Tag[]=["STRONG","STEADY","WATCH","FADING","TOO_EARLY"];
export type HomeFund={id:number;code:string;name:string;tag:Tag;hasEvent:boolean;hasMove:boolean;weight:number};
export type Item={fund:HomeFund;rank:0|1|2|3;kind:"FADING"|"WATCH_EVENT"|"WATCH"|"MOVE"};
type HoldingLike={id:number;asset_type:string;exact_scheme_code?:number|string|null;weight_percent:number|null;coach_card?:CoachCard;symbol?:string;fund_history_evidence?:{scheme_name:string};fund_thesis_evidence?:{disclosure:{scheme_name:string}}};

/** Funds with a coach card, named from the review's own public list. Never present an unresolved numeric identifier as a fund name. */
export function homeFunds(holdings:HoldingLike[],summary?:FundMovesSummary):HomeFund[]{
 const names=new Map((summary?.funds??[]).map(f=>[f.scheme_code,f.name]));
 const out:HomeFund[]=[];
 for(const h of holdings){
  if(h.asset_type!=="MUTUAL_FUND"||!h.coach_card)continue;
  const code=String(h.exact_scheme_code??"");
  out.push({id:h.id,code,name:names.get(code)??h.fund_thesis_evidence?.disclosure.scheme_name??h.fund_history_evidence?.scheme_name??(h.symbol&&!/^\d+$/.test(h.symbol)?h.symbol:"Fund name unavailable"),tag:h.coach_card.health.tag,
   hasEvent:!!h.coach_card.events?.some(e=>e.raises_watch!==false),hasMove:!!h.coach_card.move,weight:h.weight_percent??0});
 }
 return out;
}
/** FADING, then WATCH with an event, then WATCH, then any other fund with a step. At most three; ties go to the bigger holding, then the name. */
export function attention(funds:HomeFund[]):Item[]{
 const items:Item[]=[];
 for(const f of funds){
  if(f.tag==="FADING")items.push({fund:f,rank:0,kind:"FADING"});
  else if(f.tag==="WATCH"&&f.hasEvent)items.push({fund:f,rank:1,kind:"WATCH_EVENT"});
  else if(f.tag==="WATCH")items.push({fund:f,rank:2,kind:"WATCH"});
  else if(f.hasMove)items.push({fund:f,rank:3,kind:"MOVE"});
 }
 return items.sort((a,b)=>a.rank-b.rank||b.fund.weight-a.fund.weight||a.fund.name.localeCompare(b.fund.name)).slice(0,HOME_ATTENTION_LIMIT);
}
export function counts(funds:HomeFund[]):Record<Tag,number>{
 const c={STRONG:0,STEADY:0,WATCH:0,FADING:0,TOO_EARLY:0} as Record<Tag,number>;
 for(const f of funds)c[f.tag]=(c[f.tag]??0)+1;
 return c;
}
