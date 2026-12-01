import OwnerFinanceInbox from "./OwnerFinanceInbox";
/// <reference types="vite/client" />
import {useLayoutEffect,useRef,useState,useMemo} from "react";
import {createPortal} from "react-dom";
import PrivateFinance from "./privateFinance/PrivateFinance";
import FinancialContextAgent from "./FinancialContextAgent";
import {ownerFinanceStore} from "./ownerFinanceStore";
import type {PortfolioContext,Source} from "./financialContext";
import type {FinanceTheme} from "./financeOverlayProtocol";
import styles from "./privateFinance/private.css?inline";
import agentStyles from "./finance-mode.css?inline";
import paletteStyles from "./atlas-themes.css?inline";
import scrollStyles from "./privateFinance/integrated-scroll.css?inline";

// Shadow DOM scopes the existing stylesheet, not a security boundary.
// This is the main authenticated application, not a separate origin or service.
export default function IntegratedFinanceWorkspace({portfolio,active,theme,navigation}:{portfolio:Source<PortfolioContext>;active:boolean;theme:FinanceTheme;navigation:{id:string;sequence:number}}){
 const host=useRef<HTMLDivElement>(null);
 const [target,setTarget]=useState<ShadowRoot|null>(null);
 const store=useMemo(()=>ownerFinanceStore(),[]);
 useLayoutEffect(()=>{const el=host.current;if(el)setTarget(el.shadowRoot??el.attachShadow({mode:"open"}));},[]);
 return <div ref={host} className="atlas-finance-scroll-surface" data-scroll-layout="single-surface-v3" tabIndex={0} aria-label="Personal AI scroll area" style={{position:"absolute",inset:0,minHeight:0,minWidth:0,display:"block",overflowY:"auto",overflowX:"hidden",overscrollBehavior:"contain",containerType:"inline-size"}}>{target&&createPortal(<><style>{styles.split(":root").join(":host")+agentStyles+paletteStyles+"\n:host{--finance-border:var(--glass-border,#8895a8)}.atlas-context-agent{height:auto;padding:16px 0;overflow:visible}"+scrollStyles}</style><PrivateFinance integrated={{store,active,theme,navigation,portfolio,renderAgent:(ledger,show,onOpen)=><FinancialContextAgent portfolio={portfolio} theme={theme} active={active} ledger={ledger} onOpen={onOpen} show={show} onLegacy={()=>onOpen("pf-vault")}/>,renderInbox:(ledger,paused,saved,onConsent,onImport)=><OwnerFinanceInbox ledger={ledger} paused={paused} saved={saved} onConsent={onConsent} onImport={onImport}/>}}/></>,target)}</div>;
}
