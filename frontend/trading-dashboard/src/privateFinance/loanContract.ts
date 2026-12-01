import {loanScenario} from "./calculators";
export type ContractRow={dueOn:string;principalPaise:number;interestPaise:number};
export type InstallmentAllocation={activityId:string;dueOn:string;principalPaise:number;interestPaise:number};
export type DatedLoanTerms={principalPaise:number;startedOn:string;firstDue:string;contractRows?:ContractRow[];allocations?:InstallmentAllocation[]};
export type ArchivedLoanTerms={annualBps:number;months:number;schedule:DatedLoanTerms;closedOn:string;closingPaise:number;paymentIds:string[]};
const ID=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const uid=(v:unknown):v is string=>typeof v==="string"&&ID.test(v);
export const validLoanDate=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==keys.sort().join(","))throw Error("Unexpected loan fields");return v as Record<string,unknown>;}
const has=(v:unknown,k:string)=>!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,k);
function n(v:unknown,min=0,max=100000000000):number{if(typeof v!=="number"||!Number.isSafeInteger(v)||v<min||v>max)throw Error("Invalid loan amount");return v;}
export function readDatedLoan(raw:unknown,annualBps:number,months:number):DatedLoanTerms{
 const s=exact(raw,["principalPaise","startedOn","firstDue",...(has(raw,"contractRows")?["contractRows"]:[]),...(has(raw,"allocations")?["allocations"]:[])]);
 const principalPaise=n(s.principalPaise,1);
 if(!validLoanDate(s.startedOn)||!validLoanDate(s.firstDue)||s.firstDue<s.startedOn)throw Error("Invalid loan dates");
 let contractRows:ContractRow[]|undefined,allocations:InstallmentAllocation[]|undefined;
 if(has(raw,"contractRows")){
  if(!Array.isArray(s.contractRows)||s.contractRows.length!==months||s.contractRows.length<1||s.contractRows.length>480)throw Error("Contract installment count");
  let prev="",total=0;
  contractRows=s.contractRows.map(v=>{const x=exact(v,["dueOn","principalPaise","interestPaise"]);if(!validLoanDate(x.dueOn)||x.dueOn<=prev)throw Error("Contract dates must increase");prev=x.dueOn;const p=n(x.principalPaise),i=n(x.interestPaise);if(!p&&!i)throw Error("Empty installment");total+=p;return {dueOn:x.dueOn,principalPaise:p,interestPaise:i};});
  if(contractRows[0].dueOn!==s.firstDue||total!==principalPaise)throw Error("Contract principal must reconcile");
 }else{
  const model=loanScenario(principalPaise,annualBps,months);
  if(Number(s.firstDue.slice(0,4))*12+Number(s.firstDue.slice(5,7))+model.months-1>2099*12+12)throw Error("Loan schedule exceeds supported dates");
 }
 if(has(raw,"allocations")){
  if(!Array.isArray(s.allocations)||s.allocations.length>5000)throw Error("Installment allocation limit");
  const seen=new Set<string>();
  allocations=s.allocations.map(v=>{const x=exact(v,["activityId","dueOn","principalPaise","interestPaise"]);if(!uid(x.activityId)||!validLoanDate(x.dueOn)||seen.has(x.activityId+"/"+x.dueOn))throw Error("Invalid installment allocation");seen.add(x.activityId+"/"+x.dueOn);const p=n(x.principalPaise),i=n(x.interestPaise);if(!p&&!i)throw Error("Empty allocation");return {activityId:x.activityId,dueOn:x.dueOn,principalPaise:p,interestPaise:i};});
 }
 if(contractRows&&!allocations)throw Error("Lender schedule requires explicit allocation mode");
 return {principalPaise,startedOn:s.startedOn,firstDue:s.firstDue,...(contractRows?{contractRows}:{}),...(allocations?{allocations}:{})};
}
export function readLoanHistory(raw:unknown,current:DatedLoanTerms):ArchivedLoanTerms[]{
 if(!Array.isArray(raw)||raw.length>30)throw Error("Loan revision limit");
 const seen=new Set<string>();
 const rows=raw.map(v=>{const r=exact(v,["annualBps","months","schedule","closedOn","closingPaise","paymentIds"]),annualBps=n(r.annualBps,0,4000),months=n(r.months,1,480),schedule=readDatedLoan(r.schedule,annualBps,months),closingPaise=n(r.closingPaise,1,schedule.principalPaise);
  if(!validLoanDate(r.closedOn)||r.closedOn<=schedule.startedOn||!Array.isArray(r.paymentIds)||r.paymentIds.length>5000)throw Error("Invalid loan revision");
  const paymentIds=r.paymentIds.map(x=>{if(!uid(x)||seen.has(x))throw Error("Repeated historical repayment");seen.add(x);return x;});
  return {annualBps,months,schedule,closedOn:r.closedOn,closingPaise,paymentIds};
 });
 for(let i=0;i<rows.length;i++){const next=rows[i+1]?.schedule??current;if(rows[i].closingPaise!==next.principalPaise||rows[i].closedOn!==next.startedOn)throw Error("Loan revision balances or dates conflict");}
 return rows;
}
