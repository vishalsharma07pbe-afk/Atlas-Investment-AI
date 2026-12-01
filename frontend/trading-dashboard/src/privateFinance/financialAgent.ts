// Read-only, deterministic agent orchestration inside the private compartment.
// No raw conversation storage, external calls, arbitrary execution or financial writes.
import {activeEntries,day,type Ledger} from "./ledger";
import {routeQuestionPlan,localAnswerPlan,type Query,type LocalAnswer} from "./localQuestions";
import {financialHealth} from "./financialHealth";
import {integratedPlan} from "./integratedPlan";

export type AgentRequest={kind:"tools";queries:Query[]}|{kind:"afford";paise:number|null}|{kind:"guidance";topic:"tax"|"invest"|"protection"|"property"|"savings"};
const aliases:Record<string,string>={
 "review my finances":"financial health and how much can i save and compare spending and can i cover upcoming payments",
 "how am i doing financially":"financial health and how much can i save",
 "where did my money go":"spending",
 "where did my money go this month":"spending",
 "where did my money go last month":"spending last month",
 "analyze my spending":"spending and compare spending and spending breakdown",
 "review my expenses":"spending and compare spending",
 "grow my wealth":"net worth and how much can i invest and my goals",
 "plan my future":"my goals and how much can i save and emergency fund",
 "what should i do next":"financial health",
 "what are my priorities":"financial health",
 "how much can i invest each month":"how much can i invest",
 "show my portfolio":"net worth and investments",
};
const normalize=(s:string)=>s.trim().toLowerCase().replace(/[?!.]+$/,"").replace(/\s+/g," ");
const shiftMonth=(now:string,delta:number)=>new Date(Date.UTC(Number(now.slice(0,4)),Number(now.slice(5,7))-1+delta,1)).toISOString().slice(0,7);
export function agentRoute(raw:string,now=day(),prior:AgentRequest|null=null):AgentRequest|null{
 if(typeof raw!=="string"||!raw.trim()||raw.length>180||/[@<>]|https?:|[\r\n]/i.test(raw))return null;
 const text=normalize(raw);
 // Bounded compound affordability phrasing; never forward free text or identities.
 const compound=text.match(/^(can i afford.+?) while paying (?:my )?(?:emis|loans) and (?:continuing|paying|keeping) (?:my )?sips$/);
 if(compound){const r=agentRoute(compound[1],now,prior);return r?.kind==="afford"?r:null;}
 // Explicitly bounded purchase amounts, never account/card identifiers.
 const purchase=text.match(/^can i afford(?: (?:a|an|this))?(?: (?:car|house|phone|purchase))?(?: (?:for|costing))? (?:₹|rs\.? |inr )?([0-9]{1,6}(?:\.[0-9]{1,2})?)\s*(lakh|lakhs|lac|crore|crores|k)?(?: (?:car|house|phone|purchase))?$/);
 if(purchase){const unit=purchase[2]??"",factor=unit.startsWith("crore")?10000000:unit.startsWith("la")?100000:unit==="k"?1000:1;const paise=Math.round(Number(purchase[1])*factor*100);return Number.isSafeInteger(paise)&&paise>0&&paise<=1e12?{kind:"afford",paise}:null;}
 if(/[0-9]{7,}/.test(raw))return null;
 if(/^can i afford(?: (?:a|an|this))?(?: (?:car|house|phone|purchase|it))?$/.test(text))return {kind:"afford",paise:null};
 if(/^(?:optimize my taxes|how can i reduce my taxes|compare tax regimes|tax planning|review my taxes)$/.test(text))return {kind:"guidance",topic:"tax"};
 if(/^(?:what should i invest in|review my investments|investment opportunities|improve my portfolio)$/.test(text))return {kind:"guidance",topic:"invest"};
 if(/^(?:review my insurance|insurance planning|do i have enough insurance)$/.test(text))return {kind:"guidance",topic:"protection"};
 if(/^(?:rent or buy|property planning|buy a house)$/.test(text))return {kind:"guidance",topic:"property"};
 if(/^(?:compare savings schemes|ppf or nps|savings schemes)$/.test(text))return {kind:"guidance",topic:"savings"};
 if(prior?.kind==="tools"&&prior.queries.length===1){
  const previous=prior.queries[0];
  if(["spending","income","investment","behavior"].includes(previous.tool)){
   if(/^(?:what about |and )?(?:last|this) month$/.test(text))return {kind:"tools",queries:[{...previous,month:shiftMonth(now,text.includes("last")?-1:0)}]};
   const date=text.match(/^(?:what about |and )?(20\d\d-(?:0[1-9]|1[0-2]))$/);
   if(date&&date[1]<=now.slice(0,7))return {kind:"tools",queries:[{...previous,month:date[1]}]};
  }
 }
 const q=routeQuestionPlan(aliases[text]??raw,now);
 return q?{kind:"tools",queries:q}:null;
}
export function requestLabel(r:AgentRequest):string{
 if(r.kind==="afford")return "Purchase affordability";
 if(r.kind==="guidance")return ({tax:"Tax planning",invest:"Investment review",protection:"Protection review",property:"Property planning",savings:"Savings schemes"})[r.topic];
 return r.queries.map(q=>({spending:"Spending",income:"Income",wealth:"Wealth",goals:"Goals",upcoming:"Upcoming payments",reserve:"Emergency reserves",review:"Attention list",budget:"Budgets",saving:"Saving capacity",debt:"Debt",calendar:"Calendar",investment:"Investment activity",health:"Financial health",cards:"Credit cards",behavior:"Expense behavior",comparison:"Spending comparison"})[q.tool]+(q.category?" · "+q.category:"")+(["spending","income","investment","behavior"].includes(q.tool)?" · "+q.month:"")).join(" · ");
}
export function agentAnswers(r:AgentRequest,l:Ledger,now=day()):LocalAnswer[]{
 if(r.kind==="tools"){
  const hasRecords=activeEntries(l).length>0||l.assets.length>0;
  return localAnswerPlan(r.queries,l,now).map((a,i)=>!hasRecords&&["wealth","reserve","upcoming","behavior","debt"].includes(r.queries[i].tool)?{...a,rows:[],note:"No recorded balances or activity are available; zero cannot be inferred from missing data."}:a);
 }
 if(r.kind==="afford"){
  const p=integratedPlan(l,now),cap=p.cashBoundary,valid=cap!==null&&p.checked&&!p.unsettled;
  return [{title:"Purchase affordability · recorded cash scenario",rows:[...(r.paise===null?[]:[{label:"Purchase amount",amount:r.paise}]),{label:"Cash after recorded reserves and commitments",...(valid?{amount:cap}:{text:"Needs reconciled records"})},...(valid&&r.paise!==null?[{label:"Remaining after purchase (before other costs)",amount:cap-r.paise}]:[])],note:!valid?"I cannot assess affordability until balances, commitments, spending and reserve coverage are checked.":r.paise===null?"Enter a purchase amount, e.g. “Can I afford a 12 lakh car?” to compare against this cash scenario.":"This is a cash-only comparison, not an approval. Include taxes, fees, ongoing costs, emergency reserves and other goals before deciding.",workspace:"review",action:"pf-invest"}];
 }
 const guidance={tax:{title:"Tax planning",note:"Use confirmed annual facts and reviewed rules for a regime comparison. Receipts alone cannot establish taxable income.",action:"pf-guidance"},invest:{title:"Investment review",note:"Review allocation, liquidity, risk and goal fit before comparing products. A recorded portfolio is not evidence-qualified investment advice.",action:"pf-invest"},protection:{title:"Protection review",note:"Review recorded liabilities, dependents and policies; adequacy needs verified terms and coverage.",action:"pf-protection"},property:{title:"Property planning",note:"Compare rent, purchase costs, loan terms and legal checks using verified inputs.",action:"pf-guidance"},savings:{title:"Savings scheme comparison",note:"Compare eligibility, lock-ins, taxes and reviewed scheme rules before allocating money.",action:"pf-guidance"}}[r.topic];
 const supporting:Query[]=[{tool:r.topic==="invest"?"wealth":r.topic==="protection"?"debt":"saving",month:now.slice(0,7),category:null}];
 return [{...guidance,rows:[],workspace:"review"},...agentAnswers({kind:"tools",queries:supporting},l,now)];
}
export function agentPriorities(l:Ledger,now=day()){return financialHealth(l,now).actions.slice(0,3);}
