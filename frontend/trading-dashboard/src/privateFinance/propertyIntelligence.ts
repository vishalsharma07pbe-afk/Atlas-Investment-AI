// Private property metadata references existing assets, never adds another valuation.
// No address, seller, title identifier, project number, document or network request.
import {day,validate,type Ledger} from "./ledger";
import type {Asset} from "./planning";
import {loanScenario} from "./calculators";
import {integratedPlan} from "./integratedPlan";
import {sources} from "./knowledge";
import {evidenceGate} from "./knowledgeGate";
export const jurisdictions=["Andaman and Nicobar Islands","Andhra Pradesh","Arunachal Pradesh","Assam","Bihar","Chandigarh","Chhattisgarh","Dadra and Nagar Haveli and Daman and Diu","Delhi","Goa","Gujarat","Haryana","Himachal Pradesh","Jammu and Kashmir","Jharkhand","Karnataka","Kerala","Ladakh","Lakshadweep","Madhya Pradesh","Maharashtra","Manipur","Meghalaya","Mizoram","Nagaland","Odisha","Puducherry","Punjab","Rajasthan","Sikkim","Tamil Nadu","Telangana","Tripura","Uttar Pradesh","Uttarakhand","West Bengal"] as const;
export const propertyTypes=["Ready home","Under-construction home","Resale home","Land","Commercial"] as const;
export const reviewKeys=["State duties and fees","RERA applicability and registration","Title chain and seller authority","Encumbrance and mortgage release","Land use and sanctioned plans","Occupancy or completion certificate","Agreement and payment terms","Local dues and tax","Conveyance and registration","Independent legal review"] as const;
export const reviewStates=["Not reviewed","Reviewed externally","Not applicable — confirmed externally","Issue found"] as const;
export const propertySources={registration:sources.propertyRegistration.url,valuation:sources.propertyValuation.url,rera:sources.property.url,tax:sources.propertyGains.url} as const;
export type CostQuote={on:string;duty:number;registration:number;legal:number;tax:number;other:number};
export type PropertyCase={id:string;jurisdiction:typeof jurisdictions[number];type:typeof propertyTypes[number];assetId:string|null;mortgageId:string|null;price:number;quote:CostQuote|null;reviews:{key:typeof reviewKeys[number];state:typeof reviewStates[number];on:string}[]};
const MAX=100000000000;
function int(v:unknown,min=0,max=MAX):number{if(typeof v!=="number"||!Number.isSafeInteger(v)||v<min||v>max)throw Error("Invalid property amount");return v;}
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected property fields");return v as Record<string,unknown>;}
function member<T extends string>(v:unknown,opts:readonly T[]):T{if(typeof v!=="string"||!opts.includes(v as T))throw Error("Unsupported property option");return v as T;}
function id(v:unknown):string{if(typeof v!=="string"||!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(v))throw Error("Invalid anonymous alias");return v;}
function date(v:unknown):string{if(typeof v!=="string"||!/^20\d\d-\d\d-\d\d$/.test(v)||!Number.isFinite(Date.parse(v))||new Date(v+"T00:00:00Z").toISOString().slice(0,10)!==v||v>day())throw Error("Invalid review date");return v;}
function quote(raw:unknown):CostQuote|null{if(raw===null)return null;const r=exact(raw,["on","duty","registration","legal","tax","other"]);return {on:date(r.on),duty:int(r.duty),registration:int(r.registration),legal:int(r.legal),tax:int(r.tax),other:int(r.other)};}
export function readPropertyCases(raw:unknown):PropertyCase[]{
 if(!Array.isArray(raw)||raw.length>100)throw Error("Property case limit");
 const rows=raw.map(v=>{const r=exact(v,["id","jurisdiction","type","assetId","mortgageId","price","quote","reviews"]);if(!Array.isArray(r.reviews)||r.reviews.length>reviewKeys.length)throw Error("Invalid property reviews");
 const reviews=r.reviews.map(v=>{const x=exact(v,["key","state","on"]);return {key:member(x.key,reviewKeys),state:member(x.state,reviewStates),on:date(x.on)};});
 if(new Set(reviews.map(x=>x.key)).size!==reviews.length)throw Error("Duplicate review");
 return {id:id(r.id),jurisdiction:member(r.jurisdiction,jurisdictions),type:member(r.type,propertyTypes),assetId:r.assetId===null?null:id(r.assetId),mortgageId:r.mortgageId===null?null:id(r.mortgageId),price:int(r.price,1),quote:quote(r.quote),reviews};});
 for(const values of [rows.map(r=>r.id),rows.flatMap(r=>r.assetId?[r.assetId]:[]),rows.flatMap(r=>r.mortgageId?[r.mortgageId]:[])])if(new Set(values).size!==values.length)throw Error("Duplicate property or mortgage link");
 return rows;
}
export function validatePropertyLinks(rows:PropertyCase[],assets:Asset[]){
 const map=new Map(assets.map(a=>[a.id,a]));
 for(const r of rows){if(r.assetId!==null&&map.get(r.assetId)?.kind!=="Property")throw Error("Property link requires existing property asset");
 if(r.mortgageId!==null&&(!r.assetId||map.get(r.mortgageId)?.kind!=="Other debt"||map.get(r.mortgageId)?.loanTerms?.kind!=="Home"))throw Error("Mortgage link requires recorded home loan and property");}
}
export function savePropertyCase(l:Ledger,row:PropertyCase){const previous=(l.operations.propertyCases??[]).find(r=>r.id===row.id);
 // Changed underlying transaction context invalidates old reviews and quotes.
 if(previous&&(previous.jurisdiction!==row.jurisdiction||previous.type!==row.type||previous.assetId!==row.assetId||previous.price!==row.price)&&(row.quote!==null||row.reviews.length))throw Error("Reset review and cost quote after context change");
 return validate({...l,operations:{...l.operations,propertyCases:[...(l.operations.propertyCases??[]).filter(r=>r.id!==row.id),row]}});}
export function removePropertyCase(l:Ledger,id:string){return validate({...l,operations:{...l.operations,propertyCases:(l.operations.propertyCases??[]).filter(r=>r.id!==id)}});}
export function propertyReview(l:Ledger,r:PropertyCase,now=day()){
 const gate=evidenceGate(l,["property","reraAct","propertyRegistration","propertyValuation"],now),age=(on:string)=>(Date.parse(now)-Date.parse(on))/86400000;
 const quoteCurrent=r.quote!==null&&age(r.quote.on)>=0&&age(r.quote.on)<=30;
 const issues=r.reviews.filter(x=>x.state==="Issue found").length;
 const reviewed=r.reviews.filter(x=>x.state==="Reviewed externally"||x.state==="Not applicable — confirmed externally").filter(x=>age(x.on)>=0&&age(x.on)<=30).length;
 // Title and independent lawyer review cannot be waived by a generic N/A.
 const legal=reviewKeys.filter(k=>k==="Title chain and seller authority"||k==="Independent legal review").every(k=>r.reviews.some(x=>x.key===k&&x.state==="Reviewed externally"&&age(x.on)>=0&&age(x.on)<=30));
 const costs=quoteCurrent&&r.quote?r.quote.duty+r.quote.registration+r.quote.legal+r.quote.tax+r.quote.other:null;
 const asset=l.assets.find(a=>a.id===r.assetId),debt=l.assets.find(a=>a.id===r.mortgageId);
 return {gate,quoteCurrent,issues,reviewed,costs,readyForProfessionalReview:gate.allowed&&quoteCurrent&&reviewed===reviewKeys.length&&legal&&issues===0,recordedValue:asset?.valuePaise??null,valuedOn:asset?.valuedOn??null,linkedDebt:debt?.valuePaise??null,linkedEquity:asset&&debt?asset.valuePaise-debt.valuePaise:null,staleValue:!!asset&&(age(asset.valuedOn)>30||!!debt&&age(debt.valuedOn)>30)};
}
export type Offer={rate:number;months:number;fees:number};
export function comparePropertyOffers(principal:number,offers:Offer[]){
 int(principal,1);if(offers.length!==2)throw Error("Enter two offers");
 return offers.map(o=>{int(o.fees);const loan=loanScenario(principal,o.rate,o.months),stress=loanScenario(principal,int(o.rate,0,3800)+200,o.months);return {emi:loan.emi,stressEmi:stress.emi,interest:loan.interest,total:loan.total+o.fees,fees:o.fees,months:loan.months};});
}
export function propertyFunding(l:Ledger,r:PropertyCase,down:number,offer:Offer,maintenance:number,now=day()){
 int(down,0,r.price);int(maintenance);int(offer.fees);int(offer.rate,0,3800);int(offer.months,1,480);
 const review=propertyReview(l,r,now),plan=integratedPlan(l,now),principal=r.price-down;
 const emi=principal?loanScenario(principal,offer.rate,offer.months).emi:0,stress=principal?loanScenario(principal,offer.rate+200,offer.months).emi:0;
 const upfront=review.costs===null?null:down+review.costs+(principal?offer.fees:0);
 return {upfront,emi,stress,monthlyCost:emi+maintenance,stressMonthly:stress+maintenance,cashGap:upfront===null||plan.cashBoundary===null?null:Math.max(0,upfront-plan.cashBoundary),monthlyGap:plan.monthly===null?null:Math.max(0,stress+maintenance-plan.monthly)};
}
export function propertyExit(x:{purchase:number;acquisition:number;improvements:number;sale:number;saleFees:number;taxAllowance:number|null;mortgage:number;annualRent:number;vacancyBps:number;annualMaintenance:number;annualOtherCosts:number;annualDebtPayments:number}){
 for(const key of ["purchase","acquisition","improvements","sale","saleFees","mortgage","annualRent","annualMaintenance","annualOtherCosts","annualDebtPayments"] as const)int(x[key]);
 int(x.purchase,1);int(x.vacancyBps,0,10000);if(x.taxAllowance!==null)int(x.taxAllowance);
 const vacancy=Number((BigInt(x.annualRent)*BigInt(x.vacancyBps)+5000n)/10000n),operating=x.annualRent-vacancy-x.annualMaintenance-x.annualOtherCosts,basis=x.purchase+x.acquisition+x.improvements;
 return {operating,annualCashFlow:operating-x.annualDebtPayments,netYieldBps:Math.round(operating/basis*10000),economicGain:x.sale-x.saleFees-basis,netSaleCashBeforeTax:x.sale-x.saleFees-x.mortgage,netSaleCashAfterAllowance:x.taxAllowance===null?null:x.sale-x.saleFees-x.mortgage-x.taxAllowance};
}
