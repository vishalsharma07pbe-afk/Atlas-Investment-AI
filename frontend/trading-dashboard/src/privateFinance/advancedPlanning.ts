import {termDeposit} from "./calculators";
import {effectiveGoals,goalPlan} from "./planning";
import {integratedPlan} from "./integratedPlan";
import {evidenceGate} from "./knowledgeGate";
import {researchPaths} from "./knowledge";
import type {Ledger} from "./ledger";
const MAX=100000000000;
const int=(v:number,min=0,max=MAX)=>{if(!Number.isSafeInteger(v)||v<min||v>max)throw Error("Unsupported assumption");return v;};
const safe=(n:bigint)=>{if(n<0n||n>BigInt(Number.MAX_SAFE_INTEGER))throw Error("Scenario exceeds precision");return Number(n);};
const ratio=(n:number,bps:number,base=10000)=>safe((BigInt(n)*BigInt(bps)+BigInt(base)/2n)/BigInt(base));
export type DebtAssumption={id:string;balance:number;annualBps:number;minimum:number};
export function debtPayoff(debts:DebtAssumption[],monthlyBudget:number,mode:"Avalanche"|"Snowball",maxMonths=480){
 int(monthlyBudget,1);int(maxMonths,1,720);
 if(!debts.length||debts.length>100||new Set(debts.map(x=>x.id)).size!==debts.length||!["Avalanche","Snowball"].includes(mode))throw Error("Invalid debts");
 const rows=debts.map(d=>({...d,balance:int(d.balance,1),annualBps:int(d.annualBps,0,6000),minimum:int(d.minimum,1),interest:0,paid:0,clearedOn:null as number|null}));
 const total=rows.reduce((n,d)=>n+d.balance,0);if(!Number.isSafeInteger(total))throw Error("Debt total exceeds precision");
 let interest=0,paid=0,month=0;
 const monthly:{month:number;payment:number;remaining:number;interest:number}[]=[];
 for(month=1;month<=maxMonths&&rows.some(r=>r.balance>0);month++){
 const open=rows.filter(r=>r.balance>0);let charge=0;
 for(const r of open){const i=ratio(r.balance,r.annualBps,120000);r.balance+=i;r.interest+=i;charge+=i;}
 const minimum=open.reduce((n,r)=>n+Math.min(r.minimum,r.balance),0);
 if(minimum>monthlyBudget)return {status:"Budget below required payments" as const,months:null,interest:null,paid:null,remaining:null,monthly:[],debts:[],initial:total};
 if(open.some(r=>r.minimum<=ratio(r.balance-ratio(r.balance,r.annualBps,120000),r.annualBps,120000))&&monthlyBudget<=minimum&&charge>=minimum)return {status:"Payments do not cover modeled interest" as const,months:null,interest:null,paid:null,remaining:null,monthly:[],debts:[],initial:total};
 let available=monthlyBudget,payment=0;
 const pay=(r:typeof rows[number],n:number)=>{const p=Math.min(n,r.balance);r.balance-=p;r.paid+=p;available-=p;payment+=p;if(r.balance===0&&r.clearedOn===null)r.clearedOn=month;};
 for(const r of open)pay(r,r.minimum);
 const order=open.filter(r=>r.balance>0).sort((a,b)=>mode==="Avalanche"?b.annualBps-a.annualBps||a.balance-b.balance||a.id.localeCompare(b.id):a.balance-b.balance||b.annualBps-a.annualBps||a.id.localeCompare(b.id));
 for(const r of order){if(available<=0)break;pay(r,available);}
 interest+=charge;paid+=payment;const remaining=rows.reduce((n,r)=>n+r.balance,0);
 if(!Number.isSafeInteger(interest)||!Number.isSafeInteger(paid)||!Number.isSafeInteger(remaining))throw Error("Scenario exceeds precision");
 monthly.push({month,payment,remaining,interest:charge});
 }
 const remaining=rows.reduce((n,r)=>n+r.balance,0);
 return {status:remaining===0?"Repaid" as const:"Horizon exhausted" as const,months:remaining===0?monthly.length:null,interest,paid,remaining,monthly,debts:rows,initial:total};
}
export function earlyDepositExit(x:{principal:number;actualAnnualBps:number;elapsedMonths:number;frequency:1|2|4|12;penaltyBps:number;fixedFee:number;interestTaxBps:number}){
 int(x.principal,1);int(x.actualAnnualBps,0,3000);int(x.elapsedMonths,1,480);int(x.penaltyBps,0,3000);int(x.fixedFee);int(x.interestTaxBps,0,10000);
 // Enter the issuer's actual applicable elapsed-tenure rate and rate reduction.
 const effective=Math.max(0,x.actualAnnualBps-x.penaltyBps),gross=termDeposit(x.principal,effective,x.elapsedMonths,x.frequency),tax=ratio(gross.interest,x.interestTaxBps);
 if(x.fixedFee>gross.maturity-tax)throw Error("Charges exceed proceeds");
 return {effectiveBps:effective,gross:gross.maturity,interest:gross.interest,tax,net:gross.maturity-tax-x.fixedFee,netGain:gross.maturity-tax-x.fixedFee-x.principal};
}
export function bondYield(x:{cost:number;face:number;couponBps:number;periods:number;frequency:1|2|4|12;redemption:number;couponTaxBps:number;exitFees:number}){
 int(x.cost,1);int(x.face,1);int(x.couponBps,0,4000);int(x.periods,1,480);int(x.redemption,0);int(x.couponTaxBps,0,10000);int(x.exitFees);
 if(![1,2,4,12].includes(x.frequency)||x.exitFees>x.redemption)throw Error("Invalid bond terms");
 const gross=ratio(x.face,x.couponBps,10000*x.frequency),coupon=gross-ratio(gross,x.couponTaxBps),terminal=x.redemption-x.exitFees;
 if(!coupon&&!terminal)return null;
 const pv=(r:number)=>{let sum=0;for(let i=1;i<=x.periods;i++)sum+=(coupon+(i===x.periods?terminal:0))/(1+r)**i;return sum;};
 let low=-.99,high=10;if(pv(low)<x.cost||pv(high)>x.cost)return null;
 for(let i=0;i<100;i++){const mid=(low+high)/2;if(pv(mid)>x.cost)low=mid;else high=mid;}
 const annual=(1+(low+high)/2)**x.frequency-1;
 if(!Number.isFinite(annual))return null;
 return {annualBps:Math.round(annual*10000),coupon,terminal,netReceipts:coupon*x.periods+terminal};
}
export function prioritizedGoals(l:Ledger,now:string,monthly:number,priorities:string[],months=120){
 int(monthly);int(months,1,720);
 const goals=effectiveGoals(l.goals,l.assets),plans=goals.map(g=>({...goalPlan(g,now),id:g.id,kind:g.kind,funded:0}));
 if(new Set(priorities).size!==priorities.length||priorities.some(id=>!plans.some(p=>p.id===id)))throw Error("Invalid goal priority");
 const rank=(id:string)=>{const i=priorities.indexOf(id);return i<0?priorities.length+(goals.find(g=>g.id===id)?.priority??2):i;};
 let unused=0;
 for(let month=1;month<=months;month++){
 let available=monthly;
 const due=plans.filter(p=>p.months>=month&&p.funded<p.remaining).sort((a,b)=>a.months-b.months||rank(a.id)-rank(b.id)||a.id.localeCompare(b.id));
 for(const p of due){const n=Math.min(available,p.remaining-p.funded);p.funded+=n;available-=n;if(!available)break;}
 unused+=available;
 }
 return {rows:plans.map(p=>({...p,gap:p.months<=months?Math.max(0,p.remaining-p.funded):null})),unused,months};
}
export function suitabilityReview(l:Ledger,now:string,input:{months:number;risk:"Capital protection"|"Balanced"|"Growth";maxLoss:number;nearTerm:number;retirement:boolean;ppfEligible:boolean;confirmed:boolean}){
 int(input.months,1,600);int(input.maxLoss);int(input.nearTerm);
 const p=integratedPlan(l,now),reasons:string[]=[];
 const evidence=evidenceGate(l,["dicgc","gsec","risk","savings","nps","epf"],now);
 if(!evidence.allowed)reasons.push(evidence.reason);
 if(!input.confirmed)reasons.push("Confirm horizon, liquidity and loss capacity");
 if(p.cashBoundary===null)reasons.push("Recorded reserves, debts, coverage or commitments are unresolved");
 if(p.cashBoundary!==null&&p.cashBoundary<=input.nearTerm)reasons.push("No capital remains after additional near-term needs");
 if(p.cashBoundary!==null&&input.maxLoss>Math.max(0,p.cashBoundary-input.nearTerm))reasons.push("Loss capacity exceeds remaining capital");
 if(reasons.length)return {reasons,available:null,paths:[] as ReturnType<typeof researchPaths>["paths"]};
 const capital=p.cashBoundary!,risk=input.maxLoss===0?"Capital protection":input.risk;
 const result=researchPaths({capital,reserve:0,nearTerm:input.nearTerm,months:input.months,risk,retirement:input.retirement,ppfEligible:input.ppfEligible},now);
 return {reasons,available:result.available,paths:result.paths};
}
