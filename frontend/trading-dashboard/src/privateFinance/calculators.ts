// Deterministic, user-assumed scenario calculators. No live prices or offer terms.
const MAX=100000000000;
function integer(v:number,min:number,max:number){if(!Number.isSafeInteger(v)||v<min||v>max)throw Error("Unsupported scenario input");return v;}
const round=(n:bigint,d:bigint)=>(n+d/2n)/d;
function safe(n:bigint){if(n>BigInt(Number.MAX_SAFE_INTEGER)||n<0n)throw Error("Scenario outside supported range");return Number(n);}
export function loanScenario(principal:number,annualBps:number,months:number,extraMonthly=0){
 integer(principal,1,MAX);integer(annualBps,0,4000);integer(months,1,480);integer(extraMonthly,0,MAX);
 const p=BigInt(principal),base=120000n,r=BigInt(annualBps),growth=(base+r)**BigInt(months),den=base**BigInt(months);
 const emi=r===0n?round(p,BigInt(months)):round(p*r*growth,base*(growth-den));
 if(emi<1n)throw Error("Payment below supported precision");
 let balance=p,total=0n,interestTotal=0n;const rows:{month:number;payment:number;interest:number;principal:number;remaining:number}[]=[];
 for(let i=1;i<=months&&balance>0n;i++){
  const interest=round(balance*r,base),due=balance+interest,payment=i===months?due:(emi+BigInt(extraMonthly)>due?due:emi+BigInt(extraMonthly));
  if(payment<=interest)throw Error("Payment does not reduce balance");
  balance=due-payment;total+=payment;interestTotal+=interest;
  rows.push({month:i,payment:safe(payment),interest:safe(interest),principal:safe(payment-interest),remaining:safe(balance)});
 }
 return {emi:safe(emi),total:safe(total),interest:safe(interestTotal),months:rows.length,rows};
}
export function propertyScenario(input:{price:number;down:number;fees:number;capital:number;reserve:number;monthlyIncome:number;monthlyNeeds:number;existingPayments:number;annualBps:number;months:number}){
 const {price,down,fees,capital,reserve,monthlyIncome,monthlyNeeds,existingPayments,annualBps,months}=input;
 [price,down,fees,capital,reserve,monthlyIncome,monthlyNeeds,existingPayments].forEach(x=>integer(x,0,MAX));
 if(price<=0||down>price||annualBps>3800)throw Error("Invalid property terms");
 integer(annualBps,0,3800);integer(months,1,480);
 const principal=price-down,loan=principal?loanScenario(principal,annualBps,months):null,stress=principal?loanScenario(principal,annualBps+200,months):null;
 const upfront=down+fees,availableAfterReserve=capital-reserve-upfront;
 const monthlyAfter=monthlyIncome-monthlyNeeds-existingPayments-(loan?.emi??0),stressAfter=monthlyIncome-monthlyNeeds-existingPayments-(stress?.emi??0);
 return {upfront,availableAfterReserve,monthlyAfter,stressAfter,loan,stress,affordable:availableAfterReserve>=0&&monthlyAfter>=0&&stressAfter>=0};
}
// Interest assumes nominal compounding at selected frequency, exact whole periods,
// end of period balance, no early withdrawal or withholding.
export function termDeposit(principal:number,annualBps:number,months:number,frequency:1|2|4|12){
 integer(principal,1,MAX);integer(annualBps,0,3000);integer(months,1,480);
 if(![1,2,4,12].includes(frequency)||months*frequency%12!==0)throw Error("Use whole compounding periods");
 const n=BigInt(months*frequency/12),base=BigInt(10000*frequency);
 const result=safe(round(BigInt(principal)*(base+BigInt(annualBps))**n,base**n));
 return {maturity:result,interest:result-principal};
}
export function metalScenario(weightMg:number,purityBps:number,ratePaisePerGram:number,resaleBps:number,cost:number){
 integer(weightMg,1,1000000000);integer(purityBps,1,10000);integer(ratePaisePerGram,1,MAX);integer(resaleBps,0,10000);integer(cost,0,MAX);
 const value=safe(round(BigInt(weightMg)*BigInt(purityBps)*BigInt(ratePaisePerGram),1000n*10000n));
 const resale=safe(round(BigInt(value)*BigInt(10000-resaleBps),10000n));
 return {value,resale,gain:resale-cost};
}
export function retirementScenario(monthlyToday:number,yearsUntil:number,inflationBps:number,retirementYears:number){
 integer(monthlyToday,1,MAX);integer(yearsUntil,0,60);integer(inflationBps,0,2000);integer(retirementYears,1,60);
 const n=BigInt(yearsUntil),base=10000n;
 const firstMonthly=round(BigInt(monthlyToday)*(base+BigInt(inflationBps))**n,base**n);
 // Assumes zero real return throughout retirement; no claim of safe withdrawal.
 return {firstMonthly:safe(firstMonthly),corpus:safe(firstMonthly*BigInt(12*retirementYears))};
}
