// Explicit scenarios, not eligibility or insurance product recommendations.
import {loanScenario} from "./calculators";
import type {Ledger} from "./ledger";
const MAX=100000000000;
const money=(n:number,min=0,max=MAX)=>{if(!Number.isSafeInteger(n)||n<min||n>max)throw Error("Invalid planning input");return n;};
const safe=(n:bigint)=>{if(n<0n||n>BigInt(Number.MAX_SAFE_INTEGER))throw Error("Amount out of range");return Number(n);};
export function floatingLoanScenario(x:{principal:number;months:number;initialBps:number;resets:{month:number;annualBps:number}[];mode:"Keep payment"|"Keep term"}){
 money(x.principal,1);money(x.months,1,480);money(x.initialBps,0,4000);
 if(!["Keep payment","Keep term"].includes(x.mode)||!Array.isArray(x.resets)||x.resets.length>40)throw Error("Invalid reset scenario");
 const byMonth=new Map<number,number>();for(const r of x.resets){money(r.month,2,x.months);money(r.annualBps,0,4000);if(byMonth.has(r.month))throw Error("Duplicate reset");byMonth.set(r.month,r.annualBps);}
 let balance=x.principal,rate=x.initialBps,emi=loanScenario(balance,rate,x.months).emi,total=0,interest=0;
 const rows:{month:number;annualBps:number;payment:number;interest:number;remaining:number}[]=[];
 for(let month=1;month<=720&&balance>0;month++){
 const reset=byMonth.get(month);
 if(reset!==undefined){rate=reset;if(x.mode==="Keep term")emi=loanScenario(balance,rate,x.months-month+1).emi;}
 const charge=safe((BigInt(balance)*BigInt(rate)+60000n)/120000n);
 if(emi<=charge)return {status:"Payment does not cover interest" as const,rows,total,interest,remaining:balance,months:null};
 const payment=Math.min(emi,balance+charge);balance=balance+charge-payment;total+=payment;interest+=charge;
 if(!Number.isSafeInteger(total)||!Number.isSafeInteger(interest))throw Error("Scenario exceeds precision");
 rows.push({month,annualBps:rate,payment,interest:charge,remaining:balance});
 }
 return {status:balance?"Horizon exhausted" as const:"Repaid" as const,rows,total,interest,remaining:balance,months:balance?null:rows.length};
}
export function protectionNeed(l:Ledger,now:string,x:{monthlySupport:number;supportMonths:number;oneTimeNeeds:number;accessibleAssets:number;confirmedPolicyIds:string[];confirmed:boolean}){
 money(x.monthlySupport);money(x.supportMonths,0,720);money(x.oneTimeNeeds);money(x.accessibleAssets);
 if(!x.confirmed||new Set(x.confirmedPolicyIds).size!==x.confirmedPolicyIds.length)throw Error("Confirm coverage and available resources");
 const selected=x.confirmedPolicyIds.map(id=>{const p=l.policies.find(p=>p.id===id&&p.kind==="Term life");if(!p||p.renewalOn<now)throw Error("Coverage requires independent review");return p;});
 const need=safe(BigInt(x.monthlySupport)*BigInt(x.supportMonths)+BigInt(x.oneTimeNeeds)),cover=selected.reduce((n,p)=>n+p.coverage,0);
 return {need,cover,assets:x.accessibleAssets,gap:Math.max(0,need-x.accessibleAssets-cover),premiumAnnual:selected.reduce((n,p)=>n+p.premium*(p.frequency==="Monthly"?12:1),0)};
}
