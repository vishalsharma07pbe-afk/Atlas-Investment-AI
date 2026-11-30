// Reviewed boundaries, user-confirmed scheme terms. No provider/account access.
import {evidenceGate} from "./knowledgeGate";
import {reviewedRules,ruleReference,type RuleId} from "./reviewedRules";
import {monthlyGrowth} from "./longTermFinance";
import type {Ledger} from "./ledger";
const MAX=100000000000;
const int=(v:number,min=0,max=MAX)=>{if(!Number.isSafeInteger(v)||v<min||v>max)throw Error("Unsupported amount");return v;};
const round=(n:bigint,d:bigint)=>Number((n+d/2n)/d);
const ceil=(n:bigint,d:bigint)=>Number((n+d-1n)/d);
const date=(v:string)=>/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
function gate(l:Ledger,id:RuleId,now:string,confirmed:boolean){if(!confirmed||!evidenceGate(l,reviewedRules[id].sources,now).allowed)throw Error("Reviewed terms not available");}
export function epfCappedContribution(l:Ledger,now:string,x:{payMonth:string;eligibleWages:number;employeeBps:number;employerBps:number;epsEligible:boolean;confirmed:boolean}){
 gate(l,"epfContributions",now,x.confirmed);
 if(!/^20\d\d-(0[1-9]|1[0-2])$/.test(x.payMonth)||x.payMonth<"2014-09"||x.payMonth>now.slice(0,7)||x.payMonth==="2026-09"||x.payMonth==="2014-09")throw Error("Transition month requires actual payroll");
 int(x.eligibleWages);if(![1000,1200].includes(x.employeeBps)||![1000,1200].includes(x.employerBps))throw Error("Confirm applicable standard contribution rates");
 const ceiling=x.payMonth>="2026-10"?2500000:1500000,wages=Math.min(x.eligibleWages,ceiling);
 // Payroll rupee rounding, standard capped contribution; higher wage pension
 // elections and transition payroll must use independently observed amounts.
 const roundedRupee=(bps:number)=>round(BigInt(wages)*BigInt(bps),1000000n)*100;
 const employee=roundedRupee(x.employeeBps),employer=roundedRupee(x.employerBps),eps=x.epsEligible?roundedRupee(833):0;
 if(eps>employer)throw Error("Pension share exceeds employer contribution");
 return {ceiling,wages,employee,employer,eps,employerEPF:employer-eps,epfTotal:employee+employer-eps,rule:ruleReference("epfContributions",now)};
}
export function npsNormalExit(l:Ledger,now:string,x:{apw:number;sector:"Government"|"Non-government"|"Joined after 60";confirmed:boolean;lump:number;annuity:number;periodic:number;periodicYears:number;annuityRateBps:number}){
 gate(l,"npsNormal",now,x.confirmed);if(now<"2026-11-25")throw Error("Outside reviewed rule snapshot");
 int(x.apw,1);[x.lump,x.annuity,x.periodic].forEach(n=>int(n));int(x.periodicYears,0,60);int(x.annuityRateBps,0,2000);
 if(!["Government","Non-government","Joined after 60"].includes(x.sector)||x.lump+x.annuity+x.periodic!==x.apw||(!x.periodic&&x.periodicYears!==0)||x.periodic>0&&x.periodicYears===0)throw Error("Exit allocation must conserve APW");
 const lower=x.sector==="Joined after 60"?120000000:80000000;
 let maxLump=x.apw,minAnnuity=0,minimumPeriodicYears=0;
 if(x.apw>120000000){minAnnuity=ceil(BigInt(x.apw)*BigInt(x.sector==="Government"?4000:2000),10000n);maxLump=x.apw-minAnnuity;}
 else if(x.apw>lower){maxLump=60000000;minimumPeriodicYears=6;}
 if(x.lump>maxLump||x.annuity<minAnnuity||x.periodic>0&&x.periodicYears<minimumPeriodicYears)throw Error("Allocation conflicts with reviewed exit boundary");
 return {maxLump,minAnnuity,minimumPeriodicYears,annuityMonthly:round(BigInt(x.annuity)*BigInt(x.annuityRateBps),120000n),periodicMonthly:x.periodic?Math.floor(x.periodic/(x.periodicYears*12)):0,rule:ruleReference("npsNormal",now)};
}
export function retirementContributionScenario(x:{starting:number;employee:number;employer:number;voluntary:number;annualBps:number;months:number}){
 [x.starting,x.employee,x.employer,x.voluntary].forEach(n=>int(n));
 return monthlyGrowth(x.starting,x.employee+x.employer+x.voluntary,x.annualBps,x.months);
}
export function savingsPayoutSchedule(x:{principal:number;annualBps:number;months:number;frequency:1|2|4|12;taxBps:number;startOn:string}){
 int(x.principal,1);int(x.annualBps,0,3000);int(x.months,1,480);int(x.taxBps,0,10000);
 if(!date(x.startOn)||![1,2,4,12].includes(x.frequency)||x.months*x.frequency%12)throw Error("Whole payout periods required");
 const count=x.months*x.frequency/12,gross=round(BigInt(x.principal)*BigInt(x.annualBps),BigInt(10000*x.frequency)),net=gross-round(BigInt(gross)*BigInt(x.taxBps),10000n);
 const y=Number(x.startOn.slice(0,4)),m=Number(x.startOn.slice(5,7))-1,d=Number(x.startOn.slice(8)),step=12/x.frequency;
 const rows=Array.from({length:count},(_,i)=>{const month=m+(i+1)*step,date=new Date(Date.UTC(y,month,Math.min(d,new Date(Date.UTC(y,month+1,0)).getUTCDate()))).toISOString().slice(0,10);return {date,gross,net,principal:i===count-1?x.principal:0};});
 return {rows,grossTotal:gross*count,netTotal:net*count,principal:x.principal,maturityOn:rows[count-1].date};
}

// Standard single adult MIS and age-60+ SCSS deposits only. Joint interests,
// early retiree eligibility and extension rules require issuer review.
export function standardIncomeScheme(l:Ledger,now:string,x:{scheme:"MIS"|"SCSS";age:number;existingPrincipal:number;proposed:number;annualBps:number;taxBps:number;confirmed:boolean}){
 gate(l,"smallSavings",now,x.confirmed);
 if(now<"2026-11-30"||!["MIS","SCSS"].includes(x.scheme))throw Error("Outside reviewed scheme scope");
 int(x.age,18,120);int(x.existingPrincipal);int(x.proposed,100000);int(x.annualBps,0,3000);int(x.taxBps,0,10000);
 if(x.scheme==="SCSS"&&x.age<60)throw Error("Early-retiree eligibility requires external review");
 if(x.proposed%100000)throw Error("Use whole ₹1000 deposit multiples");
 const limit=x.scheme==="MIS"?90000000:300000000,remaining=Math.max(0,limit-x.existingPrincipal);
 if(x.proposed>remaining)throw Error("Aggregate confirmed deposits exceed reviewed ceiling");
 const frequency=x.scheme==="MIS"?12:4;
 const gross=round(BigInt(x.proposed)*BigInt(x.annualBps),BigInt(frequency*10000)),tax=round(BigInt(gross)*BigInt(x.taxBps),10000n);
 return {limit,remainingBefore:remaining,remainingAfter:remaining-x.proposed,gross,net:gross-tax,frequency,termYears:5,rule:ruleReference("smallSavings",now)};
}
