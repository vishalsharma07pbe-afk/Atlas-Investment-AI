// Single-pass chart aggregation, retaining canonical corrections, splits,
// reimbursements and transfer fees. Missing periods remain missing.
import {activeEntries,expenseAmount,type Ledger} from "./ledger";
export type ActivityMonth={month:string;activity:number;income:number;expenses:number;invested:number};
export function activitySeries(l:Ledger,months:readonly string[]):ActivityMonth[]{
 const rows=months.map(month=>({month,activity:0,income:0,expenses:0,invested:0})),byMonth=new Map(rows.map(r=>[r.month,r]));
 for(const e of activeEntries(l)){
  const r=byMonth.get(e.date.slice(0,7));if(!r)continue;
  if(!e.kind.startsWith("Opening"))r.activity++;
  if(e.kind==="Income")r.income+=e.paise;
  r.expenses+=expenseAmount(e);
  if(e.kind==="Investment")r.invested+=e.paise;
 }
 return rows;
}
