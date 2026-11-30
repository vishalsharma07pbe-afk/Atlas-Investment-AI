// Observations captured at the time of a change, not backfilled market history.
import {activeEntries,day,summarize,type Ledger} from "./ledger";
import {wealth} from "./planning";
export type WealthPoint={date:string;cash:number;assets:number;liabilities:number;net:number;oldestAssetDate:string|null};
function date(v:unknown):v is string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;const d=new Date(v+"T00:00:00Z");return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v;}
function money(v:unknown):v is number{return typeof v==="number"&&Number.isSafeInteger(v)&&Math.abs(v)<=1000000000000000;}
export function validateHistory(v:unknown):WealthPoint[]{
 if(!Array.isArray(v)||v.length>3660)throw Error("Invalid wealth history");
 const out=v.map(raw=>{
  if(!raw||typeof raw!=="object"||Array.isArray(raw)||Object.keys(raw).sort().join(",")!=="assets,cash,date,liabilities,net,oldestAssetDate")throw Error("Unexpected wealth history fields");
  const p=raw as Record<string,unknown>;
  if(!date(p.date)||p.date>day()||!money(p.cash)||!money(p.assets)||p.assets<0||!money(p.liabilities)||p.liabilities<0||!money(p.net)||p.net!==p.cash+p.assets-p.liabilities||(p.oldestAssetDate!==null&&(!date(p.oldestAssetDate)||p.oldestAssetDate>p.date)))throw Error("Invalid recorded wealth observation");
  return {date:p.date,cash:p.cash,assets:p.assets,liabilities:p.liabilities,net:p.net,oldestAssetDate:p.oldestAssetDate as string|null};
 });
 if(out.some((p,i)=>i>0&&out[i-1].date>=p.date))throw Error("History must be unique and chronological");
 return out;
}
export function recordWealth(l:Ledger,now=day()):Ledger{
 if(now!==day())throw Error("Only today's observation can be captured");
 if(!activeEntries(l).length&&!l.assets.length)return l;
 const s=summarize(l,now.slice(0,7)),b=s.balances,w=wealth(l.assets,b,s.moneyInTransit);
 // Credit card refunds can leave a positive balance. Preserve it as a recorded
 // positive credit, not a negative liability or extra investment.
 const p:WealthPoint={date:now,cash:b.cash+b.online+Math.max(0,b.card),assets:w.noncash+s.moneyInTransit,liabilities:w.otherDebt+Math.max(0,-b.card),net:w.recordedNet,oldestAssetDate:w.oldest};
 const prior=l.wealthHistory.find(x=>x.date===now);
 if(prior&&JSON.stringify(prior)===JSON.stringify(p))return l;
 const history=[...l.wealthHistory.filter(x=>x.date!==now),p].sort((a,b)=>a.date.localeCompare(b.date)).slice(-3660);
 return {...l,wealthHistory:validateHistory(history)};
}
export function historyWindow(l:Ledger,now:string,days:number){
 if(!date(now)||!Number.isInteger(days)||days<1||days>3660)throw Error("Invalid history range");
 const cutoff=new Date(Date.parse(now+"T00:00:00Z")-(days-1)*86400000).toISOString().slice(0,10);
 return l.wealthHistory.filter(p=>p.date>=cutoff&&p.date<=now);
}
