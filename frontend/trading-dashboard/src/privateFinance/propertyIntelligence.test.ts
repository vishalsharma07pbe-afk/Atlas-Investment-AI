import {it,expect} from "vitest";
import {emptyLedger,validate,day} from "./ledger";
import {wealth} from "./planning";
import {readPropertyCases,savePropertyCase,removePropertyCase,propertyReview,comparePropertyOffers,propertyFunding,propertyExit,reviewKeys,type PropertyCase} from "./propertyIntelligence";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const today=day(),old="2025-01-01";
const base=()=>validate({...emptyLedger(),assets:[{id:id(1),kind:"Property",valuePaise:10000000,valuedOn:today,maturityOn:null},{id:id(2),kind:"Other debt",valuePaise:4000000,valuedOn:today,maturityOn:null,loanTerms:{kind:"Home",annualBps:800,months:120,nextDue:today}}]});
const row:PropertyCase={id:id(3),jurisdiction:"Uttar Pradesh",type:"Resale home",assetId:id(1),mortgageId:id(2),price:8000000,quote:{on:today,duty:100000,registration:20000,legal:10000,tax:0,other:10000},reviews:reviewKeys.map(key=>({key,state:"Reviewed externally",on:today}))};
it("links recorded assets and mortgages without duplicating wealth, rejects private identifiers and duplicate links",()=>{
 const l=base(),next=savePropertyCase(l,row),review=propertyReview(next,row);
 expect(review).toMatchObject({costs:140000,recordedValue:10000000,linkedDebt:4000000,linkedEquity:6000000,reviewed:10});
 expect(wealth(next.assets,{cash:0,online:0,card:0})).toEqual(wealth(l.assets,{cash:0,online:0,card:0}));
 expect(validate(next)).toEqual(next);
 expect(()=>readPropertyCases([{...row,address:"private"}])).toThrow();
 expect(()=>savePropertyCase(next,{...row,id:id(4)})).toThrow();
 expect(()=>validate({...next,assets:next.assets.slice(0,1)})).toThrow();
 expect(removePropertyCase(next,row.id).assets).toEqual(l.assets);
});
it("withholds stale costs and unresolved legal reviews, resets evidence on changed context",()=>{
 const l=savePropertyCase(base(),row);
 const stale={...row,quote:{...row.quote!,on:old}};
 expect(propertyReview(l,stale).costs).toBeNull();
 const waived={...row,reviews:row.reviews.map(x=>x.key==="Independent legal review"?{...x,state:"Not applicable — confirmed externally" as const}:x)};
 expect(propertyReview(l,waived).readyForProfessionalReview).toBe(false);
 expect(()=>savePropertyCase(l,{...row,jurisdiction:"Delhi"})).toThrow();
 expect(savePropertyCase(l,{...row,jurisdiction:"Delhi",quote:null,reviews:[]}).operations.propertyCases![0].quote).toBeNull();
});
it("compares costs and interest stress without inventing available cash or loan offers",()=>{
 const offers=[{rate:800,months:120,fees:10000},{rate:900,months:120,fees:0}];
 const [a,b]=comparePropertyOffers(4000000,offers);
 expect(a.emi).toBeLessThan(b.emi);expect(a.stressEmi).toBeGreaterThan(a.emi);expect(a.total).toBeLessThan(b.total);
 const f=propertyFunding(base(),row,4000000,offers[0],1000);
 expect(f).toMatchObject({upfront:4150000,cashGap:null,monthlyGap:null});
 expect(()=>comparePropertyOffers(4000000,[{rate:3900,months:120,fees:0},offers[1]])).toThrow();
});
it("keeps sale cash, operating yield and economic gain separate; unknown tax is not zero",()=>{
 const x={purchase:8000000,acquisition:200000,improvements:100000,sale:10000000,saleFees:100000,taxAllowance:null,mortgage:4000000,annualRent:600000,vacancyBps:1000,annualMaintenance:40000,annualOtherCosts:20000,annualDebtPayments:300000};
 expect(propertyExit(x)).toMatchObject({operating:480000,annualCashFlow:180000,netYieldBps:578,economicGain:1600000,netSaleCashBeforeTax:5900000,netSaleCashAfterAllowance:null});
 expect(propertyExit({...x,taxAllowance:100000}).netSaleCashAfterAllowance).toBe(5800000);
 expect(()=>propertyExit({...x,vacancyBps:10001})).toThrow();
});

it("withholds readiness when mandatory state evidence is unavailable",()=>{
 const l=savePropertyCase(base(),row);
 const next=validate({...l,operations:{...l.operations,evidenceState:{retrievedOn:today,hash:"a".repeat(64),records:[],changedSources:[]}}});
 expect(propertyReview(next,row).readyForProfessionalReview).toBe(false);
 expect(propertyReview(next,row).gate.allowed).toBe(false);
 // An externally entered cost remains an assumption, not a verified statutory rule.
 expect(propertyReview(next,row).costs).toBe(140000);
 expect(propertyFunding(l,row,row.price,{rate:800,months:120,fees:1000},0).upfront).toBe(row.price+140000);
});
