import AtlasAssistantMark from "../AtlasAssistantMark";
import {referenceTitle,type AtlasTheme} from "../atlasThemes";
import {financeSections,FinanceIcon} from "./FinanceSidebar";
import {emptyLedger} from "./ledger";
import {useMemo} from "react";
import PersonalMoneyHome from "./PersonalMoneyHome";
import ReferenceRail from "./ReferenceRail";
import type {MoneyPeriod} from "./personalMoney";
export default function FinanceWelcome({saved,ready,onSetup,onOpen,period,setPeriod,theme}:{saved:boolean;ready:boolean;onSetup:()=>void;onOpen:(id:string)=>void;period:MoneyPeriod;setPeriod:(p:MoneyPeriod)=>void;theme:AtlasTheme}){
 const empty=useMemo(()=>emptyLedger(),[]);
 return <div className="pf-reference-home pf-reference-locked">
 <div className="pf-reference-center">
 <section className="pf-home-agent atlas-context-agent pf-reference-welcome" aria-label="Personal AI locked overview">
 <div className="atlas-context-intro"><AtlasAssistantMark/><div><small>ATLAS PERSONAL AI</small><h2 data-reference-hero-heading>{referenceTitle(theme)}</h2><p>Your personal AI for expenses, wealth, goals, tax and financial planning — inside ATLAS.</p></div></div>
 <div className="atlas-context-composer"><span className="pf-reference-spark" aria-hidden="true">✦</span><button className="pf-locked-ask" type="button" disabled={!ready} onClick={onSetup}>Ask about your finances…</button><button type="button" disabled={!ready} onClick={onSetup} aria-label="Unlock to ask">➤</button></div>
 <div className="atlas-context-prompts">{([["Review my expenses","pf-money"],["Plan a goal","pf-wealth"],["Review my investments","pf-invest"],["Check my taxes","pf-guidance"]] as const).map(([label,id])=><button key={id} type="button" onClick={()=>onOpen(id)}><FinanceIcon path={financeSections.find(s=>s.id===id)!.icon}/>{label}</button>)}</div>
 <button type="button" className="pf-reference-unlock" disabled={!ready} onClick={onSetup}>{!ready?"Checking encrypted records…":saved?"Unlock your workspace":"Create your private workspace"}</button>
 </section>
 <PersonalMoneyHome ledger={empty} locked show={()=>"—"} period={period} setPeriod={setPeriod} onOpen={onOpen}/>
 </div><ReferenceRail locked active={false} onOpen={onOpen}/>
 </div>;
}
