import {activeEntries,expenseParts,postings,categories,type Ledger,type Category} from "./ledger";
export type MoneyPeriod={start:string;end:string};
export function personalMoney(ledger:Ledger,period:MoneyPeriod){
 const entries=activeEntries(ledger).filter(e=>!e.kind.startsWith("Opening")&&e.date>=period.start&&e.date<=period.end);
 const totals={income:0,expenses:0,invested:0,cashFlow:0};
 const byCategory=new Map<Category,number>(categories.map(c=>[c,0]));
 const observed=new Set<Category>();
 const trend=new Map<string,{income:number;expenses:number}>();
 for(const e of entries){
  const month=e.date.slice(0,7),row=trend.get(month)??{income:0,expenses:0};
  if(e.kind==="Income"){totals.income+=e.paise;row.income+=e.paise;}
  if(e.kind==="Investment")totals.invested+=e.paise;
  for(const [account,amount] of postings(e))if(account==="cash"||account==="online")totals.cashFlow+=amount;
  for(const part of expenseParts(e)){observed.add(part.category);totals.expenses+=part.paise;row.expenses+=part.paise;byCategory.set(part.category,(byCategory.get(part.category)??0)+part.paise);}
  trend.set(month,row);
 }
 const categoriesWithActivity=[...byCategory].filter(([category])=>observed.has(category)).sort((a,b)=>b[1]-a[1]);
 return {entries,totals,observations:{income:entries.some(e=>e.kind==="Income"),expenses:observed.size>0,invested:entries.some(e=>e.kind==="Investment"),cashFlow:entries.some(e=>postings(e).some(([a])=>a==="cash"||a==="online"))},categories:categoriesWithActivity,trend:[...trend].sort(([a],[b])=>a.localeCompare(b)),unresolved:entries.filter(e=>e.kind.startsWith("Unclassified")).length};
}
export function categoryPayments(ledger:Ledger,period:MoneyPeriod,category:Category){
 return personalMoney(ledger,period).entries.flatMap(entry=>{
  const parts=expenseParts(entry).filter(p=>p.category===category);
  return parts.length?[{entry,amount:parts.reduce((n,p)=>n+p.paise,0)}]:[];
 }).sort((a,b)=>b.entry.date.localeCompare(a.entry.date)||a.entry.id.localeCompare(b.entry.id));
}
