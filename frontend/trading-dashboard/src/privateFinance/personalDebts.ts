import {activeEntries,day,type Ledger} from "./ledger";
import {linkCapitalActivity,undoCapitalActivity,type CapitalKind} from "./capitalActivities";
import type {Asset,PersonalDebtTerms} from "./planning";
import {validate} from "./ledger";

export function personalDebtOverview(l:Ledger,now=day()){
 return l.assets.filter(a=>a.personalDebt).map(a=>{
  const t=a.personalDebt!,history=(l.operations.capitalActivities??[]).filter(r=>r.assetId===a.id);
  const active=history.filter(r=>!r.reversedOn);
  return {...a,terms:t,history,principalPaid:active.slice(1).reduce((n,r)=>n+(r.principalPaise??0),0),interestPaid:active.reduce((n,r)=>n+r.interestPaise,0),feesPaid:active.reduce((n,r)=>n+r.feePaise,0),status:!active.length?"Reversed":a.valuePaise===0?"Closed":t.disputed?"Disputed":t.dueOn&&t.dueOn<now?"Overdue":"Open"};
 });
}
export function openPersonalDebt(l:Ledger,input:{entryId:string;direction:PersonalDebtTerms["direction"];alias:string;dueOn:string|null}):Ledger{
 const e=activeEntries(l).find(x=>x.id===input.entryId);
 if(!e||e.kind!==(input.direction==="Lent"?"Unclassified debit":"Unclassified credit"))throw Error("Choose an unclassified principal movement");
 const a:Asset={id:crypto.randomUUID(),kind:input.direction==="Lent"?"Other asset":"Other debt",valuePaise:0,valuedOn:e.date,maturityOn:null,personalDebt:{direction:input.direction,alias:input.alias,originalPaise:e.paise,openedOn:e.date,dueOn:input.dueOn,disputed:false}};
 return linkCapitalActivity({...l,assets:[...l.assets,a]},{entryId:e.id,assetId:a.id,kind:input.direction==="Lent"?"Personal lending":"Loan disbursement",principalPaise:e.paise,interestPaise:0,feePaise:0,observedValue:e.paise});
}
export function settlePersonalDebt(l:Ledger,input:{assetId:string;entryId:string;principalPaise:number;interestPaise:number;feePaise:number}):Ledger{
 const a=l.assets.find(x=>x.id===input.assetId&&x.personalDebt),e=activeEntries(l).find(x=>x.id===input.entryId);
 if(!a||!e||!a.personalDebt||!a.valuePaise||input.principalPaise<0||input.principalPaise>a.valuePaise)throw Error("Choose open personal debt and a recorded payment");
 const kind:CapitalKind=a.personalDebt.direction==="Lent"?"Personal recovery":"Loan repayment";
 if(kind==="Personal recovery"&&(input.interestPaise||input.feePaise||input.principalPaise!==e.paise))throw Error("Record received interest separately as interest income");
 return linkCapitalActivity(l,{...input,kind,observedValue:a.valuePaise-input.principalPaise});
}
export function revisePersonalDebt(l:Ledger,id:string,change:{dueOn:string|null;disputed:boolean}):Ledger{
 if(!l.assets.some(a=>a.id===id&&a.personalDebt))throw Error("Unknown personal debt");
 return validate({...l,assets:l.assets.map(a=>a.id===id&&a.personalDebt?{...a,personalDebt:{...a.personalDebt,...change}}:a)});
}
export function undoPersonalDebtActivity(l:Ledger,id:string):Ledger{
 const r=l.operations.capitalActivities?.find(x=>x.id===id&&!x.reversedOn);
 if(!r||!l.assets.some(a=>a.id===r.assetId&&a.personalDebt))throw Error("Unknown personal debt activity");
 return undoCapitalActivity(l,id);
}
