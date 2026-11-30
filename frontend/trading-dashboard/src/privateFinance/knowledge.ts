// Bundled public evidence only. No private inputs enter the public research path.
// A reviewed reference pack is not a live official feed or legal certification.
export const reviewedOn="2026-11-30",reviewBy="2026-12-30";
export const sources={
 oldTax:{publisher:"Income Tax Department",title:"AY 2026–27 individual tax slabs",url:"https://www.incometax.gov.in/iec/foportal/help/individual/return-applicable-1"},
 oldSalary:{publisher:"Income Tax Department",title:"Salary deductions, 1961 Act",url:"https://wm.incometaxindia.gov.in/w/deductions-allowable-to-tax-payer"},
 oldRebate:{publisher:"Income Tax Department",title:"Rebate and marginal relief",url:"https://wm.incometaxindia.gov.in/w/resident-benefits-allowable"},
 finance2026:{publisher:"Government of India",title:"Finance Act 2026, First Schedule Part I-B, pp. 84–85",url:"https://www.incometaxindia.gov.in/documents/d/guest/finance-act-2026-pdf-1"},
 newAct:{publisher:"Income Tax Department",title:"Income-tax Act 2025 as amended, section 156",url:"https://www.incometaxindia.gov.in/documents/20117/43006/Income-tax-Act-2025_2026_2026-08-25_10-41-45_a1d3cd_en.pdf/b6240d88-c54c-d2b6-04ee-5703d0bcde4f"},
 newTax:{publisher:"Income Tax Department",title:"Income-tax Act 2025, section 202",url:"https://wmstatic-prd.incometaxindia.gov.in/web/guest/w/section-202-78"},
 newSalary:{publisher:"Income Tax Department",title:"Income-tax Act 2025, section 19",url:"https://wmstatic-prd.incometaxindia.gov.in/web/guest/w/section-19-199"},
 itr:{publisher:"Income Tax Department",title:"ITR-1 preparation and filing guidance",url:"https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/file-itr-1-sahaj-online"},
 itr2:{publisher:"Income Tax Department",title:"ITR-2 FAQs",url:"https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/itr-2/itr-2-faqs"},
 estimator:{publisher:"Income Tax Department",title:"Income and tax estimator",url:"https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/income-and-tax-estimator-um"},
 dicgc:{publisher:"DICGC",title:"Guide to deposit insurance",url:"https://www.dicgc.org.in/guide-to-deposit-insurance"},
 savings:{publisher:"India Post",title:"Small savings schemes",url:"https://www.indiapost.gov.in/banking-services/savings"},
 gsec:{publisher:"Reserve Bank of India",title:"Retail Direct frequently asked questions",url:"https://www.rbi.org.in/scripts/FAQView.aspx/FAQView.aspx?Id=145"},
 nps:{publisher:"NPS Trust",title:"National Pension System",url:"https://npstrust.org.in/"},
 epf:{publisher:"EPFO",title:"Official employer and membership portal",url:"https://unifiedportal-emp.epfindia.gov.in/epfo/"},
 sebi:{publisher:"SEBI Investor",title:"Investment factors and suitability",url:"https://investor.sebi.gov.in/investment-thingsbeforeinv.html"},
 risk:{publisher:"SEBI Investor",title:"Understanding the mutual fund Riskometer",url:"https://investor.sebi.gov.in/riskometer.html"},
 property:{publisher:"Ministry of Housing and Urban Affairs",title:"RERA legislation and official updates",url:"https://www.mohua.gov.in/documents/acts-and-policies/rera-YDM4EzMtQWa"},
 reraAct:{publisher:"India Code",title:"Real Estate (Regulation and Development) Act 2016",url:"https://www.indiacode.nic.in/indiacode/handle/123456789/2158?view_type=browse"},
} as const;
export type SourceKey=keyof typeof sources;
export const sourceKeys=Object.keys(sources) as SourceKey[];
export function evidenceCurrent(now:string){return /^\d{4}-\d{2}-\d{2}$/.test(now)&&now>=reviewedOn&&now<=reviewBy;}
export const journeys={
 "ITR preparation":{version:1,scope:"AY 2026–27 only; confirm filing route and applicable dates with the official portal. Checklist is not a return or form eligibility determination.",steps:[
  {id:"period",text:"Confirm income period, residency and applicable return form",type:"Required",source:"oldTax"},
  {id:"salary",text:"Check salary certificates and taxable allowances, if applicable",type:"Conditional",source:"itr"},
  {id:"ais",text:"Review AIS and Form 26AS against your own income and tax records",type:"Required review",source:"itr"},
  {id:"other",text:"Collect interest, dividends, gains and other income evidence where relevant",type:"Conditional",source:"itr2"},
  {id:"deductions",text:"Check supporting proof for deductions you actually qualify for",type:"Conditional",source:"itr2"},
  {id:"compare",text:"Compare regimes using applicable rules and verify the tax estimate",type:"Required review",source:"estimator"},
  {id:"filing",text:"Use the official portal to file the correct return and pay any balance due",type:"External action",source:"itr"},
  {id:"verify",text:"Verify the return through an approved method and retain acknowledgment",type:"External action",source:"itr"},
 ]},
 "Buy a property":{version:1,scope:"India-wide preliminary review only. State, property type, sale structure and local requirements determine mandatory documents; lawyer must verify title and approvals.",steps:[
  {id:"budget",text:"Check cash available, reserve, loan cost and purchase costs",type:"Recommended",source:"property"},
  {id:"registration",text:"Verify project registration and disclosures with state RERA, where applicable",type:"Conditional statutory",source:"reraAct"},
  {id:"title",text:"Have an independent lawyer review title chain, seller authority and encumbrances",type:"Professional review",source:"reraAct"},
  {id:"plan",text:"Check sanctioned plans, permitted use and applicable project approvals",type:"Conditional statutory",source:"reraAct"},
  {id:"completion",text:"Check applicable completion or occupancy certificates and handover status",type:"Conditional statutory",source:"reraAct"},
  {id:"agreement",text:"Review sale agreement, payment conditions and delivery obligations with counsel",type:"Professional review",source:"property"},
  {id:"cost",text:"Verify state-specific duties, registration fees, taxes and document requirements",type:"Jurisdiction review",source:"property"},
  {id:"transfer",text:"Complete applicable conveyance, registration and post-transfer formalities with counsel",type:"External action",source:"reraAct"},
 ]},
 "Protect bank savings":{version:1,scope:"Education only; eligibility and balances must be verified for each insured bank in the same right and capacity.",steps:[
  {id:"bank",text:"Verify the bank is covered by DICGC",type:"Required review",source:"dicgc"},
  {id:"sum",text:"Combine covered deposits and interest in the same bank and capacity",type:"Required review",source:"dicgc"},
  {id:"term",text:"Check withdrawal terms, rate changes, taxation and maturity",type:"Required review",source:"dicgc"},
  {id:"options",text:"Compare eligible deposits and government savings alternatives",type:"Recommended",source:"savings"},
 ]},
 "Prepare for retirement":{version:1,scope:"General retirement planning, not a guaranteed pension projection.",steps:[
  {id:"expenses",text:"Estimate future living expenses and retirement horizon",type:"Recommended",source:"sebi"},
  {id:"epf",text:"Check EPF participation and official contribution records, if eligible",type:"Conditional",source:"epf"},
  {id:"nps",text:"Review NPS market risk and applicable exit rules, if considering it",type:"Conditional",source:"nps"},
  {id:"savings",text:"Compare lock-in, access, inflation and income needs",type:"Required review",source:"savings"},
  {id:"review",text:"Review diversification and actual scheme risks before investing",type:"Required review",source:"risk"},
 ]},
} as const satisfies Record<string,{version:number;scope:string;steps:readonly {id:string;text:string;type:string;source:SourceKey}[]}>;
export type JourneyKey=keyof typeof journeys;
export const journeyKeys=Object.keys(journeys) as JourneyKey[];
export type JourneyProgress={journey:JourneyKey;version:number;checked:string[]};
export function validateProgress(raw:unknown):JourneyProgress[]{
 if(!Array.isArray(raw)||raw.length>journeyKeys.length)throw Error("Invalid journey records");
 const seen=new Set<JourneyKey>();
 return raw.map(v=>{
  if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="checked,journey,version"||!journeyKeys.includes(v.journey)||seen.has(v.journey))throw Error("Invalid journey");
  const key=v.journey as JourneyKey,j=journeys[key];
  if(v.version!==j.version||!Array.isArray(v.checked)||v.checked.length>j.steps.length||new Set(v.checked).size!==v.checked.length||v.checked.some((id:unknown)=>typeof id!=="string"||!j.steps.some(s=>s.id===id)))throw Error("Invalid journey progress");
  seen.add(key);return {journey:key,version:j.version,checked:[...v.checked]};
 });
}
export const taxPeriods=["AY 2026–27 (FY 2025–26)","TY 2026–27 (FY 2026–27)"] as const;
export const taxAges=["Under 60","60–79","80 or older"] as const;
export type TaxPeriod=typeof taxPeriods[number];export type TaxAge=typeof taxAges[number];
export function taxSources(period:TaxPeriod):SourceKey[]{return period===taxPeriods[0]?["oldTax","oldSalary","oldRebate","estimator"]:["finance2026","newTax","newSalary","newAct","estimator"];}
const MAX=500000000; // up to INR 50 lakh, no surcharge
function amount(v:number,max=MAX){if(!Number.isSafeInteger(v)||v<0||v>max)throw Error("Amount outside supported range");return v;}
const pct=(n:number,p:number)=>Math.round(n*p/100);
function slab(taxable:number,thresholds:[number,number][]){
 let total=0;
 for(let i=0;i<thresholds.length;i++){const [start,rate]=thresholds[i],end=thresholds[i+1]?.[0]??Number.MAX_SAFE_INTEGER;total+=pct(Math.max(0,Math.min(taxable,end)-start),rate);}
 return total;
}
export function compareTax(input:{period:TaxPeriod;age:TaxAge;resident:boolean;ordinaryOnly:boolean;salary:number;other:number;oldDeductions:number;newDeductions:number;credits:number},now:string){
 if(!evidenceCurrent(now)||!taxPeriods.includes(input.period)||!taxAges.includes(input.age)||input.resident!==true||input.ordinaryOnly!==true)throw Error("Tax scope or reviewed evidence not available");
 const gross=amount(amount(input.salary)+amount(input.other));amount(input.oldDeductions);amount(input.newDeductions);amount(input.credits);
 // Input is salary before standard deduction plus ordinary taxable other income.
 // Separate verified applicable deductions, not guessed eligibility.
 const compute=(modern:boolean)=>{
  const standard=Math.min(input.salary,modern?7500000:5000000),deductions=modern?input.newDeductions:input.oldDeductions;
  if(deductions>gross-standard)throw Error("Deductions exceed supported income");
  const taxable=Math.round((gross-standard-deductions)/1000)*1000; // nearest INR 10
  const oldFloor=input.age==="80 or older"?50000000:input.age==="60–79"?30000000:25000000;
  const raw=modern?slab(taxable,[[40000000,5],[80000000,10],[120000000,15],[160000000,20],[200000000,25],[240000000,30]]):slab(taxable,[[oldFloor,5],[50000000,20],[100000000,30]]);
  const relief=modern?(taxable<=120000000?Math.min(raw,6000000):Math.max(0,raw-(taxable-120000000))):(taxable<=50000000?Math.min(raw,1250000):0);
  const beforeCess=raw-relief,cess=pct(beforeCess,4);
  const tax=Math.round((beforeCess+cess)/1000)*1000;
  return {standard,deductions,taxable,raw,relief,cess,tax,remaining:Math.max(0,tax-input.credits),excessCredit:Math.max(0,input.credits-tax)};
 };
 const old=compute(false),modern=compute(true);
 return {old,modern,difference:Math.abs(old.tax-modern.tax),lower:old.tax===modern.tax?"Equal":old.tax<modern.tax?"Old":"New",period:input.period,ruleVersion:input.period===taxPeriods[0]?"ITA1961-AY2026-27-v1":"ITA2025-TY2026-27-v1"};
}
export function depositProtection(totalWithInterest:number,insuredBankConfirmed:boolean,now:string){
 amount(totalWithInterest,100000000000);
 if(!evidenceCurrent(now)||!insuredBankConfirmed)return null;
 const limit=50000000;return {withinLimit:Math.min(limit,totalWithInterest),aboveLimit:Math.max(0,totalWithInterest-limit)};
}
export function researchPaths(input:{capital:number;reserve:number;nearTerm:number;months:number;risk:"Capital protection"|"Balanced"|"Growth";retirement:boolean;ppfEligible:boolean},now:string){
 if(!evidenceCurrent(now))return {status:"Evidence needs review",available:null,paths:[] as {name:string;reason:string;source:SourceKey}[]};
 const capital=amount(input.capital,100000000000),reserve=amount(input.reserve,100000000000),nearTerm=amount(input.nearTerm,100000000000);
 if(!Number.isInteger(input.months)||input.months<1||input.months>600||!["Capital protection","Balanced","Growth"].includes(input.risk))throw Error("Invalid planning assumptions");
 const available=Math.max(0,capital-reserve-nearTerm),paths:{name:string;reason:string;source:SourceKey}[]=[];
 if(!available)return {status:"Protect near-term needs first",available,paths};
 paths.push({name:"Eligible bank FD / RD",reason:"Check insurance coverage, actual interest, maturity and early exit costs.",source:"dicgc"},{name:"Government securities",reason:"Match maturity to the goal; selling early may produce a loss.",source:"gsec"});
 if(input.ppfEligible&&input.months>=180)paths.push({name:"PPF",reason:"Long-term savings; confirm contribution, withdrawal and eligibility rules.",source:"savings"});
 if(input.risk!=="Capital protection"&&input.months>=60){
  paths.push({name:"Diversified mutual funds",reason:"Market-linked; compare scheme Riskometer, expenses and loss capacity.",source:"risk"});
  if(input.retirement)paths.push({name:"NPS",reason:"Retirement-linked market risk and withdrawal restrictions require review.",source:"nps"});
 }
 if(input.retirement)paths.push({name:"EPF, if employed and eligible",reason:"Check participation and applicable contribution/access rules.",source:"epf"});
 return {status:"Research alternatives only",available,paths};
}
