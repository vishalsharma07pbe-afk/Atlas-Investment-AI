import {useState} from "react";

const CHECKS=["owner_review_contract","recorded_holdings","journal_lots","owner_cash_journal",
 "gross_broker_executions","broker_folio_gross_cost","sip_same_cash_comparison",
 "broker_settled_cash","statutory_tax_lots","tax_qualified_after_cost_decisions"] as const;
const STATES:Record<(typeof CHECKS)[number],readonly string[]>={
 owner_review_contract:["PASS","BLOCKED"],recorded_holdings:["OBSERVED","NO_ACTION","BLOCKED"],
 journal_lots:["PROVISIONAL","BLOCKED"],owner_cash_journal:["PROVISIONAL","BLOCKED"],
 sip_same_cash_comparison:["PROVISIONAL","BLOCKED"],gross_broker_executions:["DEFERRED_OWNER_AUTHORIZATION"],
 broker_folio_gross_cost:["DEFERRED_OWNER_AUTHORIZATION"],broker_settled_cash:["DEFERRED_OWNER_AUTHORIZATION"],
 statutory_tax_lots:["BLOCKED"],tax_qualified_after_cost_decisions:["BLOCKED"]
};
type Report={methodology:"OWNER_LOCAL_ACCEPTANCE_V2";scope:"OWNER_LOCAL_RESEARCH_ONLY";
 operating_mode:"MANUAL_HOLDINGS";broker_verification:"DEFERRED_OWNER_AUTHORIZATION";
 engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT";
 generated_at:string;status:"BLOCKED";checks:Record<string,string>;notice:string};

function checked(value:unknown):Report{
 if(!value||typeof value!=="object")throw Error("Invalid acceptance report");
 const data=value as Record<string,unknown>,checks=data.checks;
 if(data.methodology!=="OWNER_LOCAL_ACCEPTANCE_V2"||data.scope!=="OWNER_LOCAL_RESEARCH_ONLY"||
    data.operating_mode!=="MANUAL_HOLDINGS"||data.broker_verification!=="DEFERRED_OWNER_AUTHORIZATION"||
    data.engineering_acceptance!=="NOT_EVALUATED_BY_OWNER_REPORT"||
    data.status!=="BLOCKED"||typeof data.generated_at!=="string"||
    !checks||typeof checks!=="object"||Array.isArray(checks))throw Error("Invalid acceptance report");
 const states=checks as Record<string,unknown>;
 if(Object.keys(states).length!==CHECKS.length||CHECKS.some(key=>typeof states[key]!=="string"||!STATES[key].includes(String(states[key])))||
    (states.owner_review_contract==="BLOCKED"&&["recorded_holdings","journal_lots","owner_cash_journal","sip_same_cash_comparison"].some(key=>states[key]!=="BLOCKED")))
   throw Error("Invalid acceptance report");
 return {methodology:"OWNER_LOCAL_ACCEPTANCE_V2",scope:"OWNER_LOCAL_RESEARCH_ONLY",
   operating_mode:"MANUAL_HOLDINGS",broker_verification:"DEFERRED_OWNER_AUTHORIZATION",
   engineering_acceptance:"NOT_EVALUATED_BY_OWNER_REPORT",
   generated_at:data.generated_at,status:"BLOCKED",
   checks:Object.fromEntries(CHECKS.map(key=>[key,String(states[key])])),
   notice:"Read-only manual-holdings acceptance. Broker verification is deferred by owner choice. Recorded cash and lots remain provisional until independently verified."};
}

export default function OwnerAcceptanceCard(){
 const [report,setReport]=useState<Report|null>(null);
 const [running,setRunning]=useState(false);
 const [error,setError]=useState(false);
 async function run(){
  setRunning(true);setError(false);setReport(null);
  try{
   const response=await fetch("/api/v1/portfolio/acceptance",{method:"POST",credentials:"same-origin",
     cache:"no-store",headers:{"Accept":"application/json"}});
   if(!response.ok)throw Error("Owner acceptance unavailable");
   setReport(checked(await response.json()));
  }catch{setError(true);}finally{setRunning(false);}
 }
 function download(){
  if(!report)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  const link=document.createElement("a");link.href=url;link.download="atlas-owner-acceptance-redacted.json";
  document.body.appendChild(link);link.click();link.remove();URL.revokeObjectURL(url);
 }
 return <section className="doctor-item" aria-label="Owner acceptance check">
  <h3>Owner acceptance check</h3>
  <p className="muted">Run a read-only check of your manually recorded portfolio. It makes no broker request. The report contains status labels only.</p>
  <button type="button" className="secondary" onClick={run} disabled={running}>{running?"Checking…":"Run owner acceptance"}</button>
  {error&&<p role="alert">Manual portfolio acceptance is unavailable. Check the ATLAS session or local portfolio service.</p>}
  {report&&<><p role="status">{report.checks.recorded_holdings==="OBSERVED"?"Manual portfolio observed.":report.checks.recorded_holdings==="NO_ACTION"?"Current portfolio is empty.":"Current owner evidence is incomplete or unavailable."} Broker verification is deferred; statutory tax lots and qualified after-cost decisions remain unverified.</p>
   <ul>{CHECKS.map(key=><li key={key}>{key.replace(/_/g," ")}: {report.checks[key]}</li>)}</ul>
   <button type="button" className="secondary" onClick={download}>Download redacted report</button>
   <p className="muted tiny">{report.notice}</p></>}
 </section>;
}
