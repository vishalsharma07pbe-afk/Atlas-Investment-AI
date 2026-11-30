import {activeEntries,day,expenseAmount,summarize,type Ledger} from "./ledger";
import {doctor} from "./operations";
import {wealth} from "./planning";
export function recentMoney(ledger:Ledger,now:string){
 const current=now.slice(0,7),months:string[]=[];
 for(let offset=5;offset>=0;offset--){
  const date=new Date(Date.UTC(Number(current.slice(0,4)),Number(current.slice(5,7))-1-offset,1));
  months.push(date.toISOString().slice(0,7));
 }
 const active=activeEntries(ledger);
 return months.map(month=>{
  const records=active.filter(e=>e.date.startsWith(month+"-")&&!e.kind.startsWith("Opening"));
  const income=records.filter(e=>e.kind==="Income").reduce((s,e)=>s+e.paise,0);
  const spent=records.reduce((s,e)=>s+expenseAmount(e),0);
  return {month,income,spent,observations:records.length};
 });
}
export default function MoneyCommandCenter({ledger,show,onOpen}:{ledger:Ledger;show:(n:number)=>string;onOpen:(id:string)=>void}){
 const now=day(),s=summarize(ledger,now.slice(0,7)),w=wealth(ledger.assets,s.balances,s.moneyInTransit),d=doctor(ledger,now),months=recentMoney(ledger,now);
 const pending=ledger.captures.filter(c=>c.status==="Pending").length;
 const active=activeEntries(ledger),hasRecords=active.length>0||ledger.assets.length>0;
 const scale=Math.max(1,...months.flatMap(m=>[m.income,Math.abs(m.spent)]));
 const go=onOpen;
 return <section className="pf-command" aria-label="Financial command center">
 <div className="pf-hero">
  <div className="pf-hero-top"><div><small>Recorded wealth</small><strong className="pf-hero-value">{hasRecords?show(w.recordedNet):"—"}</strong><small>{hasRecords?"Partial · recorded values, not a verified net worth":"Add your first balance or asset"}</small></div><span className="pf-private-status">▣ Local preview</span></div>
  {s.unclassifiedCount>0&&<small>{s.unclassifiedCount} unresolved money movements · totals are provisional.</small>}<div className="pf-hero-summary">{[["Money in",s.income],["Money spent",s.expenses],["Invested",s.invested],["Cash flow",s.cashFlow]].map(([label,value])=><div key={label}><small>{label}</small><strong>{active.some(e=>e.date.startsWith(now.slice(0,7)+"-"))?show(Number(value)):"—"}</strong></div>)}</div>
  {s.moneyInTransit>0&&<div className="pf-review"><span>Money in transit · not spendable</span><strong>{show(s.moneyInTransit)}</strong></div>}
  <div className="pf-hero-chart" aria-label="Six months of recorded income and spending">
   <div className="pf-chart-heading"><strong>Money in &amp; out</strong><span><i className="pf-key-in"/> In <i className="pf-key-out"/> Spent</span></div>
   <div className="pf-chart-bars">{months.map(m=><div key={m.month} className="pf-chart-month"><div className="pf-chart-pair" aria-label={m.observations?m.month+": income "+show(m.income)+", net spending "+show(m.spent):m.month+": no activity recorded"}>{m.observations?<><i className="pf-key-in" style={{height:m.income/scale*100+"%"}}/><i className="pf-key-out" style={{height:Math.abs(m.spent)/scale*100+"%"}}/></>:<span className="pf-chart-missing">—</span>}</div><small>{new Intl.DateTimeFormat("en",{month:"short",timeZone:"UTC"}).format(new Date(m.month+"-01T00:00:00Z"))}</small></div>)}</div>
   <small>Recorded months only; an absent month is not zero. Refunds may reduce net spending below zero.</small>
  </div>
 </div>
 <div className="pf-quick-grid">
 {[
  {title:"Money activity",value:d.alerts.find(a=>a.label==="Payments need a category")?.count??0,caption:"Payments to review",symbol:"↕",target:"pf-money"},
  {title:"Payment coverage",value:pending,caption:"Pending payments",symbol:"◉",target:"pf-capture"},
  {title:"What needs attention",value:d.alerts.length,caption:"Recorded checks",symbol:"!",target:"pf-intelligence"},
  {title:"My wealth & goals",value:ledger.goals.length,caption:"Goals recorded",symbol:"◇",target:"pf-wealth"},
  {title:"Invest smarter",value:null,caption:"Goal scenarios · compare allocations",symbol:"↗",target:"pf-invest"},
  {title:"Plan & compare",value:null,caption:"Tax, property, investments",symbol:"↗",target:"pf-guidance"},
  {title:"Loans & protection",value:null,caption:"Insurance · repayment",symbol:"◇",target:"pf-protection"},
  {title:"Calendar & reports",value:null,caption:"Upcoming dates · spending insights",symbol:"▦",target:"pf-calendar"},
  {title:"Ask ATLAS",value:null,caption:"Private answers & spending calendar",symbol:"✦",target:"pf-ask"},
  {title:"Financial journeys",value:ledger.operations.journeyCases?.filter(c=>!c.archived).length??0,caption:"Guided next steps · resume",symbol:"✓",target:"pf-journeys"},
  {title:"Family finance",value:null,caption:"Shared plans · protected documents",symbol:"◇",target:"pf-family"},
  {title:"Your private file",value:null,caption:"Encrypted backup and import",symbol:"▣",target:"pf-vault"},
 ].map(card=><button key={card.target} type="button" className="pf-quick-card" onClick={()=>go(card.target)}><span className="pf-quick-icon" aria-hidden="true">{card.symbol}</span><strong>{card.title}</strong><small>{card.value!==null?card.value+" · ":""}{card.caption}</small><span className="pf-quick-arrow" aria-hidden="true">›</span></button>)}
 </div>
 </section>;
}
