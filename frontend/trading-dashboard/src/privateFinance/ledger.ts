import {validateFamilyLinks} from "./familyFinance";
import {validatePropertyLinks} from "./propertyIntelligence";
import {sharedExpenseOverview} from "./sharedExpenses";
// Private finance domain: no network, free-text identities or provider credentials.
export const categories=["Food","Groceries","Home","Travel","Shopping","Health","Education","Bills","Other","Transport","Fitness","Entertainment","Subscriptions","Insurance","Financial fees","Taxes","Gifts","Donations","Personal care","Family support","Professional","Pets","Utilities","Review"] as const;
export const kinds=["Expense","Income","Refund","Cash withdrawal","Cash deposit","Opening cash","Opening online","Opening card debt","Investment","Debt payment","Credit card payment","Wallet transfer","Unclassified debit","Unclassified credit"] as const;
export const methods=["Cash","UPI","Debit card","Credit card","Bank","NEFT","RTGS","IMPS","Net banking","Cheque","Wallet payment","Prepaid card","Bank auto debit","Credit card UPI"] as const;
export function isCreditMethod(method:string){return method==="Credit card"||method==="Credit card UPI";}
export type Category=typeof categories[number];
export const incomeCategories=["Salary","Bonus","Business income","Freelance income","Interest income","Dividend income","Rental income","Pension income","Government benefits","Gift received","Royalty income","Other income","Unclassified income"] as const;
export type IncomeCategory=typeof incomeCategories[number];
// Transfer legs are derived from confirmed local links; never accepted from imports.
export type Kind=typeof kinds[number]|"Transfer out"|"Transfer in"|"Investment redemption"|"Loan disbursement"|"Personal lending"|"Personal recovery";
export type Method=typeof methods[number];
export function isUnclassified(kind:Kind){return kind==="Unclassified debit"||kind==="Unclassified credit";}
export function isDebit(kind:Kind){return kind==="Expense"||kind==="Unclassified debit";}
export function isReceipt(kind:Kind){return kind==="Income"||kind==="Unclassified credit";}
export type Entry={id:string;date:string;paise:number;kind:Kind;method:Method;category:Category;incomeCategory?:IncomeCategory;expenseSplit?:ExpensePart[];transferFeePaise?:number;cardSettlement?:true;capitalActivity?:CapitalActivity};
export type ExpensePart={category:Category;paise:number};
export type Budget={month:string;category:Category;paise:number};
export type Correction={id:string;entryId:string;date:string;action:"Category"|"Income category"|"Void"|"Restore void"|"Transfer pending"|"Restore transfer"|"Confirm nature"|"Restore nature";category:Category|IncomeCategory|null};
import {validateAssets,validateGoals,validateGoalLinks,type Asset,type Goal} from "./planning";
import {emptyOperations,validateOperations,ruleCategory,type Operations} from "./operations";
import {validateProgress,type JourneyProgress} from "./knowledge";
import {applyImport,validateCaptures,type Capture} from "./ingestion";
import {validatePolicies,type Policy} from "./protection";
import {validateHistory,type WealthPoint} from "./wealthHistory";
import {validateBudgetPlans,type BudgetPlan} from "./budgetPlans";
import {validateTaxFacts,type TaxFacts} from "./taxPreparation";
import {validateReviewStamps,type ReviewStamp} from "./notifications";
import {emptyWalletState,validateWalletState,routeEntry,type WalletState} from "./wallets";
import {inventory} from "./investmentLots";
import {creditPlanOverview} from "./creditPlans";
import {validateGoalContributions} from "./goalEarmarks";
import {validatePartialTransfers,remainingPending} from "./partialTransfers";
import {validateSettlementLinks} from "./commitmentSettlement";
import {validateCapitalLinks,type CapitalActivity} from "./capitalActivities";
import {validateLoanSchedules} from "./loanSchedule";
import {validateSourceMatches} from "./sourceEvidence";
export type Ledger={version:10;walletState:WalletState;notificationReviews:ReviewStamp[];taxFacts:TaxFacts[];budgetPlans:BudgetPlan[];wealthHistory:WealthPoint[];policies:Policy[];captures:Capture[];operations:Operations;journeys:JourneyProgress[];entries:Entry[];budgets:Budget[];corrections:Correction[];assets:Asset[];goals:Goal[]};
export const emptyLedger=():Ledger=>({version:10,walletState:emptyWalletState(),notificationReviews:[],taxFacts:[],budgetPlans:[],wealthHistory:[],policies:[],captures:[],operations:emptyOperations(),journeys:[],entries:[],budgets:[],corrections:[],assets:[],goals:[]});
const MAX=100000000000;
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const isObject=(v:unknown):v is Record<string,unknown>=>!!v&&typeof v==="object"&&!Array.isArray(v);
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!isObject(v)||Object.keys(v).length!==keys.length||keys.some(k=>!Object.prototype.hasOwnProperty.call(v,k)))throw Error("Unexpected fields");
 return v;
}
export function day(now=new Date()):string{
 const p=new Intl.DateTimeFormat("en-CA",{timeZone:"Asia/Kolkata",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(now);
 const part=(type:string)=>p.find(x=>x.type===type)?.value;
 return [part("year"),part("month"),part("day")].join("-");
}
function validDate(v:unknown):v is string{
 if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;
 const d=new Date(v+"T00:00:00Z");
 return Number.isFinite(d.valueOf())&&d.toISOString().slice(0,10)===v&&v<=day();
}
function money(v:unknown):v is number{return typeof v==="number"&&Number.isSafeInteger(v)&&v>0&&v<=MAX;}
function oneOf<T extends string>(v:unknown,options:readonly T[]):v is T{return typeof v==="string"&&options.includes(v as T);}
export function toPaise(value:string):number{
 if(!/^\d{1,9}(\.\d{1,2})?$/.test(value))throw Error("Enter an amount with up to two decimal places");
 const [whole,fraction=""]=value.split(".");
 const p=Number(whole)*100+Number(fraction.padEnd(2,"0"));
 if(!money(p))throw Error("Amount outside supported range");
 return p;
}
export const rupees=(p:number)=>new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2}).format(p/100);
export function entry(value:unknown):Entry{
 const hasIncomeCategory=isObject(value)&&Object.prototype.hasOwnProperty.call(value,"incomeCategory");
 const e=exact(value,["id","date","paise","kind","method","category",...(hasIncomeCategory?["incomeCategory"]:[])]);
 if(typeof e.id!=="string"||!UUID.test(e.id)||!validDate(e.date)||!money(e.paise)||!oneOf(e.kind,kinds)||!oneOf(e.method,methods)||!oneOf(e.category,categories))throw Error("Invalid sanitized payment");
 if(!["Expense","Refund"].includes(e.kind)&&e.category!=="Review")throw Error("Category applies only to spending or refunds");
 if(["Cash withdrawal","Cash deposit","Opening cash","Opening online"].includes(e.kind)&&e.method!=="Cash")throw Error("Use the cash movement type");
 if(e.kind==="Wallet transfer"&&e.method!=="Cash"&&e.method!=="Bank")throw Error("Use a local wallet transfer");
 if(e.kind==="Opening card debt"&&e.method!=="Credit card")throw Error("Opening card debt requires credit card");
 if(isCreditMethod(e.method)&&!["Expense","Refund","Opening card debt","Unclassified debit","Unclassified credit"].includes(e.kind))throw Error("Unsupported card movement");
 if(hasIncomeCategory&&(e.kind!=="Income"||!oneOf(e.incomeCategory,incomeCategories)))throw Error("Invalid income classification");
 return {id:e.id,date:e.date,paise:e.paise,kind:e.kind,method:e.method,category:e.category,...(hasIncomeCategory?{incomeCategory:e.incomeCategory as IncomeCategory}:{})};
}
export function validate(value:unknown):Ledger{
 const legacy=isObject(value)&&value.version===1,prior=isObject(value)&&value.version===2,v3=isObject(value)&&value.version===3,v4=isObject(value)&&value.version===4,v5=isObject(value)&&value.version===5,v6=isObject(value)&&value.version===6,v7=isObject(value)&&value.version===7,v8=isObject(value)&&value.version===8,v9=isObject(value)&&value.version===9;
 const l=exact(value,legacy?["version","entries","budgets","corrections","assets","goals"]:prior?["version","entries","budgets","corrections","assets","goals","operations"]:v3?["version","entries","budgets","corrections","assets","goals","operations","journeys"]:v4?["version","entries","budgets","corrections","assets","goals","operations","journeys","captures"]:v5?["version","entries","budgets","corrections","assets","goals","operations","journeys","captures","policies"]:v6?["version","entries","budgets","corrections","assets","goals","operations","journeys","captures","policies","wealthHistory"]:v7?["version","entries","budgets","corrections","assets","goals","operations","journeys","captures","policies","wealthHistory","budgetPlans"]:v8?["version","entries","budgets","corrections","assets","goals","operations","journeys","captures","policies","wealthHistory","budgetPlans","taxFacts"]:v9?["version","entries","budgets","corrections","assets","goals","operations","journeys","captures","policies","wealthHistory","budgetPlans","taxFacts","notificationReviews"]:["version","entries","budgets","corrections","assets","goals","operations","journeys","captures","policies","wealthHistory","budgetPlans","taxFacts","notificationReviews","walletState"]);
 if((l.version!==1&&l.version!==2&&l.version!==3&&l.version!==4&&l.version!==5&&l.version!==6&&l.version!==7&&l.version!==8&&l.version!==9&&l.version!==10)||!Array.isArray(l.entries)||l.entries.length>10000||!Array.isArray(l.budgets)||l.budgets.length>1000||!Array.isArray(l.corrections)||l.corrections.length>20000)throw Error("Unsupported ledger");
 const entries=l.entries.map(entry);
 if(new Set(entries.map(e=>e.id)).size!==entries.length)throw Error("Duplicate payment ID");

 const budgets=l.budgets.map(raw=>{
  const b=exact(raw,["month","category","paise"]);
  if(typeof b.month!=="string"||!/^20\d\d-(0[1-9]|1[0-2])$/.test(b.month)||!oneOf(b.category,categories)||b.category==="Review"||!money(b.paise))throw Error("Invalid budget");
  return {month:b.month,category:b.category,paise:b.paise};
 });
 if(new Set(budgets.map(b=>b.month+"/"+b.category)).size!==budgets.length)throw Error("Duplicate budget");
 const targets=new Map(entries.map(e=>[e.id,e])),seen=new Set<string>(),voided=new Set<string>(),pending=new Set<string>(),confirmedNature=new Set<string>();
 const corrections:Correction[]=l.corrections.map(raw=>{
  const c=exact(raw,["id","entryId","date","action","category"]);
  if(typeof c.id!=="string"||!UUID.test(c.id)||seen.has(c.id)||typeof c.entryId!=="string"||!validDate(c.date)||!oneOf(c.action,["Category","Income category","Void","Restore void","Transfer pending","Restore transfer","Confirm nature","Restore nature"] as const))throw Error("Invalid correction");
  const target=targets.get(c.entryId);
  if(!target||c.date<target.date||(c.action==="Restore void"?!voided.has(target.id):voided.has(target.id)))throw Error("Invalid correction target");
  if(c.action==="Void"){if(c.category!==null||pending.has(target.id))throw Error("Restore pending transfer before voiding");voided.add(target.id);}
  else if(c.action==="Restore void"){if(c.category!==null)throw Error("Invalid restoration");voided.delete(target.id);}
  else if(c.action==="Confirm nature"||c.action==="Restore nature"){
   if(!isUnclassified(target.kind)||c.category!==null||pending.has(target.id)||(c.action==="Confirm nature")===confirmedNature.has(target.id))throw Error("Invalid nature correction");
   if(c.action==="Confirm nature")confirmedNature.add(target.id);else confirmedNature.delete(target.id);
  }
  else if(c.action==="Transfer pending"||c.action==="Restore transfer"){
   if(!isDebit(target.kind)||isCreditMethod(target.method)||c.category!==null||(c.action==="Transfer pending")===pending.has(target.id))throw Error("Invalid pending transfer correction");
   if(c.action==="Transfer pending")pending.add(target.id);else pending.delete(target.id);
  }
  else if(c.action==="Income category"){if(!(target.kind==="Income"||target.kind==="Unclassified credit"&&confirmedNature.has(target.id)&&!isCreditMethod(target.method))||!oneOf(c.category,incomeCategories))throw Error("Invalid income category change");}
  else if(pending.has(target.id)||!(["Expense","Refund"].includes(target.kind)||target.kind==="Unclassified debit"&&confirmedNature.has(target.id)||target.kind==="Unclassified credit"&&confirmedNature.has(target.id)&&isCreditMethod(target.method))||!oneOf(c.category,categories))throw Error("Invalid category change");
  seen.add(c.id);return {id:c.id,entryId:c.entryId,date:c.date,action:c.action,category:c.category as Category|IncomeCategory|null};
 });
 const operations=legacy?emptyOperations():validateOperations(l.operations,entries,voided);
 const splitIds=new Set((operations.splits??[]).reduce((m,s)=>{if(s.parts===null)m.delete(s.entryId);else m.set(s.entryId,s);return m;},new Map<string,NonNullable<Operations["splits"]>[number]>()).keys());
 if([...splitIds].some(id=>pending.has(id)))throw Error("Remove active split before transfer");
 if(operations.matches.some(m=>(m.kind==="Refund"||m.kind==="Reimbursement"||m.kind==="Duplicate"||m.kind==="Card settlement duplicate")&&(pending.has(m.leftId)||pending.has(m.rightId))))throw Error("Restore pending transfer before other reconciliation");
 const assets=validateAssets(l.assets);
 validatePropertyLinks(operations.propertyCases??[],assets);
 validateCapitalLinks(operations.capitalActivities??[],assets,operations.matches,voided,pending,splitIds);
 const captures=legacy||prior||v3?[]:validateCaptures(l.captures,entries);
 validateSourceMatches(captures,operations.matches);
 const walletState=validateWalletState(legacy||prior||v3||v4||v5||v6||v7||v8||v9?emptyWalletState():l.walletState,entries,voided);
 const result:Ledger={version:10,walletState,notificationReviews:legacy||prior||v3||v4||v5||v6||v7||v8?[]:validateReviewStamps(l.notificationReviews),taxFacts:legacy||prior||v3||v4||v5||v6||v7?[]:validateTaxFacts(l.taxFacts),budgetPlans:legacy||prior||v3||v4||v5||v6?[]:validateBudgetPlans(l.budgetPlans),wealthHistory:legacy||prior||v3||v4||v5?[]:validateHistory(l.wealthHistory),policies:legacy||prior||v3||v4?[]:validatePolicies(l.policies),captures,journeys:legacy||prior?[]:validateProgress(l.journeys),entries,budgets,corrections,assets,goals:validateGoalLinks(validateGoals(l.goals),assets),operations};
 validateFamilyLinks(result);validateSettlementLinks(result);validateLoanSchedules(result);if(operations.sharedExpenses)sharedExpenseOverview(result);validateGoalContributions(result);validatePartialTransfers(result,pending);if(operations.creditBook)creditPlanOverview(result);if(operations.lotBook)inventory(result);return result;
}
export function importSanitized(l:Ledger,payload:unknown):Ledger{
 return applyImport(l,payload);
}
export function addEntries(l:Ledger,items:unknown[],skipGenericRules=new Set<string>()):Ledger{
 if(items.length>1000)throw Error("Import limit exceeded");
 const byId=new Map(l.entries.map(e=>[e.id,e])),corrections=[...l.corrections],assignments=[...l.walletState.assignments];
 for(const raw of items){
  const e=entry(raw),prior=byId.get(e.id);
  if(prior&&JSON.stringify(prior)!==JSON.stringify(e))throw Error("Payment ID conflict");
  if(!prior){const routed=routeEntry(l.walletState,e);if(routed)assignments.push(routed);const category=skipGenericRules.has(e.id)?e.category:ruleCategory(e,l.operations.rules);if(category!==e.category)corrections.push({id:crypto.randomUUID(),entryId:e.id,date:day(),action:"Category",category});}
  byId.set(e.id,e);
 }
 return validate({...l,entries:[...byId.values()],corrections,walletState:{...l.walletState,assignments}});
}
export function activeEntries(l:Ledger):Entry[]{
 const choices=new Map<string,Category>(),incomeChoices=new Map<string,IncomeCategory>(),voided=new Set<string>(),pending=new Set<string>(),confirmedNature=new Set<string>();
 for(const c of l.corrections){
  if(c.action==="Void")voided.add(c.entryId);
  else if(c.action==="Restore void")voided.delete(c.entryId);
  else if(c.action==="Transfer pending")pending.add(c.entryId);
  else if(c.action==="Restore transfer")pending.delete(c.entryId);
  else if(c.action==="Confirm nature")confirmedNature.add(c.entryId);
  else if(c.action==="Restore nature")confirmedNature.delete(c.entryId);
  else if(c.action==="Income category")incomeChoices.set(c.entryId,c.category as IncomeCategory);
  else if(c.action==="Category")choices.set(c.entryId,c.category as Category);
 }
 const active:Entry[]=l.entries.filter(e=>!voided.has(e.id)).map(e=>{
  if(pending.has(e.id))return {...e,kind:"Transfer out",category:"Review"};
  if(isUnclassified(e.kind)&&!confirmedNature.has(e.id))return {...e};
  const kind=e.kind==="Unclassified debit"?"Expense":e.kind==="Unclassified credit"?(isCreditMethod(e.method)?"Refund":"Income"):e.kind;
  return {...e,kind,category:choices.get(e.id)??e.category,...(incomeChoices.has(e.id)?{incomeCategory:incomeChoices.get(e.id)}:{})};
 });
 const byId=new Map(active.map(e=>[e.id,e]));
 for(const s of l.operations.splits??[]){const e=byId.get(s.entryId);if(e){if(s.parts)e.expenseSplit=s.parts;else delete e.expenseSplit;}}
 for(const m of l.operations.matches){
  if(m.kind==="Refund"||m.kind==="Reimbursement"){const original=byId.get(m.leftId),refund=byId.get(m.rightId);if(original&&refund){refund.kind="Refund";refund.category=original.category;if(m.allocation)refund.expenseSplit=m.allocation;delete refund.incomeCategory;}}
  if(m.kind==="Self transfer"||m.kind==="Transfer reversal"||m.kind==="Transfer with fee"||m.kind==="Card settlement"||m.kind==="Partial transfer"){const debit=byId.get(m.leftId),credit=byId.get(m.rightId);if(debit&&credit){debit.kind="Transfer out";credit.kind="Transfer in";if(m.kind==="Transfer with fee")debit.transferFeePaise=debit.paise-credit.paise;if(m.kind==="Card settlement"){debit.cardSettlement=true;credit.cardSettlement=true;}debit.category="Review";credit.category="Review";delete credit.incomeCategory;}}
 }
 for(const r of l.operations.capitalActivities??[]){if(r.reversedOn!==null)continue;const e=byId.get(r.entryId);if(!e)continue;e.capitalActivity=r;e.category="Review";delete e.incomeCategory;e.kind=r.kind==="Investment contribution"?"Investment":r.kind==="Loan repayment"?"Debt payment":r.kind;}
 return active;
}
export function correct(l:Ledger,c:Correction):Ledger{return validate({...l,corrections:[...l.corrections,c]});}
// Only restore an actual voided record; the append-only log remains intact.
export function voidedEntries(l:Ledger):Entry[]{
 const ids=new Set<string>();
 for(const c of l.corrections){if(c.action==="Void")ids.add(c.entryId);else if(c.action==="Restore void")ids.delete(c.entryId);}
 return l.entries.filter(e=>ids.has(e.id));
}
export function restoreVoidedEntry(l:Ledger,entryId:string):Ledger{
 if(l.operations.matches.some(m=>m.rightId===entryId&&(m.kind==="Duplicate"||m.kind==="Card settlement duplicate")))throw Error("Undo duplicate reconciliation first");
 return correct(l,{id:crypto.randomUUID(),entryId,date:day(),action:"Restore void",category:null});
}
export function undoDuplicate(l:Ledger,matchId:string):Ledger{
 const m=l.operations.matches.find(m=>m.id===matchId&&(m.kind==="Duplicate"||m.kind==="Card settlement duplicate"));
 if(!m)throw Error("Choose a recorded duplicate resolution");
 // Keep the reviewed pair and original correction in history. Both records now count.
 return validate({...l,operations:{...l.operations,matches:l.operations.matches.map(x=>x.id===matchId?{id:x.id,leftId:x.leftId,rightId:x.rightId,kind:m.kind==="Duplicate"?"Different payments":"Rejected card duplicate"}:x)},corrections:[...l.corrections,{id:crypto.randomUUID(),entryId:m.rightId,date:day(),action:"Restore void",category:null}]});
}
export function confirmMovementNature(l:Ledger,entryId:string,confirmed=true):Ledger{
 const raw=l.entries.find(e=>e.id===entryId),active=activeEntries(l).find(e=>e.id===entryId);
 if(!raw||!active||!isUnclassified(raw.kind)||l.operations.matches.some(m=>m.leftId===entryId||m.rightId===entryId)||confirmed!==isUnclassified(active.kind))throw Error("Resolve linked movement before changing nature");
 return correct(l,{id:crypto.randomUUID(),entryId,date:day(),action:confirmed?"Confirm nature":"Restore nature",category:null});
}
export function classifyIncome(l:Ledger,entryId:string,category:IncomeCategory):Ledger{
 if(!activeEntries(l).some(e=>e.id===entryId&&e.kind==="Income"))throw Error("Choose an active income entry");
 return correct(l,{id:crypto.randomUUID(),entryId,date:day(),action:"Income category",category});
}
// User-confirmed pending transfers are recorded receivables, never inferred from
// an unexplained debit. The original source entry is retained for reconciliation.
export function pendingTransferEntries(l:Ledger):Entry[]{
 const linked=new Set(l.operations.matches.filter(m=>m.kind==="Self transfer"||m.kind==="Transfer reversal"||m.kind==="Transfer with fee"||m.kind==="Card settlement").map(m=>m.leftId));
 return activeEntries(l).filter(e=>e.kind==="Transfer out"&&!linked.has(e.id)).map(e=>({...e,paise:remainingPending(l,e.id,e.paise)})).filter(e=>e.paise>0);
}
export function markTransferPending(l:Ledger,entryId:string):Ledger{
 if(!activeEntries(l).some(e=>e.id===entryId&&isDebit(e.kind)&&!isCreditMethod(e.method)))throw Error("Choose an active non-credit debit");
 return correct(l,{id:crypto.randomUUID(),entryId,date:day(),action:"Transfer pending",category:null});
}
export function restorePendingTransfer(l:Ledger,entryId:string):Ledger{
 if(!pendingTransferEntries(l).some(e=>e.id===entryId))throw Error("Choose an unmatched pending transfer");
 return correct(l,{id:crypto.randomUUID(),entryId,date:day(),action:"Restore transfer",category:null});
}
export function resolveMatch(l:Ledger,m:import("./operations").Match):Ledger{
 const corrections=m.kind==="Duplicate"||m.kind==="Card settlement duplicate"?[...l.corrections,{id:crypto.randomUUID(),entryId:m.rightId,date:day(),action:"Void",category:null}]:l.corrections;
 return validate({...l,corrections,operations:{...l.operations,matches:[...l.operations.matches,m]}});
}
// Each record maps to equal and opposite entries. Opening balances and transfers
// do not affect income or spending. Investment outflow is not a market valuation.
export function postings(e:Entry):[string,number][]{
 const p=e.paise, wallet=e.method==="Cash"?"cash":isCreditMethod(e.method)?"card":"online";
 switch(e.kind){
 case "Unclassified debit":return [[wallet,-p],["unclassified-clearing",p]];
 case "Unclassified credit":return [[wallet,p],["unclassified-clearing",-p]];
 case "Wallet transfer":return [[wallet,-p],[wallet,p]];
 case "Transfer out":{const fee=e.transferFeePaise??0;return [[wallet,-p],["transfer-clearing",p-fee],...(fee?[["expense:Financial fees",fee] as [string,number]]:[])];}
 case "Transfer in":return [[wallet,p],["transfer-clearing",-p]];
 case "Opening cash":return [["cash",p],["opening",-p]];
 case "Opening online":return [["online",p],["opening",-p]];
 case "Opening card debt":return [["card",-p],["opening",p]];
 case "Credit card payment":return [[wallet,-p],["card",p]];
 case "Cash withdrawal":return [["online",-p],["cash",p]];
 case "Cash deposit":return [["cash",-p],["online",p]];
 case "Income":return [[wallet,p],["income",-p]];
 case "Refund":return [[wallet,p],...(e.expenseSplit??[{category:e.category,paise:p}]).map(({category,paise}):[string,number]=>["expense:"+category,-paise])];
 case "Expense":return [[wallet,-p],...(e.expenseSplit??[{category:e.category,paise:p}]).map(({category,paise}):[string,number]=>["expense:"+category,paise])];
 case "Investment":return [[wallet,-p],["investment",p]];
 case "Investment redemption":{const basis=e.capitalActivity?.principalPaise??null;return basis===null?[[wallet,p],["investment-redemption",-p]]:[[wallet,p],["investment",-basis],["realized-result",basis-p]];}
 case "Loan disbursement":return [[wallet,p],["loan-liability",-p]];
 case "Personal lending":return [[wallet,-p],["personal-receivable",p]];
 case "Personal recovery":return [[wallet,p],["personal-receivable",-p]];
 case "Debt payment":{const r=e.capitalActivity;if(!r)return [[wallet,-p],["debt-payment",p]];return [[wallet,-p],["debt-payment",r.principalPaise??0],["expense:Financial fees",r.interestPaise+r.feePaise]].filter((x):x is [string,number]=>typeof x[0]==="string"&&typeof x[1]==="number"&&x[1]!==0);}
 }
}
// Every expense report uses the same accounting projection, not raw entry type.
export function expenseParts(e:Entry):ExpensePart[]{
 return postings(e).filter(([a])=>a.startsWith("expense:")).map(([a,paise])=>({category:a.slice(8) as Category,paise}));
}
export function expenseAmount(e:Entry,category?:Category):number{return expenseParts(e).filter(p=>category===undefined||p.category===category).reduce((n,p)=>n+p.paise,0);}
export function setExpenseSplit(l:Ledger,entryId:string,parts:ExpensePart[]|null):Ledger{
 const raw=l.entries.find(e=>e.id===entryId),active=activeEntries(l).find(e=>e.id===entryId);
 if(!raw||raw.kind!=="Expense"||!active||active.kind!=="Expense"||parts===null&&!active.expenseSplit)throw Error("Choose an eligible expense");
 if(l.operations.matches.some(m=>m.leftId===entryId&&(m.kind==="Refund"||m.kind==="Reimbursement")))throw Error("Undo linked refunds before changing split");
 const revision={id:crypto.randomUUID(),entryId,date:day(),parts};
 return validate({...l,operations:{...l.operations,splits:[...(l.operations.splits??[]),revision]}});
}
export function moneyInTransitAt(l:Ledger,asOf=day()):number{
 return activeEntries(l).filter(e=>e.date<=asOf).reduce((total,e)=>total+postings(e).filter(([account])=>account==="transfer-clearing").reduce((n,[,p])=>n+p,0),0);
}
export function summarize(l:Ledger,month:string){
 const balances={cash:0,online:0,card:0};
 const spending:Record<Category,number>=Object.fromEntries(categories.map(c=>[c,0])) as Record<Category,number>;
 const incomeBreakdown=Object.fromEntries(incomeCategories.map(c=>[c,0])) as Record<IncomeCategory,number>;
 let income=0,invested=0,debt=0,review=0,cardPaid=0,cashFlow=0,moneyInTransit=0,unclassifiedDebit=0,unclassifiedCredit=0,unclassifiedCount=0,redeemed=0,realizedResult=0,unknownRedemptionBasis=0,borrowed=0,loanInterest=0,loanFees=0,lent=0,recovered=0;
 for(const e of activeEntries(l)){
  for(const [account,p] of postings(e)){if(account==="cash"||account==="online"||account==="card")balances[account]+=p;
   if(account==="transfer-clearing")moneyInTransit+=p;
   if(e.date.startsWith(month+"-")&&(account==="cash"||account==="online")&&!e.kind.startsWith("Opening"))cashFlow+=p;}
  if(isUnclassified(e.kind))unclassifiedCount++;
  if(!e.date.startsWith(month+"-"))continue;
  if(e.kind==="Unclassified debit")unclassifiedDebit+=e.paise;
  if(e.kind==="Unclassified credit")unclassifiedCredit+=e.paise;
  if(e.kind==="Income"){income+=e.paise;incomeBreakdown[e.incomeCategory??"Unclassified income"]+=e.paise;}
  const parts=expenseParts(e);for(const part of parts)spending[part.category]+=part.paise;if(parts.some(p=>p.category==="Review"))review++;
  if(e.kind==="Investment")invested+=e.paise;
  if(e.kind==="Investment redemption"){redeemed+=e.paise;if(e.capitalActivity?.principalPaise===null)unknownRedemptionBasis++;else realizedResult+=e.paise-(e.capitalActivity?.principalPaise??0);}
  if(e.kind==="Loan disbursement")borrowed+=e.paise;
  if(e.kind==="Personal lending")lent+=e.paise;
  if(e.kind==="Personal recovery")recovered+=e.paise;
  if(e.kind==="Debt payment"){debt+=e.capitalActivity?e.capitalActivity.principalPaise??0:e.paise;loanInterest+=e.capitalActivity?.interestPaise??0;loanFees+=e.capitalActivity?.feePaise??0;}
  if(e.kind==="Credit card payment"||e.kind==="Transfer in"&&e.cardSettlement)cardPaid+=e.paise;
 }
 const expenses=Object.values(spending).reduce((a,b)=>a+b,0);
 return {balances,spending,income,incomeBreakdown,expenses,invested,debt,review,cardPaid,cashFlow,moneyInTransit,redeemed,realizedResult,unknownRedemptionBasis,borrowed,lent,recovered,loanInterest,loanFees,unclassifiedDebit,unclassifiedCredit,unclassifiedCount,surplus:income-expenses-invested-debt,
  budgets:l.budgets.filter(b=>b.month===month).map(b=>({...b,spent:spending[b.category],status:spending[b.category]>b.paise?"Over limit":spending[b.category]>=b.paise*.9?"Near limit":"On track"}))};
}
