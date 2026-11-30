import {useState} from "react";
import {createRoot} from "react-dom/client";
import FinanceMode from "../src/FinanceMode";
import "../src/style.css";
import "../src/terminal.css";
function Fixture(){
 const [theme,setTheme]=useState<"light"|"dark">("dark"),[count,setCount]=useState(0);
 return <div className="dashboard" data-theme={theme}><main style={{padding:32,minHeight:"180vh"}}><h1>Research screen fixture</h1><button onClick={()=>setCount(n=>n+1)}>Research counter {count}</button><button onClick={()=>setTheme(t=>t==="dark"?"light":"dark")}>Change theme</button></main><FinanceMode theme={theme} connections={<span>Public-only fixture</span>}/></div>;
}
createRoot(document.getElementById("root")!).render(<Fixture/>);
