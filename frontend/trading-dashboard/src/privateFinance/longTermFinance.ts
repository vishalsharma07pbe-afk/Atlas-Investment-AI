// Deterministic, hypothetical future cash flows. These are not scheme rules,
// verified provider balances, guaranteed returns or pension entitlements.
const MAX=100000000000;
function integer(v:number,min:number,max:number){if(!Number.isSafeInteger(v)||v<min||v>max)throw Error("Unsupported financial assumption");return v;}
function safe(v:bigint){if(v<0n||v>BigInt(Number.MAX_SAFE_INTEGER))throw Error("Amount outside supported precision");return Number(v);}
const BASE=120000n;
const nearest=(a:bigint,b:bigint)=>(a+b/2n)/b;
const ceil=(a:bigint,b:bigint)=>(a+b-1n)/b;
export function monthlyGrowth(value:number,contribution:number,annualBps:number,months:number){
 integer(value,0,MAX);integer(contribution,0,MAX);integer(annualBps,-10000,3000);integer(months,0,720);
 let balance=BigInt(value);
 const rate=BASE+BigInt(annualBps);
 for(let i=0;i<months;i++)balance=nearest(balance*rate,BASE)+BigInt(contribution);
 const projected=safe(balance),contributed=safe(BigInt(value)+BigInt(contribution)*BigInt(months));
 return {projected,contributed,growth:projected-contributed};
}
export function bondCashFlows(input:{face:number;cost:number;couponBps:number;months:number;frequency:number;redemption:number;taxBps:number}){
 const {face,cost,couponBps,months,frequency,redemption,taxBps}=input;
 integer(face,1,MAX);integer(cost,1,MAX);integer(couponBps,0,4000);integer(months,1,480);integer(redemption,0,MAX);integer(taxBps,0,10000);
 if(![1,2,4,12].includes(frequency)||months*frequency%12!==0)throw Error("Whole coupon periods required");
 const gross=safe(nearest(BigInt(face)*BigInt(couponBps),BigInt(10000*frequency))),net=safe(nearest(BigInt(gross)*BigInt(10000-taxBps),10000n));
 const count=months*frequency/12,netCoupons=safe(BigInt(net)*BigInt(count)),total=safe(BigInt(netCoupons)+BigInt(redemption));
 return {grossCoupon:gross,netCoupon:net,netCoupons,total,profit:total-cost,periods:count};
}
export function retirementProjection(x:{starting:number;monthly:number;spendingToday:number;pensionAtRetirement:number;monthsToRetirement:number;retirementMonths:number;inflationBps:number;accumulationBps:number;retirementRealBps:number}){
 integer(x.starting,0,MAX);integer(x.monthly,0,MAX);integer(x.spendingToday,1,MAX);integer(x.pensionAtRetirement,0,MAX);integer(x.monthsToRetirement,0,720);integer(x.retirementMonths,1,720);integer(x.inflationBps,0,2000);integer(x.accumulationBps,-10000,3000);integer(x.retirementRealBps,-5000,2000);
 const growth=monthlyGrowth(x.starting,x.monthly,x.accumulationBps,x.monthsToRetirement);
 const spending=monthlyGrowth(x.spendingToday,0,x.inflationBps,x.monthsToRetirement).projected;
 const gap=Math.max(0,spending-x.pensionAtRetirement);
 // Work backwards: end-of-month withdrawal in constant retirement-start
 // rupees, real return per month, round required starting capital upward.
 let corpus=0n;const rate=BASE+BigInt(x.retirementRealBps);
 for(let i=0;i<x.retirementMonths;i++)corpus=ceil((corpus+BigInt(gap))*BASE,rate);
 const required=safe(corpus);
 return {spending,gap,projected:growth.projected,required,shortfall:Math.max(0,required-growth.projected),surplus:Math.max(0,growth.projected-required)};
}
export function retirementStress(x:Parameters<typeof retirementProjection>[0]){
 const base=retirementProjection(x);
 const adverse=retirementProjection({...x,accumulationBps:Math.max(-10000,x.accumulationBps-300),retirementRealBps:Math.max(-5000,x.retirementRealBps-200),retirementMonths:Math.min(720,x.retirementMonths+60)});
 return {base,adverse};
}

export function retirementFunding(x:Parameters<typeof retirementProjection>[0],monthlyLimit:number|null){
 integer(x.monthly,0,MAX);if(monthlyLimit!==null)integer(monthlyLimit,0,MAX);
 const solve=(scenario:typeof x)=>{
 const initial=retirementProjection({...scenario,monthly:0});
 if(!initial.shortfall)return 0;
 if(!scenario.monthsToRetirement)return null;
 const feasible=(n:number)=>{try{return retirementProjection({...scenario,monthly:n}).shortfall===0;}catch{return true;}};
 if(!feasible(MAX))return null;
 let lo=0,hi=MAX;
 while(lo<hi){const mid=lo+Math.floor((hi-lo)/2);if(feasible(mid))hi=mid;else lo=mid+1;}
 try{return retirementProjection({...scenario,monthly:lo}).shortfall===0?lo:null;}catch{return null;}
 };
 const base=solve(x),adverse=solve({...x,accumulationBps:Math.max(-10000,x.accumulationBps-300),retirementRealBps:Math.max(-5000,x.retirementRealBps-200),retirementMonths:Math.min(720,x.retirementMonths+60)});
 const gap=(required:number|null)=>required===null||monthlyLimit===null?null:Math.max(0,required-monthlyLimit);
 return {base,adverse,monthlyLimit,baseGap:gap(base),adverseGap:gap(adverse)};
}
