import {financeSections,FinanceIcon} from "./FinanceSidebar";
import SourceConnectionCards from "./SourceConnectionCards";
import type {Ledger} from "./ledger";

const tools=[
 ["Analyse my spending","pf-spending","#e97c43"],
 ["Find savings opportunities","pf-budgets","#ef7184"],
 ["Review my investments","pf-invest","#0dbb8a"],
 ["Plan for a big goal","pf-wealth","#f49b48"],
 ["Review my taxes & ITR","pf-guidance","#a987e9"],
 ["Check my financial health","pf-intelligence","#20b9d1"],
] as const;
export default function ReferenceRail({ledger,active,locked,onOpen}:{ledger?:Ledger;active:boolean;locked:boolean;onOpen:(id:string)=>void}){
 return <aside className="pf-reference-rail" aria-label="Financial assistant and payment sources">
 <section className="pf-panel pf-reference-tools"><div className="pf-reference-rail-title"><span className="pf-reference-spark" aria-hidden="true">✦</span><div><h2>Your Financial Assistant</h2></div></div>
 {tools.map(([label,id,color])=><button key={label} type="button" onClick={()=>onOpen(id)}><span className="pf-reference-tool-icon" style={{color}}><FinanceIcon path={financeSections.find(s=>s.id===(id==="pf-spending"||id==="pf-budgets"?"pf-money":id))!.icon}/></span><span>{label}</span><span aria-hidden="true">›</span></button>)}</section>
 <SourceConnectionCards compact locked={locked} ledger={ledger} active={active} onOpen={()=>onOpen("pf-capture")}/>
 </aside>;
}
