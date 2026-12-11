import {finite,fmt,signed} from "./ResearchVisuals";

export const RESEARCH_ROUTE="/api/v1/portfolio/held-stock-research";
export const DECISION_ROUTE="/api/v1/portfolio/held-stock-decisions";
export const DECISION_SCOPE="OWNER_LOCAL_HELD_EQUITY_RESEARCH";
export type Data=Record<string,unknown>;
export type Evidence={status:string;reason?:string;as_of?:string;source?:string;basis?:string;retrieved_at?:string;data?:Data};
export type Holding={
 id:number;instrument_id?:number|null;isin?:string|null;exchange?:string|null;
 security_name?:string;recorded_symbol:string;quantity:number;average_cost?:number|null;
 unrealized_pl_inr?:number|null;unrealized_return_pct?:number|null;equity_weight_pct?:number|null;
 price_evidence?:Evidence|null;research?:{domains?:Record<string,Evidence>};
};
export type Research={
 scope:string;summary:Data;holdings:Holding[];coverage:Record<string,Record<string,number>>;
};
export type Revision={revision:number;generated_at:string};
export type Plan={
 holding_id:number;instrument_id?:number|null;isin?:string|null;exchange?:string|null;
 position?:Data;primary_action?:string;conditions?:string[];reason?:string;
 candidates?:{action:string;status:string;preferred:boolean;condition?:string}[];
 thesis?:{state?:string;reason?:string};confidence?:Data;root_causes?:Data[];checkpoint?:Data;
 coaching?:Data;price_plan?:Data;outlook?:Data;averaging?:Data;local_independent_challenge?:Data;
 evidence_references?:Data[];equity_weight_pct?:number;
};
export type Decisions={
 scope:string;methodology:string;status:string;expires_at?:string;last_checked_at?:string;
 holdings?:Plan[];previous_revisions?:Revision[];portfolio?:Data;
};
export type MandateSummary={active?:boolean;availability?:string;mandate?:{cash?:number;reserve?:number}};

export const ACTIONS:Record<string,string>={
 HOLD_MONITOR:"Hold and monitor",
 WAIT_BETTER_ENTRY:"Wait for a better entry",
 CONDITIONAL_ACCUMULATION:"Consider adding if conditions hold",
 AVERAGE_GRADUALLY:"Review a gradual addition",
 PAUSE_ADDITIONAL_INVESTMENT:"Pause adding money",
 PARTIAL_PROFIT_BOOKING:"Review taking some profit",
 REDUCE_EXPOSURE:"Review reducing exposure",
 EXIT_REVIEW:"Review whether to exit",
 INSUFFICIENT_EVIDENCE:"Wait for more evidence",
};
export const CHECKPOINTS:Record<string,string>={
 NEXT_AUTHORIZED_ISSUER_DOCUMENT_OR_THESIS_REVIEW:"Next company filing or thesis review",
 NEXT_VALIDATED_SESSION_AND_ENTRY_RECHECK:"Next verified trading session and entry review",
 NEXT_COMPARABLE_RESULTS_OR_MATERIAL_DISCLOSURE:"Next comparable results or significant company filing",
};
const REASONS:Record<string,string>={
 COMPARABLE_GROWTH_EVIDENCE_REQUIRED:"Revenue and profit need a matching prior-year quarter before we can assess the trend.",
 CURRENT_COMPARABLE_ANNUAL_AND_QUARTERLY_EARNINGS_REQUIRED:"Comparable annual and quarterly results are needed to assess how the business is doing.",
 CONFLICTING_ISSUER_EVIDENCE:"Company sources disagree and need reconciliation before a conclusion.",
 QUARTER_MUST_FOLLOW_ANNUAL_PERIOD:"The next comparable quarter must be after the annual reporting period.",
 ISSUER_MATCHED_QUARTER_IMPROVED_AND_FISCAL_PROFIT_POSITIVE:"The company reported higher sales and profit than in the same quarter last year.",
 POSITIVE_ANNUAL_AND_QUARTERLY_EARNINGS:"The available annual and quarterly results show a profit.",
 MATCHED_ANNUAL_AND_QUARTERLY_REVENUE_AND_PROFIT_IMPROVED:"Comparable annual and quarterly results show higher sales and profit.",
};
export const title=(h:Holding)=>h.security_name||h.recorded_symbol;
export const money=(value:unknown)=>finite(value)?"₹"+fmt(value):"Unavailable";
export const pnl=(value:unknown)=>finite(value)?(value<0?"−":value>0?"+":"")+money(Math.abs(value)):"Unavailable";
export const percent=(value:unknown)=>finite(value)?signed(value):"Unavailable";
export const exactPercent=(value:unknown)=>finite(value)?fmt(value)+"%":"Unavailable";
export const text=(v:unknown)=>typeof v==="string"&&v.trim()?v:undefined;
export const words=(v:unknown)=>text(v)?.replace(/[_-]+/g," ").toLowerCase()??"Unavailable";
export const object=(v:unknown):Data=>v&&typeof v==="object"&&!Array.isArray(v)?v as Data:{};
export const rows=(v:unknown):Data[]=>Array.isArray(v)?v.filter(x=>x&&typeof x==="object"&&!Array.isArray(x)):[];
export const strings=(v:unknown):string[]=>Array.isArray(v)?v.filter((x):x is string=>typeof x==="string"&&!!x.trim()):[];
export function dateLabel(value:unknown){
 const day=text(value);
 if(!day)return undefined;
 const exact=/^\d{4}-\d{2}$/.test(day)?day+"-01":day;
 const parsed=new Date(exact);
 if(!Number.isFinite(parsed.getTime()))return undefined;
 return new Intl.DateTimeFormat("en-IN",{day:exact===day?"numeric":undefined,month:"short",year:"numeric",timeZone:"Asia/Kolkata"}).format(parsed);
}
export function sourceLink(value:unknown){
 if(typeof value!=="string")return undefined;
 try{
  const u=new URL(value);
  return u.protocol==="https:"&&!u.username&&!u.password?u.href:undefined;
 }catch{return undefined;}
}
export function evidenceStatus(status?:string){
 switch(status){
  case "FRESH":return "Current";
  case "PARTIAL":return "Partial evidence";
  case "STALE":return "Out of date";
  case "WITHHELD":return "Under review";
  case "PENDING":return "Evidence pending";
  case "IDENTITY_REQUIRED":return "Listing needs confirmation";
  default:return "Unavailable";
 }
}
export const domain=(h:Holding,name:string)=>h.research?.domains?.[name];
export const usable=(d?:Evidence|null)=>d?.status==="FRESH"||d?.status==="PARTIAL";
export const verifiedMark=(h:Holding)=>h.price_evidence?.status==="FRESH"?h.price_evidence.data?.amount_inr:undefined;

export function activeDecision(report?:Decisions|null, now=Date.now()){
 const expires=Date.parse(report?.expires_at??"");
 return report?.scope===DECISION_SCOPE&&report.methodology==="HELD-STOCK-DECISION-2"&&report.status==="CURRENT"&&expires>now;
}
export function matchesPlan(holding:Holding,plan:Plan){
 return holding.id===plan.holding_id&&holding.instrument_id===plan.instrument_id&&holding.exchange===plan.exchange&&holding.isin===plan.isin&&
  holding.quantity===plan.position?.quantity&&(finite(holding.average_cost)&&holding.average_cost>0
   ?holding.average_cost===plan.position?.recorded_average_inr:plan.position?.recorded_average_inr==null);
}
export function supportedAction(plan?:Plan){
 const action=plan?.primary_action;
 return action&&Object.prototype.hasOwnProperty.call(ACTIONS,action)&&plan.candidates?.some(c=>c.action===action&&c.preferred===true&&c.status==="SUPPORTED_CONDITIONAL_REVIEW")?action:undefined;
}
export function reason(plan:Plan){
 const basis=plan.thesis?.reason;
 const preferred=plan.candidates?.find(c=>c.preferred===true);
 const action=supportedAction(plan);
 if((action==="INSUFFICIENT_EVIDENCE"||action==="HOLD_MONITOR")&&basis&&REASONS[basis])return REASONS[basis];
 const cause=rows(plan.root_causes).find(c=>c.support==="SUPPORTED_EXPLANATION"||c.support==="CONFIRMED_EVIDENCE");
 return text(preferred?.condition)||text(cause?.reason)||"Review the source evidence at the next checkpoint.";
}
export function actionLabel(h:Holding,plan?:Plan){
 const action=supportedAction(plan);
 if(action)return ACTIONS[action];
 return h.instrument_id==null?"Confirm listing":"Plan unavailable";
}
export function request<T>(route:string,signal:AbortSignal,init?:RequestInit):Promise<T>{
 return fetch(route,{...init,signal,cache:"no-store",credentials:"same-origin"}).then(response=>{
  if(!response.ok)throw new Error(String(response.status));
  return response.json() as Promise<T>;
 });
}
