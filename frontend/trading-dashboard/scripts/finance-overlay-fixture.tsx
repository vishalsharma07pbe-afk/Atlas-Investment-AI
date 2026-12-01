import {useState} from "react";
import {createRoot} from "react-dom/client";
import FinanceMode from "../src/FinanceMode";
import {portfolioContext} from "../src/financialContext";
import "../src/style.css";
import "../src/terminal.css";
import "../src/atlas-themes.css";
import {baseTheme,themeVariables,type AtlasTheme} from "../src/atlasThemes";
function Fixture(){
 const integrated=new URLSearchParams(location.search).get("integrated")==="1";
 const p=portfolioContext([{id:1,symbol:"SYNTHETIC",asset_type:"EQUITY",invested:1000,market_value:1100,unrealized_pnl:100,price_as_of:new Date(Date.now()-60000).toISOString()}],{holdingCount:1,invested:1000,pricedMarketValue:1100,pricedUnrealizedPnl:100,unpricedHoldings:0,valuationComplete:true},false);
 const [theme,setTheme]=useState<AtlasTheme>("dark"),[count,setCount]=useState(0);
 return <div className="dashboard" data-theme={baseTheme(theme)} data-palette={theme} data-custom-palette="true" style={themeVariables(theme)}><div className="layout"><main className="content" style={{padding:32,minHeight:"180vh"}}><h1>Research screen fixture</h1><button onClick={()=>setCount(n=>n+1)}>Research counter {count}</button><button onClick={()=>setTheme(t=>t==="dark"?"light":"dark")}>Change theme</button></main></div><FinanceMode portfolio={integrated?p:undefined} theme={theme} onThemeChange={setTheme} connections={<span>Public-only fixture</span>}/></div>;
}
createRoot(document.getElementById("root")!).render(<Fixture/>);
