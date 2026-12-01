// Private financial operations: no names, free text, network or provider access.
import {activeEntries,categories,day,methods,isCreditMethod,isDebit,isReceipt,isUnclassified,expenseParts,pendingTransferEntries,postings,summarize,type Category,type ExpensePart,type Entry,type Ledger,type Method} from "./ledger";
import {validateDetailRevisions,validateSourceRules,type DetailRevision,type SourceRule} from "./classification";
import {readJourneyCases,type JourneyCase} from "./journeyEngine";
import {readFamilyPlans,type FamilyPlan} from "./familyFinance";
import {readPrivateEnvelope,type PrivateEnvelope} from "./privateDocuments";
import {readPropertyCases,type PropertyCase} from "./propertyIntelligence";
import {readIncomeRules,type IncomeRule} from "./incomeRules";
import {readDisputeEvents,type DisputeEvent} from "./disputes";
import {readInboxKey,type InboxKey} from "./encryptedInbox";
import {readSharedExpenses,type SharedExpense} from "./sharedExpenses";
import {readHealthHistory,readHealthAuto,type HealthPoint} from "./healthHistory";
import {readCreditBook,type CreditBook} from "./creditPlans";
import {readEvidenceState,type EvidenceState} from "./knowledgeGate";
import {readGoalContributions,type GoalContribution} from "./goalEarmarks";
import {readSettlementRules,type SettlementRule} from "./recurringRules";
import {commitmentDate,commitmentProgress,readSettlements,settledAmount,type Settlement} from "./commitmentSettlement";
import {readLotBook,type LotBook} from "./investmentLots";
import {validateCapitalActivities,type CapitalActivity} from "./capitalActivities";
import {cardOverview,liquidAvailability} from "./wallets";
import {walletCoverage} from "./walletCoverage";
import {protectionOverview} from "./protection";
import {effectiveGoals,goalPlan} from "./planning";
const MAX=100000000000;
const ID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const commitmentTypes=["Salary","Other income","Rent","Utilities","Subscription","Insurance","Loan payment","Investment contribution","Other bill"] as const;
export const walletTypes=["Cash","Online","Card debt"] as const;
export type CommitmentKind=typeof commitmentTypes[number];
export type WalletKind=typeof walletTypes[number];
export type Rule={id:string;method:Method;paise:number;category:Category};
export type BalanceCheck={id:string;wallet:WalletKind;date:string;paise:number};
export type Commitment={id:string;kind:CommitmentKind;paise:number;nextOn:string;repeat:"Once"|"Monthly"|"Yearly"};
export type Match={id:string;leftId:string;rightId:string;kind:"Different payments"|"Duplicate"|"Refund"|"Self transfer"|"Transfer reversal"|"Transfer with fee"|"Card settlement"|"Card settlement duplicate"|"Partial transfer"|"Reimbursement"|"Separate movements"|"Rejected source match"|"Rejected card duplicate";origin?:"Approved source evidence";allocation?:ExpensePart[]};
export type SplitRevision={id:string;entryId:string;date:string;parts:ExpensePart[]|null};
export type Operations={rules:Rule[];checks:BalanceCheck[];commitments:Commitment[];matches:Match[];splits?:SplitRevision[];details?:DetailRevision[];sourceRules?:SourceRule[];incomeRules?:IncomeRule[];disputeEvents?:DisputeEvent[];capitalActivities?:CapitalActivity[];settlements?:Settlement[];lotBook?:LotBook;settlementRules?:SettlementRule[];goalContributions?:GoalContribution[];evidenceState?:EvidenceState;creditBook?:CreditBook;healthHistory?:HealthPoint[];healthAuto?:boolean;sharedExpenses?:SharedExpense[];inboxKey?:InboxKey;inboxImportEnabled?:boolean;autoMerchantExpenses?:boolean;propertyCases?:PropertyCase[];familyPlans?:FamilyPlan[];documentVault?:PrivateEnvelope;journeyCases?:JourneyCase[]};
export const emptyOperations=():Operations=>({rules:[],checks:[],commitments:[],matches:[]});
function record(v:unknown,fields:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).length!==fields.length||fields.some(k=>!Object.prototype.hasOwnProperty.call(v,k)))throw Error("Unexpected private fields");
 return v as Record<string,unknown>;
}
function enumOf<T extends string>(v:unknown,values:readonly T[]):v is T{return typeof v==="string"&&values.includes(v as T);}
function id(v:unknown):v is string{return typeof v==="string"&&ID.test(v);}
function money(v:unknown,zero=false):v is number{return typeof v==="number"&&Number.isSafeInteger(v)&&v>=(zero?0:1)&&v<=MAX;}
function validDay(v:unknown):v is string{
 if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;
 const d=new Date(v+"T00:00:00Z");return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v;
}
function bounded<T extends {id:string}>(v:unknown,limit:number,read:(raw:unknown)=>T):T[]{
 if(!Array.isArray(v)||v.length>limit)throw Error("Private record limit");
 const rows=v.map(read);
 if(new Set(rows.map(x=>x.id)).size!==rows.length)throw Error("Duplicate record ID");
 return rows;
}
export function validateOperations(raw:unknown,entries:Entry[],voided:Set<string>):Operations{
 const hasJourneyCases=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"journeyCases");
 const hasFamilyPlans=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"familyPlans");
 const hasDocumentVault=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"documentVault");
 const hasPropertyCases=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"propertyCases");
 const hasSplits=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"splits");
 const hasDisputes=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"disputeEvents");
 const hasIncomeRules=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"incomeRules");
 const hasDetails=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"details"),hasSourceRules=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"sourceRules");
 const hasCapital=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"capitalActivities");
 const hasInboxKey=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"inboxKey");
 const hasAutoMerchant=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"autoMerchantExpenses");
 const hasInboxEnabled=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"inboxImportEnabled");
 const hasSharedExpenses=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"sharedExpenses");
 const hasHealthAuto=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"healthAuto");
 const hasHealthHistory=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"healthHistory");
 const hasCreditBook=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"creditBook");
 const hasEvidenceState=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"evidenceState");
 const hasGoalContributions=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"goalContributions");
 const hasSettlementRules=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"settlementRules");
 const hasLotBook=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"lotBook");
 const hasSettlements=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"settlements");
 const o=record(raw,["rules","checks","commitments","matches",...(hasSettlements?["settlements"]:[]),...(hasSettlementRules?["settlementRules"]:[]),...(hasGoalContributions?["goalContributions"]:[]),...(hasEvidenceState?["evidenceState"]:[]),...(hasCreditBook?["creditBook"]:[]),...(hasHealthHistory?["healthHistory"]:[]),...(hasHealthAuto?["healthAuto"]:[]),...(hasSharedExpenses?["sharedExpenses"]:[]),...(hasInboxKey?["inboxKey"]:[]),...(hasInboxEnabled?["inboxImportEnabled"]:[]),...(hasAutoMerchant?["autoMerchantExpenses"]:[]),...(hasLotBook?["lotBook"]:[]),...(hasSplits?["splits"]:[]),...(hasDetails?["details"]:[]),...(hasSourceRules?["sourceRules"]:[]),...(hasIncomeRules?["incomeRules"]:[]),...(hasDisputes?["disputeEvents"]:[]),...(hasCapital?["capitalActivities"]:[]),...(hasPropertyCases?["propertyCases"]:[]),...(hasFamilyPlans?["familyPlans"]:[]),...(hasDocumentVault?["documentVault"]:[]),...(hasJourneyCases?["journeyCases"]:[])]),byId=new Map(entries.map(e=>[e.id,e]));
 const rules=bounded(o.rules,200,v=>{
  const r=record(v,["id","method","paise","category"]);
  if(!id(r.id)||!enumOf(r.method,methods)||!money(r.paise)||!enumOf(r.category,categories)||r.category==="Review")throw Error("Invalid category rule");
  return {id:r.id,method:r.method,paise:r.paise,category:r.category};
 });
 if(new Set(rules.map(r=>r.method+"/"+r.paise)).size!==rules.length)throw Error("Conflicting rule");
 const checks=bounded(o.checks,2000,v=>{
  const c=record(v,["id","wallet","date","paise"]);
  if(!id(c.id)||!enumOf(c.wallet,walletTypes)||!validDay(c.date)||c.date>day()||!money(c.paise,true))throw Error("Invalid balance check");
  return {id:c.id,wallet:c.wallet,date:c.date,paise:c.paise};
 });
 if(new Set(checks.map(c=>c.wallet+"/"+c.date)).size!==checks.length)throw Error("Duplicate balance check");
 const commitments=bounded(o.commitments,300,v=>{
  const c=record(v,["id","kind","paise","nextOn","repeat"]);
  if(!id(c.id)||!enumOf(c.kind,commitmentTypes)||!money(c.paise)||!validDay(c.nextOn)||!enumOf(c.repeat,["Once","Monthly","Yearly"] as const))throw Error("Invalid upcoming payment");
  return {id:c.id,kind:c.kind,paise:c.paise,nextOn:c.nextOn,repeat:c.repeat};
 });
 const removed=new Set<string>(),pairs=new Set<string>(),refundTotals=new Map<string,number>();
 const matches=bounded(o.matches,5000,v=>{
  const hasOrigin=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"origin");
  const hasAllocation=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"allocation");
  const m=record(v,["id","leftId","rightId","kind",...(hasOrigin?["origin"]:[]),...(hasAllocation?["allocation"]:[])]);
  if(!id(m.id)||!id(m.leftId)||!id(m.rightId)||m.leftId===m.rightId||!enumOf(m.kind,["Different payments","Duplicate","Refund","Self transfer","Transfer reversal","Transfer with fee","Card settlement","Card settlement duplicate","Partial transfer","Reimbursement","Separate movements","Rejected source match","Rejected card duplicate"] as const))throw Error("Invalid match");
  if(hasOrigin&&(!["Self transfer","Transfer with fee","Transfer reversal","Card settlement","Partial transfer","Duplicate"].includes(m.kind)||m.origin!=="Approved source evidence"))throw Error("Invalid match origin");
  const a=byId.get(m.leftId),b=byId.get(m.rightId);
  if(!a||!b)throw Error("Missing match target");
  const key=[a.id,b.id].sort().join("/");
  if(pairs.has(key))throw Error("Already reviewed");pairs.add(key);
  if(m.kind==="Self transfer"||m.kind==="Transfer reversal"||m.kind==="Transfer with fee"||m.kind==="Separate movements"){
   if(!isDebit(a.kind)||!isReceipt(b.kind)||isCreditMethod(a.method)||isCreditMethod(b.method)||!validTransferDates(a.date,b.date)||(m.kind==="Transfer with fee"?a.paise<=b.paise:a.paise!==b.paise))throw Error("Invalid transfer candidate");
   if(m.kind!=="Separate movements"&&(voided.has(a.id)||voided.has(b.id)))throw Error("Transfer requires two active movements");
  }else if(m.kind==="Partial transfer"){
   if(!isDebit(a.kind)||b.kind!=="Unclassified credit"||isCreditMethod(a.method)||isCreditMethod(b.method)||!validTransferDates(a.date,b.date)||voided.has(a.id)||voided.has(b.id)||b.paise>a.paise)throw Error("Invalid partial transfer");
  }else if(m.kind==="Rejected source match"){
   if(!isDebit(a.kind)||!isReceipt(b.kind)||!validTransferDates(a.date,b.date))throw Error("Invalid rejected movement relation");
  }else if(m.kind==="Rejected card duplicate"){
   if(a.kind!=="Credit card payment"||isCreditMethod(a.method)||b.kind!=="Unclassified credit"||!isCreditMethod(b.method)||a.paise!==b.paise||!validTransferDates(a.date,b.date))throw Error("Invalid rejected card duplicate");
  }else if(m.kind==="Card settlement"||m.kind==="Card settlement duplicate"){
   if(!((m.kind==="Card settlement"&&isDebit(a.kind))||(m.kind==="Card settlement duplicate"&&a.kind==="Credit card payment"))||isCreditMethod(a.method)||b.kind!=="Unclassified credit"||!isCreditMethod(b.method)||a.paise!==b.paise||!validTransferDates(a.date,b.date)||voided.has(a.id)||(m.kind==="Card settlement"?voided.has(b.id):!voided.has(b.id)))throw Error("Invalid card settlement");
  }else if(m.kind==="Refund"||m.kind==="Reimbursement"){
   if(voided.has(a.id)||voided.has(b.id)||a.kind!=="Expense"||a.date>b.date||(m.kind==="Refund"?(b.kind!=="Refund"||a.method!==b.method):(!isReceipt(b.kind)||isCreditMethod(b.method))))throw Error("Invalid refund or reimbursement link");
   if(removed.has(b.id))throw Error("Refund already linked");
   removed.add(b.id);
   const total=(refundTotals.get(a.id)??0)+b.paise;
   if(total>a.paise)throw Error("Refunds exceed original expense");
   refundTotals.set(a.id,total);
  }else{
   if(a.kind!==b.kind||a.method!==b.method||a.paise!==b.paise||a.date!==b.date)throw Error("Payments do not have matching fields");
   if(m.kind==="Duplicate"&&(!voided.has(b.id)||voided.has(a.id)))throw Error("Duplicate resolution must preserve one active payment");
  }
  let allocation:ExpensePart[]|undefined;
  if(hasAllocation){
   if(!["Refund","Reimbursement"].includes(m.kind)||!Array.isArray(m.allocation)||m.allocation.length<1||m.allocation.length>12)throw Error("Invalid refund allocation");
   allocation=m.allocation.map(v=>{const p=record(v,["category","paise"]);if(!enumOf(p.category,categories)||p.category==="Review"||!money(p.paise))throw Error("Invalid refund allocation part");return {category:p.category,paise:p.paise};});
   if(new Set(allocation.map(p=>p.category)).size!==allocation.length||allocation.reduce((n,p)=>n+p.paise,0)!==b.paise)throw Error("Allocation must equal refund");
  }
  return {id:m.id,leftId:m.leftId,rightId:m.rightId,kind:m.kind,...(hasOrigin?{origin:"Approved source evidence" as const}:{}),...(allocation?{allocation}:{})};
 });
 const transferIds=new Set<string>();
 for(const m of matches.filter(m=>m.kind==="Self transfer"||m.kind==="Transfer reversal"||m.kind==="Transfer with fee"||m.kind==="Card settlement"||m.kind==="Card settlement duplicate"))for(const id of [m.leftId,m.rightId]){if(transferIds.has(id))throw Error("Movement already linked to a transfer");transferIds.add(id);}
 const partialDebits=new Map<string,number>(),partialCredits=new Set<string>();
 for(const m of matches.filter(m=>m.kind==="Partial transfer")){const a=byId.get(m.leftId)!,b=byId.get(m.rightId)!;if(transferIds.has(a.id)||transferIds.has(b.id)||partialCredits.has(b.id)||partialCredits.has(a.id)||partialDebits.has(b.id))throw Error("Conflicting transfer");const total=(partialDebits.get(a.id)??0)+b.paise;if(total>a.paise)throw Error("Credits exceed transfer principal");partialDebits.set(a.id,total);partialCredits.add(b.id);}
 for(const m of matches.filter(m=>m.kind!=="Partial transfer"&&!["Different payments","Separate movements","Rejected source match","Rejected card duplicate"].includes(m.kind)))if([m.leftId,m.rightId].some(id=>partialDebits.has(id)||partialCredits.has(id)))throw Error("Resolve partial transfer first");
 if(matches.some(m=>(m.kind==="Refund"||m.kind==="Reimbursement"||m.kind==="Duplicate")&&(transferIds.has(m.leftId)||transferIds.has(m.rightId))))throw Error("Resolve existing reconciliation before linking transfer");
 const activeSplits=new Map<string,ExpensePart[]>();
 const splits=hasSplits?bounded(o.splits,5000,(v):SplitRevision=>{
  const r=record(v,["id","entryId","date","parts"]);
  if(!id(r.id)||!id(r.entryId)||!validDay(r.date)||r.date>day())throw Error("Invalid split revision");
  const original=byId.get(r.entryId);
  if(!original||original.kind!=="Expense"||r.date<original.date)throw Error("Invalid split target");
  if(r.parts===null){if(!activeSplits.has(r.entryId))throw Error("No split to remove");activeSplits.delete(r.entryId);return {id:r.id,entryId:r.entryId,date:r.date,parts:null};}
  if(!Array.isArray(r.parts)||r.parts.length<2||r.parts.length>12)throw Error("Choose 2–12 expense categories");
  const parts=r.parts.map(v=>{const p=record(v,["category","paise"]);if(!enumOf(p.category,categories)||p.category==="Review"||!money(p.paise))throw Error("Invalid split part");return {category:p.category,paise:p.paise};});
  if(new Set(parts.map(p=>p.category)).size!==parts.length||parts.reduce((n,p)=>n+p.paise,0)!==original.paise)throw Error("Split must equal original expense");
  activeSplits.set(r.entryId,parts);return {id:r.id,entryId:r.entryId,date:r.date,parts};
 }):[];
 for(const id of activeSplits.keys())if(voided.has(id)||matches.some(m=>!["Different payments","Separate movements"].includes(m.kind)&&(m.leftId===id||m.rightId===id)&&!(m.leftId===id&&["Refund","Reimbursement"].includes(m.kind))))throw Error("Remove split before linking or voiding");
 const allocated=new Map<string,Map<Category,number>>();
 for(const m of matches.filter(m=>m.kind==="Refund"||m.kind==="Reimbursement")){
  const split=activeSplits.get(m.leftId);
  if(!split){if(m.allocation)throw Error("Allocation requires an active split");continue;}
  if(!m.allocation)throw Error("Allocate refund across original categories");
  const totals=allocated.get(m.leftId)??new Map<Category,number>();
  for(const p of m.allocation){
   const cap=split.find(s=>s.category===p.category)?.paise??0,total=(totals.get(p.category)??0)+p.paise;
   if(total>cap)throw Error("Refund exceeds original category allocation");
   totals.set(p.category,total);
  }
  allocated.set(m.leftId,totals);
 }
 if(hasAutoMerchant&&(typeof o.autoMerchantExpenses!=="boolean"||o.autoMerchantExpenses&&!hasInboxKey))throw Error("Invalid merchant automation preference");
 if(hasInboxEnabled&&(typeof o.inboxImportEnabled!=="boolean"||o.inboxImportEnabled&&!hasInboxKey))throw Error("Invalid inbox import permission");
 return {rules,checks,commitments,matches,...(hasSplits?{splits}:{}),...(hasDetails?{details:validateDetailRevisions(o.details,entries)}:{}),...(hasSourceRules?{sourceRules:validateSourceRules(o.sourceRules,methods)}:{}),...(hasIncomeRules?{incomeRules:readIncomeRules(o.incomeRules)}:{}),...(hasDisputes?{disputeEvents:readDisputeEvents(o.disputeEvents,entries,voided,matches)}:{}),...(hasCapital?{capitalActivities:validateCapitalActivities(o.capitalActivities,entries)}:{}),...(hasSettlements?{settlements:readSettlements(o.settlements,commitments)}:{}),...(hasSettlementRules?{settlementRules:readSettlementRules(o.settlementRules,commitments)}:{}),...(hasGoalContributions?{goalContributions:readGoalContributions(o.goalContributions)}:{}),...(hasEvidenceState?{evidenceState:readEvidenceState(o.evidenceState)}:{}),...(hasCreditBook?{creditBook:readCreditBook(o.creditBook)}:{}),...(hasHealthHistory?{healthHistory:readHealthHistory(o.healthHistory)}:{}),...(hasHealthAuto?{healthAuto:readHealthAuto(o.healthAuto)}:{}),...(hasSharedExpenses?{sharedExpenses:readSharedExpenses(o.sharedExpenses)}:{}),...(hasInboxKey?{inboxKey:readInboxKey(o.inboxKey)}:{}),...(hasInboxEnabled?{inboxImportEnabled:o.inboxImportEnabled as boolean}:{}),...(hasAutoMerchant?{autoMerchantExpenses:o.autoMerchantExpenses as boolean}:{}),...(hasLotBook?{lotBook:readLotBook(o.lotBook)}:{}),...(hasPropertyCases?{propertyCases:readPropertyCases(o.propertyCases)}:{}),...(hasFamilyPlans?{familyPlans:readFamilyPlans(o.familyPlans)}:{}),...(hasDocumentVault?{documentVault:readPrivateEnvelope(o.documentVault,"documents")}:{ }),...(hasJourneyCases?{journeyCases:readJourneyCases(o.journeyCases)}:{})};
}
// Rules match exact amount + payment method only, and only when the user
// explicitly chooses to enable one. Never infer merchant identity.
export function ruleCategory(e:Entry,rules:Rule[]):Category{
 return e.kind==="Expense"&&e.category==="Review"?rules.find(r=>r.method===e.method&&r.paise===e.paise)?.category??"Review":e.category;
}
export function candidatePairs(ledger:Ledger,limit=40):[Entry,Entry][]{
 const known=new Set(ledger.operations.matches.map(m=>[m.leftId,m.rightId].sort().join("/")));
 const raw=new Map(ledger.entries.map(e=>[e.id,e.kind]));
 const groups=new Map<string,Entry[]>(),out:[Entry,Entry][]=[];
 for(const e of activeEntries(ledger)){
  if(e.expenseSplit||e.capitalActivity||!["Expense","Income","Refund","Investment","Debt payment","Credit card payment","Unclassified debit","Unclassified credit"].includes(e.kind))continue;
  const k=[e.date,e.paise,e.method,raw.get(e.id),e.kind].join("/");
  const prior=groups.get(k)??[];
  for(const p of prior){if(!known.has([p.id,e.id].sort().join("/"))){out.push([p,e]);if(out.length>=limit)return out;}}
  prior.push(e);groups.set(k,prior);
 }
 return out;
}
const TRANSFER_WINDOW_DAYS=7;
function validTransferDates(debit:string,credit:string){const d=days(debit,credit);return d>=0&&d<=TRANSFER_WINDOW_DAYS;}
// Amount and calendar date are only candidate evidence, never ownership proof.
// Use bounded grouping and preserve both original source records and their IDs.
export function transferCandidates(ledger:Ledger,limit=40):[Entry,Entry][]{
 if(!Number.isInteger(limit)||limit<1||limit>1000)throw Error("Invalid candidate limit");
 const known=new Set(ledger.operations.matches.map(m=>[m.leftId,m.rightId].sort().join("/")));
 const excluded=new Set(ledger.operations.matches.filter(m=>m.kind==="Refund"||m.kind==="Reimbursement"||m.kind==="Duplicate"||m.kind==="Self transfer"||m.kind==="Transfer reversal"||m.kind==="Transfer with fee"||m.kind==="Card settlement"||m.kind==="Card settlement duplicate"||m.kind==="Partial transfer").flatMap(m=>[m.leftId,m.rightId]));
 const credits=new Map<string,Entry[]>(),debits:Entry[]=[],out:[Entry,Entry][]=[];
 for(const e of activeEntries(ledger)){
  if(isCreditMethod(e.method)||excluded.has(e.id)||e.expenseSplit)continue;
  if(isDebit(e.kind)||e.kind==="Transfer out")debits.push(e);
  if(isReceipt(e.kind)){const k=e.date+"/"+e.paise;const rows=credits.get(k)??[];rows.push(e);credits.set(k,rows);}
 }
 for(const a of debits)for(let offset=0;offset<=TRANSFER_WINDOW_DAYS;offset++)for(const b of credits.get(addDays(a.date,offset)+"/"+a.paise)??[]){
  if(!known.has([a.id,b.id].sort().join("/"))){out.push([a,b]);if(out.length>=limit)return out;}
 }
 return out;
}
export function balanceAt(ledger:Ledger,wallet:WalletKind,date:string){
 const account=wallet==="Cash"?"cash":wallet==="Online"?"online":"card";
 const sum=activeEntries(ledger).filter(e=>e.date<=date).reduce((s,e)=>s+postings(e).filter(([a])=>a===account).reduce((x,[,p])=>x+p,0),0);
 return wallet==="Card debt"?-sum:sum;
}
export function latestChecks(ledger:Ledger,asOf=day()){
 return walletTypes.map(wallet=>{
  const last=ledger.operations.checks.filter(c=>c.wallet===wallet&&c.date<=asOf).sort((a,b)=>b.date.localeCompare(a.date))[0];
  return last?{wallet,date:last.date,counted:last.paise,recorded:balanceAt(ledger,wallet,last.date),difference:last.paise-balanceAt(ledger,wallet,last.date)}:{wallet,date:null,counted:null,recorded:null,difference:null};
 });
}
const days=(from:string,to:string)=>Math.round((Date.parse(to+"T00:00:00Z")-Date.parse(from+"T00:00:00Z"))/86400000);
function addDays(d:string,n:number){return new Date(Date.parse(d+"T00:00:00Z")+n*86400000).toISOString().slice(0,10);}
function occurrence(start:string,offset:number,repeat:Commitment["repeat"]){
 const y=Number(start.slice(0,4)),m=Number(start.slice(5,7))-1,d=Number(start.slice(8));
 const month=m+offset*(repeat==="Yearly"?12:1);
 const last=new Date(Date.UTC(y,month+1,0)).getUTCDate();
 return new Date(Date.UTC(y,month,Math.min(last,d))).toISOString().slice(0,10);
}
export function upcoming(ledger:Ledger,now:string,horizon:number){
 if(!validDay(now)||!Number.isInteger(horizon)||horizon<1||horizon>90)throw Error("Invalid horizon");
 const end=addDays(now,horizon),rows:{id:string;kind:CommitmentKind;date:string;paise:number;inflow:boolean}[]=[];
 for(const progress of commitmentProgress(ledger,now)){
  const c=progress.commitment;
  // Earlier arrears must not hide later recurring obligations or receipts.
  const monthGap=(Number(now.slice(0,4))-Number(c.nextOn.slice(0,4)))*12+Number(now.slice(5,7))-Number(c.nextOn.slice(5,7));
  const first=c.repeat==="Once"?0:Math.max(progress.index,Math.floor(monthGap/(c.repeat==="Yearly"?12:1)),0);
  for(let i=first;i<first+5;i++){
   const date=commitmentDate(c,i);
   if(date>end||i>0&&c.repeat==="Once")break;
   const remaining=c.paise-settledAmount(ledger,c.id,date,now);
   if(date>=now&&remaining>0)rows.push({id:c.id,kind:c.kind,date,paise:remaining,inflow:c.kind==="Salary"||c.kind==="Other income"});
  }
 }
 return rows.sort((a,b)=>a.date.localeCompare(b.date)||Number(a.inflow)-Number(b.inflow)||a.id.localeCompare(b.id));
}
export function advance(c:Commitment):Commitment|null{
 return c.repeat==="Once"?null:{...c,nextOn:occurrence(c.nextOn,1,c.repeat)};
}
export function forecast(ledger:Ledger,now:string,horizon:number){
 const liquidity=liquidAvailability(ledger,now),start=liquidity.available;
 const rows=upcoming(ledger,now,horizon);
 let projected=start,minimum=start,inflow=0,outflow=0;
 for(const r of rows){if(r.inflow){projected+=r.paise;inflow+=r.paise;}else{projected-=r.paise;outflow+=r.paise;}minimum=Math.min(minimum,projected);}
 const overdue=commitmentProgress(ledger,now).filter(p=>p.dueOn<now).map(p=>({...p.commitment,nextOn:p.dueOn,paise:p.remaining}));
 return {start,projected,minimum,inflow,outflow,rows,overdue,confirmed:walletCoverage(ledger,now,false).checked};
}
export function budgetRunRate(ledger:Ledger,month:string,now:string){
 const s=summarize(ledger,month);
 if(month!==now.slice(0,7)||!validDay(now))return s.budgets.map(b=>({...b,projection:null}));
 const elapsed=Number(now.slice(8)),lastDay=new Date(Date.UTC(Number(month.slice(0,4)),Number(month.slice(5)),0)).getUTCDate();
 // A simple scenario from recorded spending, not a claim of completeness.
 return s.budgets.map(b=>({...b,projection:elapsed>=7&&b.spent>=0?Math.ceil(b.spent*lastDay/elapsed):null}));
}
import {budgetStatus} from "./budgetPlans";
export function doctor(ledger:Ledger,now:string){
 const checks=latestChecks(ledger),s=summarize(ledger,now.slice(0,7)),f=forecast(ledger,now,30);
 const alerts:{kind:"Review"|"Attention"|"Information";label:string;count?:number}[]=[];
 const review=activeEntries(ledger).filter(e=>expenseParts(e).some(p=>p.category==="Review")).length;
 if(review)alerts.push({kind:"Review",label:"Payments need a category",count:review});
 const uncertain=activeEntries(ledger).filter(e=>isUnclassified(e.kind)).length;if(uncertain)alerts.push({kind:"Review",label:"Money movements need classification",count:uncertain});
 const pairs=candidatePairs(ledger);if(pairs.length)alerts.push({kind:"Review",label:"Possible duplicate payments",count:pairs.length});
 const transfers=transferCandidates(ledger);if(transfers.length)alerts.push({kind:"Review",label:"Possible self-transfers need confirmation",count:transfers.length});
 const transit=pendingTransferEntries(ledger);if(transit.length)alerts.push({kind:"Attention",label:"Money in transit needs confirmation",count:transit.length});
 const gaps=checks.filter(c=>c.difference!==null&&c.difference!==0).length;
 if(gaps)alerts.push({kind:"Attention",label:"Recorded balances need matching",count:gaps});
 if(checks.some(c=>c.date===null||days(c.date,now)>7))alerts.push({kind:"Information",label:"Confirm your current money and card balance"});
 const exceeded=s.budgets.filter(b=>b.status==="Over limit").length;if(exceeded)alerts.push({kind:"Attention",label:"Spending limits exceeded",count:exceeded});
 const advanced=budgetStatus(ledger,now),advancedAttention=advanced.filter(b=>b.status!=="On track"||b.projected!==null&&b.projected>b.limit).length;
 if(advancedAttention)alerts.push({kind:"Attention",label:"Recurring spending limits need review",count:advancedAttention});
 const projected=budgetRunRate(ledger,now.slice(0,7),now).filter(b=>b.projection!==null&&b.projection>b.paise&&b.spent<=b.paise).length;
 if(projected)alerts.push({kind:"Attention",label:"Current spending pace may exceed limits",count:projected});
 if(f.overdue.length)alerts.push({kind:"Review",label:"Upcoming items are overdue for review",count:f.overdue.length});
 if(f.rows.length&&f.minimum<0)alerts.push({kind:"Attention",label:"Recorded cash flow scenario has a shortfall"});
 const maturing=ledger.assets.filter(a=>a.maturityOn!==null&&days(now,a.maturityOn)<=30).length;
 if(maturing)alerts.push({kind:"Review",label:"Asset maturity dates need review",count:maturing});
 const stale=ledger.assets.filter(a=>days(a.valuedOn,now)>30).length;
 if(stale)alerts.push({kind:"Information",label:"Recorded asset values are older than 30 days",count:stale});
 const protection=protectionOverview(ledger,now);
 if(protection.duePolicies)alerts.push({kind:"Attention",label:"Insurance payments or renewals to review",count:protection.duePolicies});
 if(protection.dueLoans)alerts.push({kind:"Attention",label:"Loan payments to review",count:protection.dueLoans});
 const cards=cardOverview(ledger,now).filter(c=>c.statement&&days(now,c.statement.dueOn)<=7&&(c.statementRemaining===null||c.statementRemaining>0));
 if(cards.length)alerts.push({kind:"Attention",label:"Card statement payments or reconciliation need review",count:cards.length});
 const goals=effectiveGoals(ledger.goals,ledger.assets).map(g=>goalPlan(g,now)),unfunded=goals.filter(g=>g.remaining>0&&g.monthly===null).length;
 if(unfunded)alerts.push({kind:"Attention",label:"Goal deadlines need review",count:unfunded});
 return {alerts,goalMonthly:goals.reduce((a,g)=>a+(g.monthly??0),0),goalUnknown:unfunded,confirmed:f.confirmed};
}
