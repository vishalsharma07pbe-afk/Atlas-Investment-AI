import {ReportDialog,ChoiceField,ChoiceOption} from "./WorkspaceUI";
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
    remainingCashAfterCharges?:number; afterCostComparisons?:CapitalComparison[];nextInstallmentsReserved?:number;
    manual_choices?:ManualChoices;contribution_funding?:ContributionFunding;
    portfolio_decision_review?:PortfolioDecisionReview;
    research_actions?: {rank:number; identity:string; label:string; amount:number}[]};
};
type PortfolioDecisionReview = {scope:string;status:string;notice:string;
  queue:{rank:number;kind:string;label:string;state:string}[];
  rebalancing:{status:string;scope?:string;selectedKind?:string;holdoutVolatilityPercent?:number;
    baselineHoldoutVolatilityPercent?:number;holdoutGrossReturnPercent?:number;
    holdoutAfterConditionalCostsPercent?:number;baselineHoldoutGrossReturnPercent?:number;
    blockers?:string[]}};
type ContributionFunding = {status:string;scope:string;notice:string;cashAfterReserve?:number;reserveShortfall?:number;
  contributionCoverage?:string;scenarios:{kind:string;months:number;hypotheticalNewIdentities:number;
    monthlySipCommitment:number;monthlyAdditionalContribution:number;monthlyStressCharge:number;
    monthlyCashRequired:number;totalCashRequired:number;additionalFundingRequired:number;fullyFundedMonths:number;
    meetsIllustrativeLimits:boolean}[]};
type ManualChoice = {kind:string;scope?:string;scenario?:string;status:string;qualification:string;
  purchaseNotional?:number;saleNotional?:number;conditionalTaxIfThresholdUsed?:number|null;
  fundingStatus?:string;recordedCashBudget?:number;conditionalCashRequired?:number;conditionalCashHeadroom?:number;
  combinedFundingStatus?:string;cashAfterNextInstallmentsAndRebalance?:number;conditionalAfterSettlementCashRequired?:number;
  conditionalCashRequiredBeforeSaleSettlement?:number;conditionalCashAfterNextInstallmentsWithoutSaleProceeds?:number;
  conditionalCashAfterNextInstallmentsAfterFullSettlement?:number;
  costSensitivity?:{basisPointsPerSide:number;additionalCashIncludingTransactionCost:number;
    conditionalCashIfThresholdUsed:number|null}[];
  schemeCode?:number;monthlyInstallment?:number;alternativeSchemeCode?:number;
  historicalReplay?:{continuingValue:number;redirectingValue:number;cashValue:number}|null};
type ManualChoices = {status:string;scope:string;choices:ManualChoice[];notice:string;
  nextInstallmentBudget?:{status:string;planCount:number;installmentTotal?:number;cashAfterInstallments?:number}};
type CapitalComparison = {kind:string;purchaseAmount:number;illustrativeCosts:number;cashAfterCosts:number;
  cashAtHigherCosts:number;reserveHeadroom:number;equityValue:number;fundValue:number;
  largestDirectPositionPercent:number|null;combinedShockLoss:number;postShockValueIncludingCash:number;newEquityStopRisk:number;
  allocations:{identity:string;label:string;amount:number;wholeShares:number}[]};
type AcknowledgedAction = {
  plan_id:number; identity:string; label:string;
  status:"REVIEWED"|"OWNER_JOURNAL_LINKED"|"JOURNAL_ENTRY_REMOVED"|"JOURNAL_PARTIAL_REMOVAL"|"JOURNAL_AMOUNT_UNRECONCILED";
  transaction_date?:string; cash_amount?:number; fill_count?:number;
  journal_amount_status?:"PARTIAL_RECORDED_AMOUNT"|"ABOVE_RESEARCH_AMOUNT"|"MATCHED_RESEARCH_AMOUNT";
  broker_execution_status?:"GROSS_EXECUTIONS_MATCH"|"PARTIAL_GROSS_EXECUTION_MATCH"|"GROSS_EXECUTIONS_UNVERIFIED";
};
type JournalOption = {id:string; transaction_date:string; cash_amount:number; quantity:number};
const actionRoute = (planId:number, identity:string) => `${endpoint}/${planId}/actions/${encodeURIComponent(identity)}`;
const empty: Mandate = {goal:"", risk:"MODERATE", horizonMonths:60, cash:0, reserve:0,
  maxPositionPercent:25, maxStopRiskBps:75, assets:["MUTUAL_FUND"], exclusions:[],
  cashDate:"", validThrough:"", consent:false};
const amount = (value: number) => "₹" + value.toLocaleString("en-IN");
const comparisonTitles:Record<string,string>={KEEP_CASH_UNALLOCATED:"Maintain holdings and cash",POLICY_BUDGET:"Use the research budget",
  STAGE_WITH_MORE_CASH:"Stage a smaller allocation",DIRECT_EQUITY_ONLY:"Direct equity only",FUNDS_ONLY:"Funds only",
  LOWER_MODELED_DOWNSIDE:"Lower modeled purchase risk at the research budget"};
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
  SIP_SCHEDULE_EVIDENCE_REQUIRED:"Confirm the recorded SIP schedule before allocating additional capital.",
  SIP_COMMITMENTS_EXCEED_AVAILABLE_CASH:"Recorded next installments exceed cash available after the reserve.",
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
    {current&&typeof currentPlan?.nextInstallmentsReserved==="number"&&currentPlan.nextInstallmentsReserved>0&&
      <p>Reserved for next recorded SIP installments: {amount(currentPlan.nextInstallmentsReserved)}.</p>}
    {current && !!currentPlan?.allocations.length && <>
      <ol>{(currentPlan.research_actions ?? currentPlan.allocations).map(row=><li key={row.identity}>
        {row.label} · {amount(row.amount)}
        {!!saved?.planId && currentPlan.research_actions &&
          (reviewed.some(item=>item.plan_id===saved.planId && item.identity===row.identity)
            ? <> · Reviewed</> : <button type="button" disabled={busy}
              onClick={()=>void saveAction(saved.planId!,row.identity)}>Mark {row.label} reviewed</button>)}
      </li>)}</ol>
      {!currentPlan.afterCostComparisons?.length&&<p>Compare with leaving the cash unallocated.</p>}
      <small>{currentPlan.remainingCashAfterCharges===undefined?"Unallocated":"Cash after modeled charges"} {amount(currentPlan.remainingCashAfterCharges??currentPlan.reserved)} · Refresh by {new Date(expiresAt!).toLocaleTimeString("en-IN",{timeZone:"Asia/Kolkata"})} IST</small>
    </>}
    {current&&currentPlan?.portfolio_decision_review?.scope==="OWNER_LOCAL_RESEARCH_ONLY"&&
      <ReportDialog title="Integrated portfolio review" retainContent>
        <p>{currentPlan.portfolio_decision_review.notice}</p>
        <ol>{currentPlan.portfolio_decision_review.queue.map(row=><li key={row.rank}>
          <strong>{row.label}</strong> · {row.state.replace(/_/g," ").toLowerCase()}
        </li>)}</ol>
        <p>Whole-portfolio rebalance: {currentPlan.portfolio_decision_review.rebalancing.status.replace(/_/g," ").toLowerCase()}.</p>
        {currentPlan.portfolio_decision_review.rebalancing.selectedKind&&<p>Earlier-sample selection: {currentPlan.portfolio_decision_review.rebalancing.selectedKind.replace(/_/g," ").toLowerCase()}.</p>}
        {currentPlan.portfolio_decision_review.rebalancing.holdoutVolatilityPercent!=null&&
          <p>Later sample volatility per interval: {currentPlan.portfolio_decision_review.rebalancing.holdoutVolatilityPercent.toFixed(2)}% · Current weights {currentPlan.portfolio_decision_review.rebalancing.baselineHoldoutVolatilityPercent?.toFixed(2)}%.</p>}
        {currentPlan.portfolio_decision_review.rebalancing.holdoutAfterConditionalCostsPercent!=null&&
          <p>Illustrative later-sample return after current conditional costs: {currentPlan.portfolio_decision_review.rebalancing.holdoutAfterConditionalCostsPercent.toFixed(2)}% · Current weights {currentPlan.portfolio_decision_review.rebalancing.baselineHoldoutGrossReturnPercent?.toFixed(2)}%. Not a forecast or statutory tax calculation.</p>}
        {currentPlan.portfolio_decision_review.rebalancing.blockers?.map(reason=><p key={reason}>{reason}</p>)}
      </ReportDialog>}
    {current&&!!currentPlan?.afterCostComparisons?.length&&<ReportDialog title="Compare costs, reserves and downside" retainContent>

      <p>Purchase costs are modeled at 30 and 100 basis points. The downside assumes a 20% decline in direct equities and a 10% decline in mutual fund NAVs. Existing positions are retained in each scenario.</p>
      <ul>{currentPlan.afterCostComparisons.map(row=><li key={row.kind}>
        <strong>{comparisonTitles[row.kind]??"Research alternative"}</strong>
        <p>Purchases {amount(row.purchaseAmount)} · Modeled cost {amount(row.illustrativeCosts)} · Cash after modeled cost {amount(row.cashAfterCosts)} · Cash at higher cost {amount(row.cashAtHigherCosts)} · Cash above reserve {amount(row.reserveHeadroom)}</p>
        <p>Direct equities {amount(row.equityValue)} · Funds {amount(row.fundValue)}{row.largestDirectPositionPercent!=null&&<> · Largest holding {row.largestDirectPositionPercent}% of investment value</>} · Modeled market loss {amount(row.combinedShockLoss)} · Post-shock value including cash {amount(row.postShockValueIncludingCash)}</p>
        {row.newEquityStopRisk>0&&<p>Modeled stop risk on new equities {amount(row.newEquityStopRisk)}.</p>}
        {row.allocations.length>0&&<ul>{row.allocations.map(item=><li key={item.identity}>{item.label} · {amount(item.amount)}{item.wholeShares>0&&<> · {item.wholeShares} shares</>}</li>)}</ul>}
      </li>)}</ul>
    </ReportDialog>}
    {current&&currentPlan?.contribution_funding?.scope==="OWNER_LOCAL_RESEARCH_ONLY"&&
      <ReportDialog title="Monthly contribution funding" retainContent>
        <p>{currentPlan.contribution_funding.notice}</p>
        {currentPlan.contribution_funding.status==="CONDITIONAL_CASH_RUNWAY_AVAILABLE"?<>
          <p>Recorded cash after reserve: {amount(currentPlan.contribution_funding.cashAfterReserve??0)}.
            {(currentPlan.contribution_funding.reserveShortfall??0)>0&&<> Reserve shortfall: {amount(currentPlan.contribution_funding.reserveShortfall!)}.</>}</p>
          <div className="tablewrap"><table><thead><tr><th>Independent scenario</th><th>Months</th><th>Monthly cash</th><th>Total cash</th><th>Additional funding</th><th>Months covered</th></tr></thead>
            <tbody>{currentPlan.contribution_funding.scenarios.map(row=><tr key={row.kind+":"+row.months+":"+row.hypotheticalNewIdentities}>
              <td>{row.kind==="CONTINUE_RECORDED_SIPS"?"Continue recorded SIPs":row.kind==="EXISTING_IDENTITY_EQUALIZATION"?"Existing identity top-ups":row.hypotheticalNewIdentities+" hypothetical new identities"}</td>
              <td>{row.months}</td><td>{amount(row.monthlyCashRequired)}</td><td>{amount(row.totalCashRequired)}</td>
              <td>{amount(row.additionalFundingRequired)}</td><td>{row.fullyFundedMonths} of {row.months}</td>
            </tr>)}</tbody></table></div>
          {currentPlan.contribution_funding.contributionCoverage!=="MONTHLY_ILLUSTRATIONS_AVAILABLE"&&
            <p>No additional concentration contribution alternatives are available from current evidence.</p>}
        </>:<p>Current cash and SIP schedule evidence required.</p>}
      </ReportDialog>}
    {current&&currentPlan?.manual_choices?.scope==="OWNER_LOCAL_RESEARCH_ONLY"&&
      <ReportDialog title="Manual portfolio alternatives" retainContent>
        <p>{currentPlan.manual_choices.notice}</p>
        {currentPlan.manual_choices.nextInstallmentBudget&&
          <p>{currentPlan.manual_choices.nextInstallmentBudget.installmentTotal==null?
            "Current SIP schedule evidence required.":`Next recorded installments: ${amount(currentPlan.manual_choices.nextInstallmentBudget.installmentTotal)} across ${currentPlan.manual_choices.nextInstallmentBudget.planCount} plans.`}
            {currentPlan.manual_choices.nextInstallmentBudget.cashAfterInstallments!=null&&
              <> Cash after reserve and next installments: {amount(currentPlan.manual_choices.nextInstallmentBudget.cashAfterInstallments)}.</>}
          </p>}
        <ul>{currentPlan.manual_choices.choices.map((choice,index)=><li key={`${choice.kind}:${choice.scope??""}:${choice.scenario??choice.schemeCode??index}`}>
          {choice.kind==="MAINTAIN_RECORDED_HOLDINGS"?<strong>Maintain recorded holdings and cash · research baseline</strong>:
            choice.kind==="REBALANCE_HYPOTHETICAL"?<>
              <strong>{choice.scope?.replace(/_/g," ")} · {choice.scenario?.replace(/_/g," ")}</strong>
              <p>Hypothetical purchases {amount(choice.purchaseNotional??0)} · sales {amount(choice.saleNotional??0)}. {choice.status==="PARTIAL_COMPONENTS"?"Complete after-tax cost unavailable.":"Conditional cost components available; tax basis remains provisional."}</p>
              {choice.fundingStatus==="SALE_SETTLEMENT_REQUIRED"?<p>Sale settlement is unverified; sale proceeds are not counted as available cash.</p>:
                choice.fundingStatus==="CASH_EVIDENCE_REQUIRED"?<p>Current recorded cash evidence required.</p>:
                choice.fundingStatus==="CONDITIONAL_COST_EVIDENCE_REQUIRED"?<p>Complete conditional costs required for cash comparison.</p>:
                (choice.fundingStatus==="RECORDED_CASH_COVERS_CONDITIONAL_COST"||choice.fundingStatus==="RECORDED_CASH_SHORTFALL")&&
                <p>Recorded cash after reserve {amount(choice.recordedCashBudget??0)} · conditional cash required {amount(choice.conditionalCashRequired??0)}. {choice.fundingStatus==="RECORDED_CASH_SHORTFALL"?"Recorded cash is insufficient.":"Recorded cash covers this hypothetical cost; research only."}</p>}
              {choice.conditionalAfterSettlementCashRequired!=null&&<p>Conditional extra cash after full hypothetical sale settlement: {amount(choice.conditionalAfterSettlementCashRequired)}. Not available cash.</p>}
              {choice.conditionalCashRequiredBeforeSaleSettlement!=null&&<p>Conditional cash needed to pre-fund purchases and all modeled costs without sale proceeds: {amount(choice.conditionalCashRequiredBeforeSaleSettlement)}.</p>}
              {choice.conditionalCashAfterNextInstallmentsWithoutSaleProceeds!=null&&<p>After reserve and next SIP installments, without sale proceeds: {amount(choice.conditionalCashAfterNextInstallmentsWithoutSaleProceeds)}. Negative means a cash shortfall.</p>}
              {choice.conditionalCashAfterNextInstallmentsAfterFullSettlement!=null&&<p>After reserve and next SIP installments, only if all hypothetical sales settle: {amount(choice.conditionalCashAfterNextInstallmentsAfterFullSettlement)}. Not spendable cash or a trade instruction.</p>}
              {choice.cashAfterNextInstallmentsAndRebalance!=null&&<p>Cash after reserve, next installments and this hypothetical rebalance: {amount(choice.cashAfterNextInstallmentsAndRebalance)}.</p>}
              {choice.combinedFundingStatus==="SIP_SCHEDULE_EVIDENCE_REQUIRED"&&<p>Combined SIP and rebalance affordability cannot be assessed.</p>}
              {choice.costSensitivity?.map(cost=><p key={cost.basisPointsPerSide}>
                {cost.basisPointsPerSide} basis point charge: additional cash {amount(cost.additionalCashIncludingTransactionCost)}; cash including conditional tax {cost.conditionalCashIfThresholdUsed==null?"unverified":amount(cost.conditionalCashIfThresholdUsed)}.
              </p>)}
            </>:choice.kind==="SIP_CONTINUE_OR_PAUSE"?<>
              <strong>Recorded SIP {choice.schemeCode}: continue or pause into cash</strong>
              <p>Monthly installment {amount(choice.monthlyInstallment??0)}. {choice.alternativeSchemeCode?`Historical same-cash redirect comparison: scheme ${choice.alternativeSchemeCode}.`:"No exact historical redirect comparison."}</p>
              {choice.historicalReplay&&<p>Historical values: continue {amount(choice.historicalReplay.continuingValue)}, redirect {amount(choice.historicalReplay.redirectingValue)}, cash {amount(choice.historicalReplay.cashValue)}. This replay does not predict future returns.</p>}
            </>:null}
        </li>)}</ul>
      </ReportDialog>}
    {!!reviewed.length && <ReportDialog title="Reviewed research items" retainContent>

      <ul>{reviewed.map(item=><li key={`${item.plan_id}:${item.identity}`}>
        {item.label} · {item.status==="OWNER_JOURNAL_LINKED" && item.transaction_date && typeof item.cash_amount==="number"
          ? `${(item.fill_count??1)>1 ? `${item.fill_count} journal entries linked through ${item.transaction_date}`
            : `Journal entry linked · ${item.transaction_date}`} · ${amount(item.cash_amount)}`
          : item.status==="JOURNAL_ENTRY_REMOVED" ? "Linked journal entry removed"
          : item.status==="JOURNAL_PARTIAL_REMOVAL" ? "One or more linked entries were removed. Reconcile the journal."
          : item.status==="JOURNAL_AMOUNT_UNRECONCILED" ? "Linked journal amount needs reconciliation" : "Reviewed"}
        {item.journal_amount_status==="PARTIAL_RECORDED_AMOUNT" && <> · Below the research amount</>}
        {item.journal_amount_status==="ABOVE_RESEARCH_AMOUNT" && <> · Above the research amount</>}
        {item.broker_execution_status==="GROSS_EXECUTIONS_MATCH" && <> · Gross executions match broker evidence</>}
        {item.broker_execution_status==="PARTIAL_GROSS_EXECUTION_MATCH" && <> · Some gross executions match broker evidence</>}
        {(item.status==="REVIEWED"||item.status==="OWNER_JOURNAL_LINKED") && <button type="button" disabled={busy}
          onClick={()=>void openJournal(item)}>Find journal entries for {item.label}</button>}
      </li>)}</ul>
      {journal && <div>
        {!!journal.options.length ? <>
          <div className="atlas-choice-wrapper"><ChoiceField label={"Recorded purchase for "+String(journal.action.label)} value={journal.selected} onChange={choice=>setJournal({...journal,selected:choice})}>
            <ChoiceOption value="">Select an entry</ChoiceOption>
            {journal.options.map(option=><ChoiceOption key={option.id} value={option.id}>
              {option.transaction_date} · {option.quantity} units · {amount(option.cash_amount)}
            </ChoiceOption>)}
          </ChoiceField></div>
          <button type="button" disabled={!journal.selected||busy}
            onClick={()=>void saveAction(journal.action.plan_id,journal.action.identity,journal.selected)}>Link journal entry</button>
        </> : <p>No matching recorded purchase for {journal.action.label}.</p>}
        <button type="button" onClick={()=>setJournal(null)}>Close journal matches</button>
      </div>}
    </ReportDialog>}
    {saved && !edit && <button type="button" onClick={startEdit}>{saved.active?"Edit research mandate":"Set research mandate"}</button>}
    {saved?.active && !edit && <button type="button" disabled={busy} onClick={()=>void update(true)}>Stop background planning</button>}
    {edit && <form onSubmit={event=>{event.preventDefault();void update(false);}}>
      <div className="autonomous-grid">
        <label>Goal<input required maxLength={120} value={edit.mandate.goal} onChange={e=>change("goal",e.target.value)}/></label>
        <div className="atlas-choice-wrapper"><ChoiceField label="Risk tolerance" value={edit.mandate.risk} onChange={choice=>change("risk",choice)}>
          <ChoiceOption value="LOW">Low</ChoiceOption><ChoiceOption value="MODERATE">Moderate</ChoiceOption><ChoiceOption value="HIGH">High</ChoiceOption>
        </ChoiceField></div>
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
