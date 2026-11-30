import {useMemo} from "react";
import {activitySeries} from "./activitySeries";
import {historyWindow} from "./wealthHistory";
import {walletCoverage} from "./walletCoverage";
import {liquidAvailability} from "./wallets";
import {activeEntries,day,summarize,type Ledger} from "./ledger";
import {doctor} from "./operations";
import {wealth} from "./planning";
export function recentMoney(ledger:Ledger,now:string){
 const current=now.slice(0,7),months:string[]=[];
 for(let offset=5;offset>=0;offset--){
  const date=new Date(Date.UTC(Number(current.slice(0,4)),Number(current.slice(5,7))-1-offset,1));
  months.push(date.toISOString().slice(0,7));
 }
 return activitySeries(ledger,months).map(r=>({month:r.month,income:r.income,spent:r.expenses,observations:r.activity}));
}
export default function MoneyCommandCenter({ledger,show,onOpen}:{ledger:Ledger;show:(n:number)=>string;onOpen:(id:string)=>void}){
 const now=day(),{s,w,d,months,active,history,available}=useMemo(()=>{const s=summarize(ledger,now.slice(0,7));return {s,w:wealth(ledger.assets,s.balances,s.moneyInTransit),d:doctor(ledger,now),months:recentMoney(ledger,now),active:activeEntries(ledger),history:historyWindow(ledger,now,90),available:walletCoverage(ledger,now).checked?liquidAvailability(ledger,now).available:null};},[ledger,now]);
 const pending=ledger.captures.filter(c=>c.status==="Pending").length;
 const hasRecords=active.length>0||ledger.assets.length>0;
 const scale=Math.max(1,...months.flatMap(m=>[m.income,Math.abs(m.spent)]));
 const go=onOpen,low=Math.min(...history.map(p=>p.net),0),high=Math.max(...history.map(p=>p.net),1);
 const coords=history.map(p=>({date:p.date,x:12+336*(Date.parse(p.date)-Date.parse(now)+89*86400000)/(89*86400000),y:84-72*(p.net-low)/Math.max(1,high-low)}));
 return <section className="pf-command" aria-label="Financial command center">
 <div className="pf-hero">
  <div className="pf-hero-top"><div><small>Recorded wealth</small><strong className="pf-hero-value">{hasRecords?show(w.recordedNet):"—"}</strong><small>{hasRecords?"Partial · recorded values, not a verified net worth":"Add your first balance or asset"}</small></div><span className="pf-private-status">▣ Local preview</span></div>
  <div className="pf-hero-trend"><div className="pf-chart-heading"><strong>Recorded wealth · 90 days</strong><button type="button" className="pf-hero-link" onClick={()=>go("pf-wealth")}>View history</button></div>{coords.length?<><svg className="pf-home-trend" viewBox="0 0 360 96" role="img" aria-label={history.length+" recorded observations, latest "+show(history[history.length-1].net)+" on "+history[history.length-1].date+". Not investment performance."}><path d="M12 12H348 M12 48H348 M12 84H348" fill="none" stroke="currentColor" opacity=".2"/>{coords.length>1&&<polyline fill="none" stroke="#67dec3" strokeWidth="2.5" strokeDasharray="4 3" points={coords.map(p=>p.x+","+p.y).join(" ")}/>}<circle cx={coords[coords.length-1].x} cy={coords[coords.length-1].y} r="4" fill="#67dec3"/></svg><small>{history.length} recorded dates · latest {history[history.length-1].date} · no reconstructed prices or returns</small></>:<small>No dated wealth observations yet.</small>}</div>
  {s.unclassifiedCount>0&&<small>{s.unclassifiedCount} unresolved money movements · totals are provisional.</small>}<div className="pf-hero-summary">{[["Money in",s.income],["Money spent",s.expenses],["Invested",s.invested],["Cash flow",s.cashFlow],["Checked liquid money",available]].map(([label,value])=><div key={label}><small>{label}</small><strong>{label==="Checked liquid money"?value===null?"Needs checks":show(Number(value)):active.some(e=>e.date.startsWith(now.slice(0,7)+"-")&&!e.kind.startsWith("Opening"))?show(Number(value)):"—"}</strong></div>)}</div>
  {s.moneyInTransit>0&&<div className="pf-review"><span>Money in transit · not spendable</span><strong>{show(s.moneyInTransit)}</strong></div>}
  <div className="pf-hero-chart" aria-label="Six months of recorded income and spending">
   <div className="pf-chart-heading"><strong>Money in &amp; out</strong><span><i className="pf-key-in"/> In <i className="pf-key-out"/> Spent</span></div>
   <div className="pf-chart-bars">{months.map(m=><div key={m.month} className="pf-chart-month"><div className="pf-chart-pair" role="img" aria-label={m.observations?m.month+": income "+show(m.income)+", net spending "+show(m.spent):m.month+": no activity recorded"}>{m.observations?<><i className="pf-key-in" style={{height:m.income/scale*100+"%"}}/><i className="pf-key-out" style={{height:Math.abs(m.spent)/scale*100+"%"}}/></>:<span className="pf-chart-missing">—</span>}</div><small>{new Intl.DateTimeFormat("en",{month:"short",timeZone:"UTC"}).format(new Date(m.month+"-01T00:00:00Z"))}</small></div>)}</div>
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
