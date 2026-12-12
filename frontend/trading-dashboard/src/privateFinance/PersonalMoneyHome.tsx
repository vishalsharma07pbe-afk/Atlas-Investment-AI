import {ReportDialog} from "../WorkspaceUI";
import {useMemo,useState} from "react";
import {day,categories,type Ledger,type Category} from "./ledger";
import {categoryPayments,personalMoney,type MoneyPeriod} from "./personalMoney";
import {financialCalendar} from "./financialInsights";
import {unreadAlerts} from "./notifications";
import {financeSections,FinanceIcon} from "./FinanceSidebar";
import type {PortfolioContext,Source} from "../financialContext";
const colors=["var(--chart-1,#339fe1)","var(--chart-2,#28b69c)","var(--chart-3,#a58aea)","var(--chart-4,#ebac49)","var(--chart-5,#e879a3)","var(--chart-6,#8295bc)","var(--chart-7,#a1b964)","var(--chart-8,#53b8c0)"];
const categoryIcons:Partial<Record<Category,string>>={
 Food:"M5 3v7a3 3 0 0 0 6 0V3 M8 3v18 M17 3v18 M17 3c-4 4-4 9 0 9",
 Groceries:"M3 8h18l-3 12H6z M7 8l3-5 M17 8l-3-5",
 Home:"M3 10 12 3l9 7v10H3z M9 20v-7h6v7",
 Travel:"M12 2v20 M3 12l9-5 9 5 M7 19l5-3 5 3",
 Shopping:"M4 8h16l1 13H3z M8 8V6a4 4 0 0 1 8 0v2",
 Health:"M9 4h6v5h5v6h-5v5H9v-5H4V9h5z",
 Transport:"M5 5h14l2 10v4H3v-4z M3 14h18 M7 19v2 M17 19v2",
 Bills:"M6 3h12v18l-3-2-3 2-3-2-3 2z M9 8h6 M9 12h6",
 Utilities:"M13 2 5 14h6l-1 8 9-12h-7z",
 Entertainment:"M3 5h18v14H3z M10 9l5 3-5 3z",
 Education:"M2 8l10-5 10 5-10 5z M6 10v6l6 3 6-3v-6",
 Review:"M12 3 2 21h20z M12 9v5 M12 17h.01"
};
const fallback="M3 5h18v14H3z M7 9h10 M7 13h10";
export default function PersonalMoneyHome({ledger,show,period,setPeriod,onOpen,portfolio,locked=false}:{ledger:Ledger;show:(n:number)=>string;period:MoneyPeriod;setPeriod:(p:MoneyPeriod)=>void;onOpen:(id:string)=>void;portfolio?:Source<PortfolioContext>;locked?:boolean}){
 const data=useMemo(()=>personalMoney(ledger,period),[ledger,period]);
 const due=useMemo(()=>financialCalendar(ledger,day(),30).filter(c=>c.type!=="Expected income").slice(0,4),[ledger]);
 const attention=useMemo(()=>unreadAlerts(ledger,day()).filter(a=>a.priority<=2).slice(0,3),[ledger]);
 const [selected,setSelected]=useState<Category|null>(null),[page,setPage]=useState(1),[all,setAll]=useState(false);
 const payments=useMemo(()=>selected?categoryPayments(ledger,period,selected):[],[ledger,period,selected]);
 const positive=data.categories.filter(([,n])=>n>0),sum=positive.reduce((a,[,n])=>a+n,0);
 const pending=ledger.captures.filter(c=>c.status==="Pending"&&c.event.date>=period.start&&c.event.date<=period.end);
 const colorFor=new Map(positive.map(([c],i)=>[c,colors[i%colors.length]])),byCategory=new Map(data.categories);
 const trend=data.trend.slice(-12),max=Math.max(1,...trend.flatMap(([,v])=>[v.income,Math.abs(v.expenses)]));
 const choose=(c:Category)=>{if(locked){onOpen("pf-money");return;}setSelected(c);setPage(1);};
 const today=day(),monthStart=today.slice(0,7)+"-01",yearStart=today.slice(0,4)+"-01-01";
 const q=new Date(Date.UTC(Number(today.slice(0,4)),Number(today.slice(5,7))-3,1)).toISOString().slice(0,10);
 const featured=[...data.categories.map(([c])=>c),...categories.filter(c=>!byCategory.has(c))],visible=all?featured:featured.slice(0,6);
 const p=portfolio?.state==="ready"?portfolio.value:null;
 return <section className="pf-personal-home" aria-label="Personal AI money overview">
 <div className="pf-dashboard-tiles">{([["Transactions","pf-transactions"],["Budgets & accounts","pf-budgets"],["Wealth & goals","pf-wealth"],["Loans & protection","pf-protection"],["Tax & planning","pf-guidance"],["Financial Doctor","pf-intelligence"]] as const).map(([label,id])=><button key={label} type="button" onClick={()=>onOpen(id)}><FinanceIcon path={financeSections.find(s=>s.id===(id==="pf-transactions"||id==="pf-budgets"?"pf-money":id))!.icon}/><strong>{label}</strong></button>)}</div>
 <div className="pf-personal-period"><h2>Money overview</h2><div className="pf-period-pills">{[["Month",monthStart],["3 months",q],["Year",yearStart]].map(([label,start])=><button key={label} type="button" aria-pressed={period.start===start&&period.end===today} onClick={()=>setPeriod({start,end:today})}>{label}</button>)}<ReportDialog title="Custom dates" retainContent><div className="pf-personal-dates"><label>From<input type="date" value={period.start} max={period.end} onChange={e=>{if(e.target.value&&e.target.value<=period.end)setPeriod({...period,start:e.target.value});}}/></label><label>To<input type="date" value={period.end} min={period.start} max={today} onChange={e=>{if(e.target.value&&e.target.value>=period.start&&e.target.value<=today)setPeriod({...period,end:e.target.value});}}/></label></div></ReportDialog></div></div>
 <div className="pf-personal-metrics">{([["Income",data.totals.income,data.observations.income,"income"],["Expenses",data.totals.expenses,data.observations.expenses,"expense"],["Recorded cash flow",data.totals.cashFlow,data.observations.cashFlow,"cash"],["Portfolio value",p?.marketPaise??0,p?.marketPaise!=null,"investment"]] as const).map(([label,n,observed,tone])=><article key={label} data-tone={tone}><span className="pf-metric-icon"><FinanceIcon path={financeSections.find(s=>s.id===(tone==="investment"?"pf-invest":tone==="cash"?"pf-wealth":tone==="expense"?"pf-protection":"pf-money"))!.icon}/></span><small>{label}</small><strong>{!locked&&observed?show(n):"—"}</strong><small>{locked?"Locked":tone==="investment"?(observed?(p?.freshness==="dated"?"Existing ATLAS holdings":"Stale valuation"):(portfolio?.state==="loading"?"Loading holdings":"Value unavailable")):observed?"Recorded in period":"No observation"}</small></article>)}</div>
 <small>{period.start} – {period.end} · Recorded cash flow is not an account balance. {data.unresolved?data.unresolved+" unresolved movements need review. ":""}{locked?" Unlock to see your records.":!data.entries.length?" Add a transaction or set up a source to begin.":""}</small>
 {!locked&&pending.length>0&&<button type="button" className="pf-secondary pf-pending-summary" onClick={()=>onOpen("pf-transactions")}>{pending.length} incoming payment{pending.length===1?"":"s"} · {pending.filter(c=>c.merchantCategory).length} automatically categorized · review completion</button>}
 <div className="pf-dashboard-panels">
 <section className="pf-panel pf-category-panel"><div className="pf-section-heading"><h2>Spending by category</h2><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-add-payment")}>Add payment</button></div><div className="pf-spending-total"><small>Net expenses</small><strong>{locked?"—":show(data.totals.expenses)}</strong></div><div className="pf-category-grid pf-category-bars">
 {visible.map(c=><button key={c} type="button" className="pf-personal-category pf-category-tile" aria-pressed={selected===c} onClick={()=>choose(c)}><span className="pf-category-icon" style={{color:colorFor.get(c)??"var(--pf-link)"}}><FinanceIcon path={categoryIcons[c]??fallback}/></span><span className="pf-category-bar-content"><span className="pf-category-bar-label">{c}<strong>{byCategory.has(c)?show(byCategory.get(c)!):"—"}</strong></span><span className="pf-category-progress" role="img" aria-label={c+" share of positive net spending "+(sum?Math.round(Math.max(0,byCategory.get(c)??0)/sum*100):0)+" percent"}><i style={{width:(sum?Math.max(0,byCategory.get(c)??0)/sum*100:0)+"%",background:colorFor.get(c)??"var(--pf-link)"}}/></span></span><span aria-hidden="true">›</span></button>)}
 </div><button type="button" className="pf-secondary" onClick={()=>setAll(v=>!v)}>{all?"Show fewer categories":"View all "+categories.length+" categories"}</button>
 {selected&&<section className="pf-personal-history"><h3>{selected} payments</h3><small>{payments.length?"Net category amount "+show(payments.reduce((n,p)=>n+p.amount,0))+" · "+payments.length+" records":"No recorded payments in this period"}</small>{payments.slice(0,page*20).map(({entry,amount})=><ReportDialog title={<>{entry.date} · {entry.method} · {show(amount)}</>} key={entry.id} retainContent><small>{entry.kind} · Whole payment {show(entry.paise)} · Category allocation {show(amount)}</small></ReportDialog>)}{payments.length>page*20&&<button type="button" onClick={()=>setPage(v=>v+1)}>Show more payments</button>}<button type="button" onClick={()=>setSelected(null)}>Close category history</button></section>}</section>
 <section className="pf-panel"><h2>Income &amp; expenses</h2>{trend.length?<><div className="pf-chart-legend"><span>● Income</span><span>● Net expenses</span></div><div className="pf-personal-trend">{trend.map(([m,v])=><div key={m}><div role="img" aria-label={m+" income "+show(v.income)+", net expenses "+show(v.expenses)}><i style={{height:v.income/max*100+"%"}}/><i style={{height:Math.abs(v.expenses)/max*100+"%"}}/></div><small>{m.slice(2)}</small></div>)}</div><small>Latest 12 observed months in range. Negative expenses represent refund magnitude.</small></>:<><div className="pf-empty-trend" aria-hidden="true"/><small>{locked?"Unlock to see recorded activity.":"No recorded trend yet."}</small></>}
 <div className="pf-portfolio-mini"><small>New investment payments in selected period</small><strong>{!locked&&data.observations.invested?show(data.totals.invested):"—"}</strong><small>Separate from your current portfolio value.</small><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-invest")}>Review investments</button></div></section>
 </div>
 <div className="pf-reference-summary">{([ ["My Goals","pf-wealth",locked?"Unlock to view":ledger.goals.length+" recorded goals"], ["Loans & EMIs","pf-protection",locked?"Unlock to view":due.filter(c=>c.type==="Loan").length?due.filter(c=>c.type==="Loan").length+" upcoming loan reminders":"See recorded loans"], ["Tax & ITR","pf-guidance",locked?"Unlock to view":"Review tax evidence"] ] as const).map(([label,id,description])=><button key={id} type="button" onClick={()=>onOpen(id)}><FinanceIcon path={financeSections.find(s=>s.id===id)!.icon}/><strong>{label}</strong><small>{description}</small></button>)}</div>
 <ReportDialog title="Commitments, alerts &amp; portfolio details" className="pf-reference-more" retainContent><div className="pf-dashboard-panels pf-bottom-panels"><section className="pf-panel"><div className="pf-section-heading"><h2>Upcoming commitments</h2><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-calendar")}>Calendar</button></div>{due.length?due.map(c=><button type="button" className="pf-personal-category" key={c.key} onClick={()=>onOpen(c.target)}><span>{c.label}<small>{c.date} · {c.type}</small></span><strong>{c.amount===null?"Unconfirmed":show(c.amount)}</strong><span aria-hidden="true">›</span></button>):<small>No upcoming recorded commitments in 30 days.</small>}</section>
 <section className="pf-panel"><div className="pf-section-heading"><h2>Needs attention</h2><button type="button" className="pf-secondary" onClick={()=>onOpen("pf-notifications")}>Alerts</button></div>{attention.length?attention.map(a=><button type="button" className="pf-personal-category" key={a.key} onClick={()=>onOpen(a.target)}><span>{a.label}<small>{a.detail}</small></span><span/><span aria-hidden="true">›</span></button>):<small>No high-priority unread recorded alerts.</small>}<small>{ledger.goals.length} recorded goals · {ledger.captures.filter(c=>c.status==="Pending").length} pending source observations</small></section></div></ReportDialog>

 </section>;
}
