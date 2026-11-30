import {useEffect,useState} from "react";
import {checkedSips,financeIntent,sipContext,type FinanceIntent,type Source,type SipPlan,type PortfolioContext} from "./financialContext";
const money=(p:number|null)=>p===null?"Unavailable":new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR"}).format(p/100);
const suggestions=[["review","Review my finances"],["investments","Review my investments"],["sip","Review my SIPs"],["tax","Review my taxes"],["expenses","Review my expenses"],["goals","Plan my goals"]] as const;
export default function FinancialContextAgent({portfolio,onLegacy,active}:{portfolio:Source<PortfolioContext>;onLegacy:()=>void;active:boolean}){
 const [sips,setSips]=useState<Source<SipPlan[]>>({state:"loading"});
 const [input,setInput]=useState(""),[intent,setIntent]=useState<FinanceIntent|null>(null),[notice,setNotice]=useState("");
 useEffect(()=>{
  if(!active){setSips({state:"loading"});setInput("");setIntent(null);setNotice("");return;}
  let closed=false;const controller=new AbortController();let pending=false;
  async function load(){if(pending||closed)return;pending=true;try{
   const response=await fetch("/api/v1/research-workspace/sip-plans",{signal:controller.signal,credentials:"same-origin",cache:"no-store",redirect:"error"});
   if(!response.ok)throw Error("Unavailable");
   const plans=checkedSips(await response.json());if(!closed)setSips({state:"ready",value:plans});
  }catch{if(!closed)setSips({state:"unavailable"});}finally{pending=false;}}
  void load();const timer=window.setInterval(()=>void load(),30000);
  return()=>{closed=true;controller.abort();window.clearInterval(timer);};
 },[active]);
 const p=portfolio.state==="ready"?portfolio.value:null,s=sipContext(sips);
 const showPortfolio=intent==="review"||intent==="investments"||intent==="tax";
 const showSip=intent==="review"||intent==="sip"||intent==="investments"||intent==="goals";
 function select(value:FinanceIntent){setIntent(value);setNotice("");setInput("");}
 function ask(){const q=financeIntent(input);setInput("");if(q)select(q);else setNotice("This integrated preview supports the listed financial reviews. General AI reasoning is not connected yet.");}
 return <section className="atlas-context-agent" aria-label="Unified financial intelligence">
  <div className="atlas-context-intro"><span className="atlas-finance-mark" aria-hidden="true">✦</span><h2>How can I help with your financial life?</h2><p>Your existing ATLAS holdings and saved SIP plans are available directly, without a file transfer.</p></div>
  <form className="atlas-context-composer" onSubmit={e=>{e.preventDefault();ask();}}><input aria-label="Ask about your financial life" value={input} onChange={e=>setInput(e.target.value)} placeholder="Ask about your finances…" maxLength={180} autoComplete="off"/><button type="submit" disabled={!input.trim()}>Ask ↑</button></form>
  <div className="atlas-context-prompts">{suggestions.map(([id,label])=><button type="button" key={id} aria-pressed={intent===id} onClick={()=>select(id)}>{label}</button>)}</div>
  {notice&&<p role="status">{notice}</p>}
  {intent&&<div className="atlas-context-response" aria-live="polite"><h3>{suggestions.find(([id])=>id===intent)?.[1]}</h3>
   {showPortfolio&&<section><h4>Existing ATLAS investments</h4>{p?<><dl><div><dt>Recorded positions</dt><dd>{p.holdings.length}</dd></div><div><dt>Recorded invested amount</dt><dd>{money(p.costPaise)}</dd></div><div><dt>Recorded portfolio value</dt><dd>{money(p.marketPaise)}</dd></div><div><dt>Unrealized P&amp;L (not taxable realized gains)</dt><dd>{money(p.unrealizedPaise)}</dd></div></dl>{p.freshness!=="dated"&&<p>Some valuations are stale or undated. Do not treat this as live value.</p>}{p.unpriced>0&&<p>{p.unpriced} positions lack a valuation. Total market value is withheld.</p>}{p.allocation&&<p>Equity {money(p.allocation.equity)} · Mutual funds {money(p.allocation.fund)}</p>}{intent==="investments"&&<details><summary>Recorded holdings</summary><ul>{p.holdings.map(h=><li key={h.id}>{h.symbol} · {money(h.market_value===null?null:Math.round(h.market_value*100))}</li>)}</ul></details>}</>:<p>{portfolio.state==="loading"?"Loading existing portfolio…":"Portfolio unavailable or inconsistent. No totals inferred."}</p>}</section>}
   {showSip&&<section><h4>Saved SIP commitments</h4>{s?<><dl><div><dt>Active plans</dt><dd>{s.active.length}</dd></div><div><dt>Planned monthly contribution</dt><dd>{money(s.monthlyPaise)}</dd></div><div><dt>Earliest saved installment</dt><dd>{s.next??"None recorded"}</dd></div></dl><p>Saved plans are not proof of executed payments; they are not added to current wealth.</p>{intent==="sip"&&<details><summary>Active SIP plans</summary><ul>{s.active.map(plan=><li key={plan.id}>{plan.scheme_name} · {money(Math.round(plan.monthly_amount*100))}/month</li>)}</ul></details>}</>:<p>{sips.state==="loading"?"Loading saved SIPs…":"Saved SIPs unavailable. Monthly commitments unknown."}</p>}</section>}
   {intent==="tax"&&<p>Tax liability requires confirmed annual income, realized transaction lots, applicable rule versions and tax credits. Current unrealized P&amp;L cannot establish liability. The existing tax preparation tools remain available below.</p>}
   {["review","expenses","goals","tax"].includes(intent)&&<section><h4>Remaining financial context</h4><p>Expenses, manual assets, liabilities, tax facts and goals are still in the legacy encrypted preview. They have not been migrated to the authenticated backend. A complete financial assessment is not available yet.</p><button type="button" onClick={onLegacy}>Open existing financial tools (test records only)</button></section>}
  </div>}
  <small>Read-only integrated preview · no external AI, account connections or financial execution.</small>
  <button type="button" className="secondary" onClick={onLegacy}>Existing financial tools</button>
 </section>;
}
