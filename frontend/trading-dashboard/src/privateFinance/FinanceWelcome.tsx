import AtlasAssistantMark from "../AtlasAssistantMark";
import {financeSections,FinanceIcon} from "./FinanceSidebar";
export default function FinanceWelcome({saved,ready,onSetup,onOpen}:{saved:boolean;ready:boolean;onSetup:()=>void;onOpen:(id:string)=>void}){
 return <div className="pf-start-preview">
 <section className="pf-assistant-hero"><div><small>ATLAS / PERSONAL AI</small><h2>Make sense of your money.</h2><p>Spending, wealth, goals and planning in one private workspace.</p><button type="button" disabled={!ready} onClick={onSetup}>{!ready?"Checking encrypted records…":saved?"Unlock your workspace":"Create your private workspace"}</button></div><AtlasAssistantMark/></section>
 <section className="pf-personal-home"><div className="pf-personal-metrics">{["Income","Expenses","Invested","Recorded cash flow"].map(label=><article key={label}><small>{label}</small><strong>—</strong><small>{saved?"Locked":"Not recorded"}</small></article>)}</div><div className="pf-dashboard-panels"><section className="pf-panel"><h2>Spending by category</h2><div className="pf-empty-ring" aria-hidden="true"/><small>Unlock or create a workspace to see recorded spending.</small></section><section className="pf-panel"><h2>Income &amp; expenses</h2><div className="pf-empty-trend" aria-hidden="true"/><small>Charts use your recorded activity, not example amounts.</small></section></div></section>
 <div className="pf-dashboard-tiles">{financeSections.filter(s=>["pf-money","pf-wealth","pf-protection","pf-guidance","pf-capture","pf-ask"].includes(s.id)).map(s=><button type="button" key={s.id} onClick={()=>onOpen(s.id)}><FinanceIcon path={s.icon}/><strong>{s.label}</strong></button>)}</div>
 <small>Engineering preview · test records only until real-source security acceptance.</small></div>;
}
