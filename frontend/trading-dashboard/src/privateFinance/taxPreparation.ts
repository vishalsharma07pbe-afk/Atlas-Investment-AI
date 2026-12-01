// Tax preparation stores only typed annual totals. Receipts are not taxable income.
// No PAN, account, employer, return, document, or external request.
import {activeEntries,incomeCategories,expenseAmount,type Ledger} from "./ledger";
import {evidenceGate} from "./knowledgeGate";
import {compareTax,taxSources,taxPeriods,taxAges,type TaxPeriod,type TaxAge} from "./knowledge";
export const taxAmountFields=["salary","interest","dividends","rentalTaxable","otherOrdinary","oldDeductions","newDeductions","tds","advanceTax","selfAssessment","expectedReceipts"] as const;
export type TaxAmountField=typeof taxAmountFields[number];
export type TaxFacts={period:TaxPeriod;age:TaxAge;resident:boolean;confirmed:boolean;specialIncome:boolean;businessIncome:boolean;foreignIncome:boolean;losses:boolean;receiptsConfirmed:boolean}&Record<TaxAmountField,number>;
const flags=["resident","confirmed","specialIncome","businessIncome","foreignIncome","losses","receiptsConfirmed"] as const;
const keys=["period","age",...flags,...taxAmountFields];
const max=100000000000;
export function validateTaxFacts(raw:unknown):TaxFacts[]{
 if(!Array.isArray(raw)||raw.length>taxPeriods.length)throw Error("Invalid tax records");
 const rows=raw.map(v=>{
  if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected tax fields");
  const r=v as Record<string,unknown>;
  if(!taxPeriods.includes(r.period as TaxPeriod)||!taxAges.includes(r.age as TaxAge)||flags.some(k=>typeof r[k]!=="boolean")||taxAmountFields.some(k=>typeof r[k]!=="number"||!Number.isSafeInteger(r[k])||Number(r[k])<0||Number(r[k])>max))throw Error("Invalid tax facts");
  return Object.fromEntries(keys.map(k=>[k,r[k]])) as TaxFacts;
 });
 if(new Set(rows.map(r=>r.period)).size!==rows.length)throw Error("Duplicate tax period");return rows;
}
export function blankTaxFacts(period:TaxPeriod):TaxFacts{
 return {period,age:taxAges[0],resident:false,confirmed:false,specialIncome:false,businessIncome:false,foreignIncome:false,losses:false,receiptsConfirmed:false,salary:0,interest:0,dividends:0,rentalTaxable:0,otherOrdinary:0,oldDeductions:0,newDeductions:0,tds:0,advanceTax:0,selfAssessment:0,expectedReceipts:0};
}
export function taxReceiptReview(l:Ledger,period:TaxPeriod){
 if(!taxPeriods.includes(period))throw Error("Unsupported period");
 const year=period===taxPeriods[0]?2025:2026,start=year+"-04-01",end=(year+1)+"-03-31";
 const rows=activeEntries(l).filter(e=>e.kind==="Income"&&e.date>=start&&e.date<=end);
 const months=Array.from({length:12},(_,i)=>{const date=new Date(Date.UTC(year,3+i,1)).toISOString().slice(0,7);const records=rows.filter(e=>e.date.startsWith(date));return {date,count:records.length,paise:records.reduce((s,e)=>s+e.paise,0)};});
 return {start,end,recorded:rows.reduce((s,e)=>s+e.paise,0),count:rows.length,months};
}
export function taxEvidenceReview(l:Ledger,period:TaxPeriod){
 const receipts=taxReceiptReview(l,period),rows=activeEntries(l).filter(e=>e.date>=receipts.start&&e.date<=receipts.end);
 const income=Object.fromEntries(incomeCategories.map(c=>[c,0])) as Record<typeof incomeCategories[number],number>;
 for(const e of rows)if(e.kind==="Income")income[e.incomeCategory??"Unclassified income"]+=e.paise;
 const sales=rows.filter(e=>e.kind==="Investment redemption"),known=sales.filter(e=>e.capitalActivity?.principalPaise!==null&&e.capitalActivity?.principalPaise!==undefined);
 return {income,redemptions:sales.length,unknownBasis:sales.length-known.length,knownResult:known.length?known.reduce((n,e)=>n+e.paise-e.capitalActivity!.principalPaise!,0):null,unclassified:rows.filter(e=>e.kind==="Unclassified debit"||e.kind==="Unclassified credit").length,pending:l.captures.filter(c=>c.status==="Pending"&&c.event.date>=receipts.start&&c.event.date<=receipts.end).length,recordedTaxPayments:rows.reduce((n,e)=>n+expenseAmount(e,"Taxes"),0)};
}
export function taxReview(l:Ledger,facts:TaxFacts,now:string){
 const f=validateTaxFacts([facts])[0],receipts=taxReceiptReview(l,f.period);
 const other=f.interest+f.dividends+f.rentalTaxable+f.otherOrdinary,credits=f.tds+f.advanceTax+f.selfAssessment;
 const evidence=taxEvidenceReview(l,f.period);
 const unsupported=f.specialIncome||f.businessIncome||f.foreignIncome||f.losses;
 let estimate:ReturnType<typeof compareTax>|null=null;
 let reason="";
 if(evidence.redemptions)reason="Recorded redemptions require capital-gain scope review; ordinary-only estimate withheld.";
 else if(evidence.unclassified||evidence.pending)reason="Resolve pending or unclassified money movements in this financial year before ordinary-only preparation.";
 else if(f.receiptsConfirmed&&receipts.recorded!==f.expectedReceipts)reason="Recorded receipts differ from the confirmed net receipt total; reconcile before estimating.";
 else if(unsupported)reason="Special-rate income, business, foreign income or losses need a different reviewed calculation.";
 else if(!f.resident||!f.confirmed)reason="Confirm residency and reviewed taxable amounts and deductions.";
 else if(now<receipts.end)reason="Income period still in progress; enter estimates for the full period before using the separate scenario calculator.";
 else if(!evidenceGate(l,taxSources(f.period),now).allowed)reason=evidenceGate(l,taxSources(f.period),now).reason;
 else try{estimate=compareTax({period:f.period,age:f.age,resident:true,ordinaryOnly:true,salary:f.salary,other,oldDeductions:f.oldDeductions,newDeductions:f.newDeductions,credits},now);}catch{reason="The current reviewed tax rules or supported amounts do not cover these facts.";}
 return {receipts,evidence,receiptDifference:f.receiptsConfirmed?receipts.recorded-f.expectedReceipts:null,other,credits,estimate,reason};
}
