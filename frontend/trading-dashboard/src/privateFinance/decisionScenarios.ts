import {activeEntries,summarize,type Ledger} from "./ledger";
import {loanScenario} from "./calculators";
import {protectionOverview} from "./protection";
const MAX=100000000000;
const integer=(v:number,min:number,max:number)=>{if(!Number.isSafeInteger(v)||v<min||v>max)throw Error("Invalid scenario");return v;};
function scaled(v:number,bps:number,divisor=10000){
 const n=BigInt(v)*BigInt(bps),d=BigInt(divisor);
 const result=n>=0n?(n+d/2n)/d:(n-d/2n)/d;
 if(result>BigInt(Number.MAX_SAFE_INTEGER)||result<BigInt(Number.MIN_SAFE_INTEGER))throw Error("Scenario exceeds precision");
 return Number(result);
}
function grow(v:number,bps:number){return v+scaled(v,bps,120000);}
function safe(v:number){if(!Number.isSafeInteger(v))throw Error("Scenario exceeds precision");return v;}
export type HousingInput={price:number;down:number;purchaseCosts:number;startingCapital:number;monthlyBudget:number;rent:number;ownershipMonthly:number;loanBps:number;loanMonths:number;months:number;rentIncreaseBps:number;homeGrowthBps:number;cashReturnBps:number;saleCostBps:number};
export function housingComparison(x:HousingInput){
 [x.price,x.down,x.purchaseCosts,x.startingCapital,x.monthlyBudget,x.rent,x.ownershipMonthly].forEach(v=>integer(v,0,MAX));
 integer(x.loanBps,0,4000);integer(x.loanMonths,1,480);integer(x.months,1,360);
 integer(x.rentIncreaseBps,0,2000);integer(x.homeGrowthBps,-5000,3000);integer(x.cashReturnBps,-5000,3000);integer(x.saleCostBps,0,10000);
 if(!x.price||x.down>x.price||x.startingCapital<x.down+x.purchaseCosts)throw Error("Upfront funding insufficient");
 const principal=x.price-x.down,loan=principal?loanScenario(principal,x.loanBps,x.loanMonths):null;
 let buyCash=x.startingCapital-x.down-x.purchaseCosts,rentCash=x.startingCapital,home=x.price,rent=x.rent,loanBalance=principal,buyPaid=0,rentPaid=0;
 let shortfallAt:number|null=null;
 for(let month=1;month<=x.months;month++){
  if(month>1&&(month-1)%12===0)rent=safe(rent+scaled(rent,x.rentIncreaseBps));
  const payment=loan?.rows[month-1]?.payment??0;
  loanBalance=loan?.rows[month-1]?.remaining??0;
  const ownerCost=payment+x.ownershipMonthly;
  buyPaid=safe(buyPaid+ownerCost);rentPaid=safe(rentPaid+rent);
  if((ownerCost>x.monthlyBudget||rent>x.monthlyBudget)&&shortfallAt===null)shortfallAt=month;
  // Equal monthly budget; unused budget and starting cash remain invested
  // under identical assumptions. No modeled borrowing to cover a shortfall.
  buyCash=safe(grow(buyCash,x.cashReturnBps)+x.monthlyBudget-ownerCost);
  rentCash=safe(grow(rentCash,x.cashReturnBps)+x.monthlyBudget-rent);
  home=safe(grow(home,x.homeGrowthBps));
 }
 const proceeds=safe(home-scaled(home,x.saleCostBps)-loanBalance);
 return {buyCash,rentCash,home,loanBalance,proceeds,buyPaid,rentPaid,shortfallAt,
  buyTerminal:shortfallAt===null?safe(buyCash+proceeds):null,rentTerminal:shortfallAt===null?rentCash:null};
}
export function rentalYield(price:number,monthlyRent:number,yearlyExpenses:number,acquisitionCosts:number){
 integer(price,1,MAX);[monthlyRent,yearlyExpenses,acquisitionCosts].forEach(v=>integer(v,0,MAX));
 const income=monthlyRent*12,net=income-yearlyExpenses;
 return {grossBps:Math.round(income/(price+acquisitionCosts)*10000),netBps:Math.round(net/(price+acquisitionCosts)*10000),net};
}
export function debtOverview(l:Ledger,now:string){
 const p=protectionOverview(l,now),s=summarize(l,now.slice(0,7));
 const prior=Array.from({length:3},(_,i)=>new Date(Date.UTC(Number(now.slice(0,4)),Number(now.slice(5,7))-2-i,1)).toISOString().slice(0,7));
 const active=activeEntries(l),income=prior.map(month=>summarize(l,month).income);
 const known=income.every(n=>n>0)&&prior.every(m=>active.some(e=>e.date.startsWith(m+"-")&&e.kind==="Income"));
 const observedIncome=known?Math.floor(income.reduce((a,b)=>a+b,0)/3):null;
 const cardDebt=Math.max(0,-s.balances.card);
 // Card minimum payments and other obligations are unknown, not zero.
 const ratio=p.monthlyLoan!==null&&observedIncome!==null&&cardDebt===0?100*p.monthlyLoan/observedIncome:null;
 const sorted=p.loans.filter(a=>a.terms&&a.scenario).sort((a,b)=>b.terms!.annualBps-a.terms!.annualBps||a.balance-b.balance);
 return {observedIncome,ratio,monthlyLoan:p.monthlyLoan,cardDebt,loanBalance:p.debt,complete:p.monthlyLoan!==null&&cardDebt===0,sorted};
}
export function loanRefinance(x:{balance:number;oldBps:number;oldMonths:number;newBps:number;newMonths:number;costs:number}){
 integer(x.costs,0,MAX);
 const a=loanScenario(x.balance,x.oldBps,x.oldMonths),b=loanScenario(x.balance,x.newBps,x.newMonths);
 return {oldMonthly:a.emi,newMonthly:b.emi,oldTotal:a.total,newTotal:b.total+x.costs,nominalSaving:a.total-b.total-x.costs,extraMonths:b.months-a.months};
}
// User-selected funding need, no inference of insurance suitability from
// policy face values. Only explicitly selected, separately payable coverage.
export function coverGap(target:number,confirmedCover:number){
 integer(target,0,MAX);integer(confirmedCover,0,MAX);return Math.max(0,target-confirmedCover);
}
