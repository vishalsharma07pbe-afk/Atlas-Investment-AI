import {FinanceIcon,financeSections} from "./FinanceSidebar";
import {summarize,type Ledger} from "./ledger";
import {workspaceTitles,type Workspace} from "./workspace";
export type ActivityView="transactions"|"spending"|"budgets"|"wallets"|"add";
const views=[["transactions","Transactions","pf-transactions"],["spending","Spending","pf-spending"],["budgets","Budgets","pf-budgets"],["wallets","Wallets","pf-wallets"],["add","Add payment","pf-add-payment"]] as const;
export function activityTarget(id:string):ActivityView|undefined{return views.find(v=>v[2]===id)?.[0];}
export function ActivityNavigation({view,onSelect,pending}:{view:ActivityView;onSelect:(v:ActivityView)=>void;pending:number}){
 return <nav className="pf-activity-nav" aria-label="Activity views">{views.map(([id,label])=><button type="button" key={id} aria-pressed={view===id} onClick={()=>onSelect(id)}><FinanceIcon path={id==="spending"?"M4 19V9 M10 19V5 M16 19v-8 M22 19V3":id==="budgets"?"M4 5h16v14H4z M8 9h8 M8 13h5":id==="add"?"M12 5v14 M5 12h14":id==="wallets"?"M3 6h18v14H3z M15 12h6v4h-6":"M4 6h16 M4 12h16 M4 18h16"}/>{label}{id==="transactions"&&pending>0&&<span className="pf-nav-count">{pending}</span>}</button>)}</nav>;
}
const actions:Partial<Record<Workspace,readonly (readonly [string,string])[]>>={
 "pf-money":[["Add payment","pf-add-payment"],["Review spending","pf-spending"]],
 "pf-wealth":[["Investment research","pf-invest"],["Financial goals","pf-journeys"]],
 "pf-journeys":[["Tax planning","pf-guidance"],["Loans & EMIs","pf-protection"]],
 "pf-capture":[["Review transactions","pf-transactions"]],
 "pf-invest":[["Assets & goals","pf-wealth"]],
 "pf-protection":[["Commitment calendar","pf-calendar"]],
 "pf-guidance":[["Financial journeys","pf-journeys"]],
 "pf-intelligence":[["Review transactions","pf-transactions"],["Spending analysis","pf-spending"]],
 "pf-calendar":[["Review loans","pf-protection"]],
 "pf-notifications":[["Financial Doctor","pf-intelligence"]]
};
export default function WorkspaceHero({workspace,ledger,show,month,onOpen}:{workspace:Workspace;ledger:Ledger;show:(n:number)=>string;month:string;onOpen:(id:string)=>void}){
 const s=summarize(ledger,month),pending=ledger.captures.filter(c=>c.status==="Pending").length;
 const stats=workspace==="pf-money"?[["Income",show(s.income)],["Expenses",show(s.expenses)],["Net cash flow",show(s.cashFlow)],["Pending review",String(pending)]]:
 workspace==="pf-wealth"?[["Recorded goals",String(ledger.goals.length)],["New investments this month",show(s.invested)]]:
 workspace==="pf-capture"?[["Pending payments",String(pending)],["Captured observations",String(ledger.captures.length)]]:
 workspace==="pf-intelligence"?[["Pending source reviews",String(pending)],["Unclassified movements",String(s.unclassifiedCount)]]:
 workspace==="pf-journeys"?[["Recorded goals",String(ledger.goals.length)],["Monthly net cash flow",show(s.cashFlow)]]:[];
 const item=financeSections.find(s=>s.id===workspace);
 return <section className="pf-workspace-hero" aria-label={workspaceTitles[workspace]+" overview"}><div className="pf-workspace-hero-top"><div className="pf-workspace-emblem">{item&&<FinanceIcon path={item.icon}/>}</div><div className="pf-workspace-hero-actions">{actions[workspace]?.map(([label,id])=><button key={id} className="pf-secondary" type="button" onClick={()=>onOpen(id)}>{label}<span aria-hidden="true">↗</span></button>)}</div></div>{stats.length>0&&<div className="pf-workspace-stats">{stats.map(([label,value],i)=><article key={label} data-tone={i}><small>{label}</small><strong>{value}</strong></article>)}</div>}</section>;
}
