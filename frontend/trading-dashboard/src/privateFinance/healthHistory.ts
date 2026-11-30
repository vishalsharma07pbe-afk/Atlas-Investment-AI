// Observations of the actual reviewed ledger, not retroactively generated scores.
import {day,validate,type Ledger} from "./ledger";
import {financialHealth} from "./financialHealth";
export type HealthPoint={date:string;checked:boolean;unsettled:boolean;monthly:number|null;cashBoundary:number|null;debt:number;unclassified:number;priorityActions:number};
const validDate=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v&&v<=day();
const amount=(v:unknown):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=0&&v<=1000000000000000;
export function readHealthHistory(raw:unknown):HealthPoint[]{
 if(!Array.isArray(raw)||raw.length>3660)throw Error("Health history limit");
 const rows=raw.map(v=>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="cashBoundary,checked,date,debt,monthly,priorityActions,unclassified,unsettled")throw Error("Unexpected health history fields");
 const p=v as Record<string,unknown>;
 if(!validDate(p.date)||typeof p.checked!=="boolean"||typeof p.unsettled!=="boolean"||p.monthly!==null&&!amount(p.monthly)||p.cashBoundary!==null&&!amount(p.cashBoundary)||!amount(p.debt)||!amount(p.unclassified)||!amount(p.priorityActions)||p.priorityActions>100||(!p.checked||p.unsettled)&&(p.monthly!==null||p.cashBoundary!==null))throw Error("Invalid health observation");
 return {date:p.date,checked:p.checked,unsettled:p.unsettled,monthly:p.monthly as number|null,cashBoundary:p.cashBoundary as number|null,debt:p.debt,unclassified:p.unclassified,priorityActions:p.priorityActions};
 });
 if(rows.some((p,i)=>i>0&&rows[i-1].date>=p.date))throw Error("Health history must be chronological");
 return rows;
}
export function recordHealth(l:Ledger,now=day()){
 if(now!==day())throw Error("Only today's review may be recorded");
 const h=financialHealth(l,now),point:HealthPoint={date:now,checked:h.checked,unsettled:h.unsettled,monthly:h.checked&&!h.unsettled?h.monthly:null,cashBoundary:h.checked&&!h.unsettled?h.cashBoundary:null,debt:h.loanDebt+h.cardDebt,unclassified:h.unclassified,priorityActions:h.actions.filter(a=>a.priority===1).length};
 const prior=l.operations.healthHistory??[];
 if(prior.some(p=>p.date===now&&JSON.stringify(p)===JSON.stringify(point)))return l;
 return validate({...l,operations:{...l.operations,healthHistory:[...prior.filter(p=>p.date!==now),point].sort((a,b)=>a.date.localeCompare(b.date)).slice(-3660)}});
}
export function readHealthAuto(raw:unknown):boolean{
 if(typeof raw!=="boolean")throw Error("Invalid automatic health observation preference");
 return raw;
}
export function recordHealthIfEnabled(l:Ledger):Ledger{
 return l.operations.healthAuto===true?recordHealth(l):l;
}
export function recordDailyHealthIfDue(l:Ledger):Ledger{
 return l.operations.healthAuto===true&&!l.operations.healthHistory?.some(p=>p.date===day())?recordHealth(l):l;
}
export function setHealthAuto(l:Ledger,enabled:boolean):Ledger{
 const next=validate({...l,operations:{...l.operations,healthAuto:readHealthAuto(enabled)}});
 return recordHealthIfEnabled(next);
}
export function healthProgress(l:Ledger,now:string,days=90){
 if(!validDate(now)||![30,90,365].includes(days))throw Error("Invalid health history range");
 const start=new Date(Date.parse(now+"T00:00:00Z")-(days-1)*86400000).toISOString().slice(0,10),rows=(l.operations.healthHistory??[]).filter(p=>p.date>=start&&p.date<=now),first=rows[0],last=rows[rows.length-1];
 const comparable=rows.length>1&&first.checked&&last.checked&&!first.unsettled&&!last.unsettled;
 return {rows,first,last,monthlyChange:comparable&&first.monthly!==null&&last.monthly!==null?last.monthly-first.monthly:null,debtChange:comparable?last.debt-first.debt:null,reviewChange:rows.length>1?last.priorityActions-first.priorityActions:null};
}
