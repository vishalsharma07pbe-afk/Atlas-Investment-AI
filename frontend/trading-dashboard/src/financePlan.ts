// A bounded multi-domain planner. Existing typed calculators are the authority;
// this module never dispatches writes or transmits prompts.
import {financeIntent,type FinanceIntent} from "./financialContext";
import {agentRoute,requestLabel,type AgentRequest} from "./privateFinance/financialAgent";
import {day} from "./privateFinance/ledger";
export type FinanceStep={kind:"intent";intent:FinanceIntent}|{kind:"tool";request:AgentRequest};
const synonyms:Record<string,string>={
 "expenses":"review my expenses","my expenses":"review my expenses","spending":"review my expenses",
 "investments":"review my investments","my investments":"review my investments","portfolio":"review my investments","my portfolio":"review my investments",
 "tax":"review my taxes","taxes":"review my taxes","my taxes":"review my taxes","my tax":"review my taxes","itr":"review my taxes",
 "sips":"review my sips","my sips":"review my sips",
 "goals":"plan my goals","my goals":"plan my goals","saving capacity":"how much can i save",
};
export function financePlan(raw:string,now=day(),previous:AgentRequest|null=null):FinanceStep[]|null{
 if(typeof raw!=="string"||raw.length>180||!raw.trim()||/[@<>]|https?:|[\r\n]/i.test(raw))return null;
 const text=raw.trim().toLowerCase().replace(/[?!.]+$/,"").replace(/\s+/g," ");
 const single=(q:string):FinanceStep|null=>{
  const normalized=synonyms[q]??q;
  const intent=financeIntent(normalized);
  if(intent)return {kind:"intent",intent};
  const request=agentRoute(normalized,now,previous);
  return request?{kind:"tool",request}:null;
 };
 const first=single(text);
 if(first)return [first];
 const parts=text.split(/\s+(?:and then|and|then)\s+|;\s*/);
 if(parts.length<2||parts.length>4)return null;
 const steps:FinanceStep[]=[];
 for(const p of parts){const step=single(p);if(!step)return null;
  if(!steps.some(s=>JSON.stringify(s)===JSON.stringify(step)))steps.push(step);
 }
 return steps.length?steps:null;
}
export const intentLabels:Record<FinanceIntent,string>={review:"Financial review",investments:"Investment review",sip:"SIP review",tax:"Tax review",expenses:"Expense review",goals:"Goal planning"};
export function planTitle(steps:FinanceStep[]){return steps.map(s=>s.kind==="intent"?intentLabels[s.intent]:requestLabel(s.request)).join(" · ");}
