// Only typed, already recorded activity; no merchant identities or raw sources.
import {activeEntries,correct,day,validate,type Category,type Entry,type Ledger} from "./ledger";
export function categorize(l:Ledger,e:Entry,category:Category,remember:boolean):Ledger{
 if(category==="Review")throw Error("Choose a category");
 const next=correct(l,{id:crypto.randomUUID(),entryId:e.id,date:day(),action:"Category",category});
 if(!remember||e.kind!=="Expense")return next;
 const captured=l.captures.find(c=>c.event.id===e.id),sourceAlias=captured?.evidence?.sourceAlias;
 if(sourceAlias){
  const wallet=l.walletState.sourceBindings?.find(b=>b.sourceAlias===sourceAlias)?.walletId;
  if(!wallet||l.walletState.assignments.find(a=>a.entryId===e.id)?.legs[0]!==wallet||captured?.evidence?.transferAlias)throw Error("Approve the source and reconcile transfers before learning");
  const rules=l.operations.sourceRules??[],signer=captured?.signer??null;
  if(signer&&(captured?.confidence!=="Reported"||captured.status!=="Confirmed"))throw Error("Wait for authenticated final observation");
  const sourceCaptures=new Map(l.captures.filter(c=>c.evidence?.sourceAlias===sourceAlias&&(c.signer??null)===signer).map(c=>[c.event.id,c]));
  if(activeEntries(next).some(r=>sourceCaptures.has(r.id)&&r.kind==="Expense"&&r.method===e.method&&r.paise===e.paise&&r.category!=="Review"&&r.category!==category))throw Error("Conflicting observed categories; classify manually");
  const prior=rules.find(r=>r.sourceAlias===sourceAlias&&r.signer===signer&&r.method===e.method&&r.paise===e.paise);
  if(prior&&prior.category!==category)throw Error("Conflicting source rule");if(prior)return next;
  return validate({...next,operations:{...next.operations,sourceRules:[...rules,{id:crypto.randomUUID(),sourceAlias,signer,method:e.method,paise:e.paise,category}]}});
 }
 const existing=l.operations.rules.find(r=>r.method===e.method&&r.paise===e.paise);
 if(existing&&existing.category!==category)throw Error("Conflicting rule; review existing rule first");
 if(existing)return next;
 return validate({...next,operations:{...next.operations,rules:[...next.operations.rules,{id:crypto.randomUUID(),method:e.method,paise:e.paise,category}]}});
}
export function recurringCandidates(l:Ledger,now:string){
 const groups=new Map<string,Entry[]>();
 for(const e of activeEntries(l)){
  if(e.expenseSplit||e.date>now||e.kind!=="Expense"&&e.kind!=="Income"||e.kind==="Expense"&&e.category==="Review")continue;
  const k=[e.kind,e.method,e.kind==="Income"?e.incomeCategory??"Unclassified income":e.category,e.paise].join("/");
  const g=groups.get(k)??[];g.push(e);groups.set(k,g);
 }
 const result:{key:string;kind:"Other income"|"Other bill";category:Category;method:Entry["method"];paise:number;nextOn:string;observations:number}[]=[];
 for(const [key,rows] of groups){
  const sorted=rows.sort((a,b)=>a.date.localeCompare(b.date));
  const last=sorted.slice(-3);if(last.length!==3)continue;
  const dates=last.map(e=>Date.parse(e.date+"T00:00:00Z"));
  if(dates.some(x=>!Number.isFinite(x)))continue;
  const intervals=[(dates[1]-dates[0])/86400000,(dates[2]-dates[1])/86400000];
  if(intervals.some(x=>x<26||x>34))continue;
  const e=last[2],y=Number(e.date.slice(0,4)),m=Number(e.date.slice(5,7)),d=Number(e.date.slice(8));
  const nextOn=new Date(Date.UTC(y,m,Math.min(d,new Date(Date.UTC(y,m+1,0)).getUTCDate()))).toISOString().slice(0,10);
  if(nextOn<now||l.operations.commitments.some(c=>c.paise===e.paise&&c.repeat==="Monthly"&&((e.kind==="Income")===(c.kind==="Salary"||c.kind==="Other income"))))continue;
  result.push({key,kind:e.kind==="Income"?"Other income":"Other bill",category:e.category,method:e.method,paise:e.paise,nextOn,observations:3});
 }
 return result.sort((a,b)=>a.nextOn.localeCompare(b.nextOn)).slice(0,20);
}
export function carryBudget(l:Ledger,month:string,category:Category){
 // Carry the latest prior limit as a suggestion, never as an undisclosed budget.
 return l.budgets.filter(b=>b.category===category&&b.month<month).sort((a,b)=>b.month.localeCompare(a.month))[0]??null;
}
