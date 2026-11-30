import {useEffect, useRef, useState} from "react";
import {visiblePolling} from "./visiblePolling";

const endpoint = "/api/v1/portfolio/capital-plan";
type Mandate = {
  goal: string; risk: string; horizonMonths: number; cash: number; reserve: number;
  maxPositionPercent: number; maxStopRiskBps: number; assets: string[]; exclusions: string[];
  cashDate: string; validThrough: string; consent: boolean;
};
type Saved = {
  revision: number; active: boolean; mandate?: Mandate; generatedAt?: string; expiresAt?: string; planId?: number;
  acknowledgedActions?: AcknowledgedAction[];
  plan: {status: string; reserved: number; allocations: {identity: string; label: string; amount: number}[];
    research_actions?: {rank:number; identity:string; label:string; amount:number}[]};
};
type AcknowledgedAction = {
  plan_id:number; identity:string; label:string;
  status:"REVIEWED"|"OWNER_JOURNAL_LINKED"|"JOURNAL_ENTRY_REMOVED"|"JOURNAL_AMOUNT_UNRECONCILED";
  transaction_date?:string; cash_amount?:number;
  journal_amount_status?:"PARTIAL_RECORDED_AMOUNT"|"ABOVE_RESEARCH_AMOUNT"|"MATCHED_RESEARCH_AMOUNT";
};
type JournalOption = {id:string; transaction_date:string; cash_amount:number; quantity:number};
const actionRoute = (planId:number, identity:string) => `${endpoint}/${planId}/actions/${encodeURIComponent(identity)}`;
const empty: Mandate = {goal:"", risk:"MODERATE", horizonMonths:60, cash:0, reserve:0,
  maxPositionPercent:25, maxStopRiskBps:75, assets:["MUTUAL_FUND"], exclusions:[],
  cashDate:"", validThrough:"", consent:false};
const amount = (value: number) => "₹" + value.toLocaleString("en-IN");
const status: Record<string,string> = {
  MANDATE_REQUIRED:"Save a research mandate to start background planning.",
  MANDATE_REVOKED:"Background planning has been stopped.",
  AWAITING_CURRENT_PLAN:"Waiting for a current background calculation.",
  CASH_ANCHOR_DAY_ACTIVITY:"Recent journal activity needs a fresh confirmation of available cash.",
  CASH_ANCHOR_INVALID:"Confirm a current available cash balance.",
  CASH_JOURNAL_AMBIGUOUS:"Resolve duplicate or ambiguous cash journal entries.",
  CASH_JOURNAL_INVALID:"Review unsupported or invalid cash journal entries.",
  CASH_JOURNAL_NEGATIVE:"Cash movements exceed the confirmed balance. Reconcile the journal.",
  CASH_CREDIT_SETTLEMENT_UNVERIFIED:"Confirm settled cash before using reported deposits or sale proceeds.",
  CASH_JOURNAL_LIMIT:"The journal exceeds the supported reconciliation window.",
  MANDATE_OR_CASH_EXPIRED:"Update the mandate or confirmed cash date.",
  OWNER_EVIDENCE_INCOMPLETE:"Current holdings or valuations are incomplete.",
  OWNER_IDENTITY_INCOMPLETE:"One or more holdings need an exact instrument identity.",
  PUBLIC_POLICY_UNAVAILABLE:"Current research eligibility is unavailable.",
  SCHEDULER_DISABLED:"Background planning is disabled.",
  RESERVE_FOR_MANDATE:"The current mandate keeps this capital in reserve.",
  NO_SUPPORTED_ALLOCATION:"Current evidence supports keeping the capital unallocated.",
  CONDITIONAL_RESEARCH_BUDGET:"Conditional background research budget.",
};

export default function OwnerCapitalPlan() {
  const [saved, setSaved] = useState<Saved|null>(null);
  const [edit, setEdit] = useState<{revision:number; mandate:Mandate; exclusions:string}|null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const writeVersion = useRef(0);
  const [journal, setJournal] = useState<{action:AcknowledgedAction; options:JournalOption[]; selected:string}|null>(null);
  const [expiredPlan, setExpiredPlan] = useState<string|null>(null);
  const expiresAt = saved?.expiresAt;
  useEffect(() => {
    if (!expiresAt) return;
    const remaining = Date.parse(expiresAt) - Date.now();
    if (!Number.isFinite(remaining) || remaining <= 0) return;
    const timer = window.setTimeout(() => setExpiredPlan(expiresAt), remaining);
    return () => window.clearTimeout(timer);
  }, [expiresAt]);
  useEffect(() => visiblePolling(async signal => {
    const version = writeVersion.current;
    try {
      const response = await fetch(endpoint,{signal,cache:"no-store"});
      if (!response.ok) throw Error();
      const result: Saved = await response.json();
      if (!signal.aborted && version===writeVersion.current)
        setSaved(old => !old || old.revision <= result.revision ? result : old);
    } catch {
      if (!signal.aborted && version===writeVersion.current) setSaved(null);
    }
  },30000),[]);
  const startEdit = () => {
    if (!saved) return;
    const mandate = {...(saved.mandate ?? empty), consent:false};
    setEdit({revision:saved.revision, mandate, exclusions:mandate.exclusions.join(", ")});
    setError("");
  };
  const change = <K extends keyof Mandate>(key: K, value: Mandate[K]) =>
    setEdit(previous => previous && {...previous, mandate:{...previous.mandate,[key]:value}});
  async function update(revoke: boolean) {
    if ((!revoke && !edit) || !saved || busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(revoke ? endpoint+"?revision="+saved.revision : endpoint, revoke ?
        {method:"DELETE"} : {method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({
          revision:edit!.revision, mandate:{...edit!.mandate,
            exclusions:edit!.exclusions.split(",").map(value=>value.trim()).filter(Boolean)},
        })});
      if (!response.ok) {
        setError(response.status===409 ? "The mandate changed. Cancel and reopen the form to load the latest version."
          : "The mandate could not be saved. Check consent, dates, and limits.");
        return;
      }
      const result:Saved = await response.json();
      writeVersion.current++;
      setSaved(result);
      setEdit(null);
    } catch {
      setError("Background plan service unavailable.");
    } finally {
      setBusy(false);
    }
  }
  async function saveAction(planId:number, identity:string, transactionId?:string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(actionRoute(planId,identity)+(transactionId?"/journal":""),
        transactionId ? {method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({transactionId})}
          : {method:"PUT"});
      if (!response.ok) throw Error();
      const result:Saved = await response.json();
      writeVersion.current++;
      setSaved(result);
      setJournal(null);
    } catch {
      setError(transactionId ? "The journal entry could not be linked. Check the current journal entries."
        : "The research item changed or expired. Review the current plan.");
    } finally {
      setBusy(false);
    }
  }
  async function openJournal(action:AcknowledgedAction) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch(actionRoute(action.plan_id,action.identity)+"/journal",{cache:"no-store"});
      if (!response.ok) throw Error();
      setJournal({action, options:await response.json(), selected:""});
    } catch {
      setError("Matching journal entries are unavailable.");
    } finally {
      setBusy(false);
    }
  }
  const currentPlan = saved?.plan;
  const current = expiresAt && expiredPlan !== expiresAt && Date.parse(expiresAt) > Date.now();
  const reviewed = saved?.acknowledgedActions ?? [];
  return <section aria-label="Background capital plan">
    <h4>Background capital plan</h4>
    <p>{!saved?"Background plan currently unavailable.":currentPlan?.allocations.length&&!current
      ?"Waiting for a current background calculation.":status[currentPlan?.status??""]??"Planning evidence unavailable."}</p>
    {current && !!currentPlan?.allocations.length && <>
      <ol>{(currentPlan.research_actions ?? currentPlan.allocations).map(row=><li key={row.identity}>
        {row.label} · {amount(row.amount)}
        {!!saved?.planId && currentPlan.research_actions &&
          (reviewed.some(item=>item.plan_id===saved.planId && item.identity===row.identity)
            ? <> · Reviewed</> : <button type="button" disabled={busy}
              onClick={()=>void saveAction(saved.planId!,row.identity)}>Mark {row.label} reviewed</button>)}
      </li>)}</ol>
      <p>Compare with leaving the cash unallocated.</p>
      <small>Unallocated {amount(currentPlan.reserved)} · Refresh by {new Date(expiresAt!).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})} IST</small>
    </>}
    {!!reviewed.length && <details>
      <summary>Reviewed research items</summary>
      <ul>{reviewed.map(item=><li key={`${item.plan_id}:${item.identity}`}>
        {item.label} · {item.status==="OWNER_JOURNAL_LINKED" && item.transaction_date && typeof item.cash_amount==="number"
          ? `Journal entry linked · ${item.transaction_date} · ${amount(item.cash_amount)}`
          : item.status==="JOURNAL_ENTRY_REMOVED" ? "Linked journal entry removed"
          : item.status==="JOURNAL_AMOUNT_UNRECONCILED" ? "Linked journal amount needs reconciliation" : "Reviewed"}
        {item.journal_amount_status==="PARTIAL_RECORDED_AMOUNT" && <> · Below the research amount</>}
        {item.journal_amount_status==="ABOVE_RESEARCH_AMOUNT" && <> · Above the research amount</>}
        {item.status==="REVIEWED" && <button type="button" disabled={busy}
          onClick={()=>void openJournal(item)}>Find journal entries for {item.label}</button>}
      </li>)}</ul>
      {journal && <div>
        {!!journal.options.length ? <>
          <label>Recorded purchase for {journal.action.label}<select value={journal.selected}
            onChange={event=>setJournal({...journal,selected:event.target.value})}>
            <option value="">Select an entry</option>
            {journal.options.map(option=><option key={option.id} value={option.id}>
              {option.transaction_date} · {option.quantity} units · {amount(option.cash_amount)}
            </option>)}
          </select></label>
          <button type="button" disabled={!journal.selected||busy}
            onClick={()=>void saveAction(journal.action.plan_id,journal.action.identity,journal.selected)}>Link journal entry</button>
        </> : <p>No matching recorded purchase for {journal.action.label}.</p>}
        <button type="button" onClick={()=>setJournal(null)}>Close journal matches</button>
      </div>}
    </details>}
    {saved && !edit && <button type="button" onClick={startEdit}>{saved.active?"Edit research mandate":"Set research mandate"}</button>}
    {saved?.active && !edit && <button type="button" disabled={busy} onClick={()=>void update(true)}>Stop background planning</button>}
    {edit && <form onSubmit={event=>{event.preventDefault();void update(false);}}>
      <div className="autonomous-grid">
        <label>Goal<input required maxLength={120} value={edit.mandate.goal} onChange={e=>change("goal",e.target.value)}/></label>
        <label>Risk tolerance<select value={edit.mandate.risk} onChange={e=>change("risk",e.target.value)}>
          <option value="LOW">Low</option><option value="MODERATE">Moderate</option><option value="HIGH">High</option>
        </select></label>
        {([
          ["horizonMonths","Horizon (months)",1,600],["cash","Available cash (₹)",0,100000000],
          ["reserve","Cash reserve (₹)",0,100000000],["maxPositionPercent","Maximum position (%)",1,100],
          ["maxStopRiskBps","Maximum stop risk (basis points)",0,10000],
        ] as const).map(([key,label,min,max])=><label key={key}>{label}<input type="number" required min={min} max={max}
          value={edit.mandate[key]} onChange={e=>change(key,Number(e.target.value))}/></label>)}
        <label>Cash confirmed on<input required type="date" value={edit.mandate.cashDate} onChange={e=>change("cashDate",e.target.value)}/></label>
        <label>Mandate valid through<input required type="date" value={edit.mandate.validThrough} onChange={e=>change("validThrough",e.target.value)}/></label>
        <label>Excluded identities (S:ISIN or F:scheme code)<input value={edit.exclusions}
          onChange={e=>setEdit({...edit,exclusions:e.target.value})}/></label>
      </div>
      {["EQUITY","MUTUAL_FUND"].map(asset=><label key={asset}><input type="checkbox" checked={edit.mandate.assets.includes(asset)}
        onChange={e=>change("assets",e.target.checked?[...edit.mandate.assets,asset]:edit.mandate.assets.filter(value=>value!==asset))}/>
        {asset==="EQUITY"?"Stocks":"Mutual funds"}</label>)}
      <label><input type="checkbox" required checked={edit.mandate.consent} onChange={e=>change("consent",e.target.checked)}/>
        Use these limits for scheduled local research</label>
      <div><button type="submit" disabled={busy||edit.mandate.assets.length===0}>Save research mandate</button>
        <button type="button" disabled={busy} onClick={()=>{setEdit(null);setError("");}}>Cancel</button></div>
    </form>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
