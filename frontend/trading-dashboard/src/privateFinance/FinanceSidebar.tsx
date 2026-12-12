import {ReportDialog} from "../WorkspaceUI";
import type {Workspace} from "./workspace";
export const financeSections=[
 {id:"home",label:"Overview",icon:"M3 10 12 3l9 7v10H3z M9 20v-7h6v7"},
 {id:"pf-money",label:"Spending & income",icon:"M3 6h18v14H3z M3 10h18 M16 15h3"},
 {id:"pf-wealth",label:"Assets & goals",icon:"M3 18h18 M6 14l4-4 4 3 6-7 M15 6h5v5"},
 {id:"pf-invest",label:"Investment planning",icon:"M4 20V12h3v8 M11 20V8h3v12 M18 20V4h3v16"},
 {id:"pf-protection",label:"Loans & EMIs",icon:"M3 8h18v12H3z M7 8V4h10v4 M3 12h18"},
 {id:"pf-guidance",label:"Tax & guidance",icon:"M6 3h9l4 4v14H6z M9 11h7 M9 15h7"},
 {id:"pf-intelligence",label:"Financial Doctor",icon:"M3 12h4l2-5 4 10 2-5h6 M3 5v14h18"},
 {id:"pf-calendar",label:"Calendar & reports",icon:"M3 6h18v15H3z M7 3v6 M17 3v6 M3 11h18"},
 {id:"pf-capture",label:"Connections",icon:"M10 7l3-3a5 5 0 0 1 7 7l-3 3 M14 17l-3 3a5 5 0 0 1-7-7l3-3 M8 16l8-8"},
 {id:"pf-ask",label:"Ask ATLAS",icon:"M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z"},
 {id:"pf-notifications",label:"Notifications",icon:"M4 17h16l-2-4V8a6 6 0 0 0-12 0v5z M9 20h6"},
 {id:"pf-journeys",label:"Financial journeys",icon:"M4 5h16 M4 12h16 M4 19h16 M4 5l2 2 M4 12l2 2"},
 {id:"pf-family",label:"Family & documents",icon:"M3 7h7l2 2h9v12H3z M3 7V4h8l2 3"},
 {id:"pf-vault",label:"Privacy & settings",icon:"M6 10h12v11H6z M8 10V6a4 4 0 0 1 8 0v4"}
] as const satisfies readonly {id:Workspace;label:string;icon:string}[];
export function FinanceIcon({path}:{path:string}){return <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={path}/></svg>;}
const primary=[{id:"home",label:"Overview"},{id:"pf-money",label:"Transactions"},{id:"pf-wealth",label:"Assets & goals"},{id:"pf-journeys",label:"Planning"},{id:"pf-capture",label:"Connections"},{id:"pf-ask",label:"Assistant"}] as const;
export default function FinanceSidebar({workspace,onOpen,locked=false}:{workspace:Workspace;onOpen:(id:string)=>void;locked?:boolean}){
 const mainIds=new Set<string>(primary.map(s=>s.id));
 const row=(id:Workspace,label:string)=>{const item=financeSections.find(s=>s.id===id)!;return <button key={id} data-workspace={id} data-atlas-close-report type="button" aria-current={workspace===id?"page":undefined} onClick={()=>onOpen(id)}><span className="pf-sidebar-icon"><FinanceIcon path={item.icon}/></span><span>{label}</span><span className="pf-nav-arrow" aria-hidden="true">›</span></button>;};
 return <nav className="pf-finance-sidebar" aria-label="Financial navigation">{primary.map(s=>row(s.id,s.label))}<ReportDialog title="More tools" retainContent>{financeSections.filter(s=>!mainIds.has(s.id)).map(s=>row(s.id,s.label))}</ReportDialog><div className="pf-sidebar-vault"><strong><FinanceIcon path={financeSections.find(s=>s.id==="pf-vault")!.icon}/>Vault</strong><small>{locked?"Locked":"Unlocked · test mode"}</small></div></nav>;
}
