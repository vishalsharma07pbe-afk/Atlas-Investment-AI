// Local typed protection records only: no insurer, lender, beneficiary,
// policy number, health details, documents or confidential identifiers.
import {loanScenario} from "./calculators";
import {loanSchedule} from "./loanSchedule";
import {readDatedLoan,readLoanHistory,type DatedLoanTerms,type ArchivedLoanTerms} from "./loanContract";
import type {Asset} from "./planning";
import type {Ledger} from "./ledger";
export const policyKinds=["Health","Term life","Vehicle","Home","Other"] as const;
export const loanKinds=["Home","Education","Vehicle","Personal","Other"] as const;
export type Policy={id:string;kind:typeof policyKinds[number];coverage:number;premium:number;renewalOn:string;frequency:"Monthly"|"Yearly"};
export type LoanTerms={kind:typeof loanKinds[number];annualBps:number;months:number;nextDue:string;schedule?:DatedLoanTerms;history?:ArchivedLoanTerms[]};
const ID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).length!==keys.length||keys.some(k=>!Object.prototype.hasOwnProperty.call(v,k)))throw Error("Unexpected protection fields");return v as Record<string,unknown>;}
function integer(v:unknown,min:number,max:number):number{if(typeof v!=="number"||!Number.isSafeInteger(v)||v<min||v>max)throw Error("Invalid amount");return v;}
function date(v:unknown):v is string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v))return false;const d=new Date(v+"T00:00:00Z");return Number.isFinite(+d)&&d.toISOString().slice(0,10)===v;}
function one<T extends string>(v:unknown,opts:readonly T[]):v is T{return typeof v==="string"&&opts.includes(v as T);}
export function validatePolicies(raw:unknown):Policy[]{
 if(!Array.isArray(raw)||raw.length>100)throw Error("Policy limit");
 const rows=raw.map(v=>{const p=exact(v,["id","kind","coverage","premium","renewalOn","frequency"]);if(typeof p.id!=="string"||!ID.test(p.id)||!one(p.kind,policyKinds)||!date(p.renewalOn)||!one(p.frequency,["Monthly","Yearly"] as const))throw Error("Invalid protection record");
 return {id:p.id,kind:p.kind,coverage:integer(p.coverage,1,100000000000),premium:integer(p.premium,1,100000000000),renewalOn:p.renewalOn,frequency:p.frequency};});
 if(new Set(rows.map(r=>r.id)).size!==rows.length)throw Error("Duplicate policy");return rows;
}
export function validateLoanTerms(raw:unknown,kind:Asset["kind"],balance:number):LoanTerms|null{
 if(raw===null)return null;
 if(kind!=="Other debt")throw Error("Loan terms require a debt asset");
 const scheduled=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"schedule");
 const historical=!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,"history");
 const t=exact(raw,["kind","annualBps","months","nextDue",...(scheduled?["schedule"]:[]),...(historical?["history"]:[])]);
 if(historical&&!scheduled)throw Error("Loan history requires current schedule");
 if(!one(t.kind,loanKinds)||!date(t.nextDue))throw Error("Invalid loan details");
 const annualBps=integer(t.annualBps,0,4000),months=integer(t.months,1,480);
 if(scheduled){
  const schedule=readDatedLoan(t.schedule,annualBps,months);
  if(schedule.firstDue!==t.nextDue||balance>schedule.principalPaise)throw Error("Invalid dated loan balance");
  const history=historical?readLoanHistory(t.history,schedule):undefined;
  return {kind:t.kind,annualBps,months,nextDue:t.nextDue,schedule,...(history?{history}:{})};
 }
 if(balance>0)loanScenario(balance,annualBps,months);
 return {kind:t.kind,annualBps,months,nextDue:t.nextDue};
}
const days=(a:string,b:string)=>Math.round((Date.parse(b+"T00:00:00Z")-Date.parse(a+"T00:00:00Z"))/86400000);
export function protectionOverview(l:Ledger,now:string){
 const policies=l.policies.map(p=>({...p,days:days(now,p.renewalOn)})).sort((a,b)=>a.days-b.days);
 const loans=l.assets.filter(a=>a.kind==="Other debt"&&a.valuePaise>0&&!a.personalDebt).map(a=>{
  const schedule=loanSchedule(l,a,now);
  const due=schedule?schedule.next?.date??null:a.loanTerms?.nextDue??null;
  return {id:a.id,balance:a.valuePaise,asOf:a.valuedOn,terms:a.loanTerms??null,days:due?days(now,due):null,scenario:schedule?(schedule.reconciled?schedule.model:null):a.loanTerms?loanScenario(a.valuePaise,a.loanTerms.annualBps,a.loanTerms.months):null,schedule};
 });
 const monthlyPremium=policies.reduce((n,p)=>n+(p.frequency==="Monthly"?p.premium:Math.ceil(p.premium/12)),0);
 const debt=l.assets.filter(a=>a.kind==="Other debt").reduce((n,a)=>n+a.valuePaise,0);
 const monthlyLoan=!l.assets.some(a=>a.kind==="Other debt"&&a.personalDebt&&a.valuePaise>0)&&loans.every(a=>a.scenario!==null)?loans.reduce((n,a)=>n+(a.scenario?.emi??0),0):null;
 return {policies,loans,monthlyPremium,debt,monthlyLoan,duePolicies:policies.filter(p=>p.days<=30).length,dueLoans:loans.filter(a=>a.days!==null&&a.days<=7).length};
}
