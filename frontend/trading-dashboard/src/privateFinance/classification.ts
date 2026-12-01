// Closed, privacy-safe taxonomy. No merchant names, arbitrary labels, or AI guess.
import {activeEntries,correct,day,validate,type Category,type Ledger,type Method,type Entry} from "./ledger";
export const subcategories={
 Food:["Restaurants","Food delivery","Snacks","Beverages","Other food"],
 Groceries:["Staples","Produce","Dairy","Household supplies","Other groceries"],
 Home:["Rent","Maintenance","Repairs","Furnishings","Other home"],
 Travel:["Flights","Hotels","Holidays","Intercity travel","Other travel"],
 Shopping:["Clothing","Electronics","Footwear","Accessories","Household goods","Other shopping"],
 Health:["Consultations","Medicines","Diagnostics","Hospitalization","Dental","Other health"],
 Education:["Courses","Books","Examinations","Tuition","Other education"],
 Bills:["Electricity","Water","Cooking gas","Internet","Mobile","Other bills"],
 Other:["Miscellaneous"],Transport:["Fuel","Taxi","Public transit","Parking","Tolls","Vehicle service","Other transport"],
 Fitness:["Gym","Supplements","Sports","Wellness","Other fitness"],
 Entertainment:["Movies","Events","Gaming","Hobbies","Other entertainment"],
 Subscriptions:["Streaming","Software","AI services","Cloud storage","Other subscriptions"],
 Insurance:["Health premium","Life premium","Motor premium","Property premium","Other premium"],
 "Financial fees":["Bank charges","Transfer charges","Brokerage","Interest","Penalties","Other fees"],
 Taxes:["Income tax","Property tax","Government fees","Other taxes"],
 Gifts:["Celebrations","Personal gifts","Other gifts"],Donations:["Charity","Other donations"],
 "Personal care":["Grooming","Hygiene","Cosmetics","Other personal care"],
 "Family support":["Dependants","Childcare","Elder care","Other family support"],
 Professional:["Work travel","Equipment","Professional services","Other professional"],
 Pets:["Food","Veterinary care","Accessories","Other pets"],
 Utilities:["Electricity","Water","Gas","Connectivity","Other utilities"]
} as const satisfies Record<Exclude<Category,"Review">,readonly string[]>;
export const necessities=["Unknown","Essential","Discretionary","Optional"] as const;
export const frequencies=["Unknown","Recurring","Occasional","One-time"] as const;
export const variabilities=["Unknown","Fixed","Variable"] as const;
export const purposes=["Unknown","Personal","Family","Professional"] as const;
export const reimbursementStates=["Unknown","Reimbursable","Non-reimbursable"] as const;
export const privateTags=["Custom group 1","Custom group 2","Custom group 3","Custom group 4","Custom group 5","Custom group 6","Custom group 7","Custom group 8"] as const;
export type PrivateTag=typeof privateTags[number];
export type ExpenseDetail={tags?:PrivateTag[];category:Exclude<Category,"Review">;subcategory:string|null;necessity:typeof necessities[number];frequency:typeof frequencies[number];variability:typeof variabilities[number];purpose:typeof purposes[number];reimbursement:typeof reimbursementStates[number]};
export type DetailRevision={id:string;entryId:string;date:string;detail:ExpenseDetail|null};
export type SourceRule={id:string;sourceAlias:string;signer:string|null;method:Method;paise:number;category:Exclude<Category,"Review">};
const UUID=/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const id=(v:unknown):v is string=>typeof v==="string"&&UUID.test(v);
function exact(v:unknown,keys:string[]):Record<string,unknown>{
 if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected classification fields");
 return v as Record<string,unknown>;
}
function member<T extends string>(v:unknown,list:readonly T[]):v is T{return typeof v==="string"&&list.includes(v as T);}
export function isExpenseCategory(v:unknown):v is Exclude<Category,"Review">{return typeof v==="string"&&Object.prototype.hasOwnProperty.call(subcategories,v);}
function dated(v:unknown):v is string{return typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v&&v<=day();}
export function validateExpenseDetail(v:unknown):ExpenseDetail{
 const hasTags=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"tags");
 const d=exact(v,["category","subcategory","necessity","frequency","variability","purpose","reimbursement",...(hasTags?["tags"]:[])]);
 const tags=d.tags;
 if(hasTags&&(!Array.isArray(tags)||tags.length>4||!tags.every(t=>member(t,privateTags))||new Set(tags).size!==tags.length))throw Error("Use only numbered anonymous custom groups");
 if(!isExpenseCategory(d.category)||d.subcategory!==null&&!member(d.subcategory,subcategories[d.category] as readonly string[])||!member(d.necessity,necessities)||!member(d.frequency,frequencies)||!member(d.variability,variabilities)||!member(d.purpose,purposes)||!member(d.reimbursement,reimbursementStates))throw Error("Invalid expense details");
 return {category:d.category,subcategory:d.subcategory as string|null,necessity:d.necessity,frequency:d.frequency,variability:d.variability,purpose:d.purpose,reimbursement:d.reimbursement,...(hasTags?{tags:tags as PrivateTag[]}: {})};
}
export function emptyExpenseDetail(category:Exclude<Category,"Review">):ExpenseDetail{return {category,subcategory:null,necessity:"Unknown",frequency:"Unknown",variability:"Unknown",purpose:"Unknown",reimbursement:"Unknown"};}
export function validateDetailRevisions(raw:unknown,entries:Entry[]):DetailRevision[]{
 if(!Array.isArray(raw)||raw.length>10000)throw Error("Classification history limit");
 const byId=new Map(entries.map(e=>[e.id,e])),seen=new Set<string>();
 return raw.map(v=>{const r=exact(v,["id","entryId","date","detail"]);if(!id(r.id)||seen.has(r.id)||!id(r.entryId)||!dated(r.date))throw Error("Invalid detail revision");
 const target=byId.get(r.entryId);if(!target||!["Expense","Unclassified debit"].includes(target.kind)||r.date<target.date)throw Error("Invalid detail target");seen.add(r.id);
 return {id:r.id,entryId:r.entryId,date:r.date,detail:r.detail===null?null:validateExpenseDetail(r.detail)};});
}
export function validateSourceRules(raw:unknown,methods:readonly Method[]):SourceRule[]{
 if(!Array.isArray(raw)||raw.length>1000)throw Error("Source rule limit");
 const seen=new Set<string>(),keys=new Set<string>();
 return raw.map(v=>{const r=exact(v,["id","sourceAlias","signer","method","paise","category"]);
 if(!id(r.id)||seen.has(r.id)||!id(r.sourceAlias)||r.signer!==null&&(typeof r.signer!=="string"||!/^[a-f0-9]{64}$/.test(r.signer))||!member(r.method,methods)||typeof r.paise!=="number"||!Number.isSafeInteger(r.paise)||r.paise<=0||r.paise>100000000000||!isExpenseCategory(r.category))throw Error("Invalid source rule");
 const key=[r.sourceAlias,r.signer,r.method,r.paise].join("/");if(keys.has(key))throw Error("Conflicting source rule");seen.add(r.id);keys.add(key);
 return {id:r.id,sourceAlias:r.sourceAlias,signer:r.signer as string|null,method:r.method,paise:r.paise,category:r.category};});
}
export function expenseDetails(l:Ledger){
 const active=new Map(activeEntries(l).filter(e=>e.kind==="Expense"&&!e.expenseSplit).map(e=>[e.id,e]));
 const details=new Map<string,ExpenseDetail>();
 for(const r of l.operations.details??[]){if(r.detail)details.set(r.entryId,r.detail);else details.delete(r.entryId);}
 for(const [id,d] of details)if(active.get(id)?.category!==d.category)details.delete(id);
 return details;
}
export function setExpenseDetail(l:Ledger,entryId:string,detail:ExpenseDetail|null):Ledger{
 const e=activeEntries(l).find(e=>e.id===entryId&&e.kind==="Expense"&&!e.expenseSplit);
 if(!e||detail&&detail.category!==e.category)throw Error("Classify the expense first");
 return validate({...l,operations:{...l.operations,details:[...(l.operations.details??[]),{id:crypto.randomUUID(),entryId,date:day(),detail}]}});
}
// No default guesses. Totals reflect only explicitly classified current expenses;
// refunds, transfer fees, splits and unclassified expenses remain outside this
// behavioral analysis until separately allocated.
export function expenseBehavior(l:Ledger,month:string){
 const details=expenseDetails(l),totals={essential:0,discretionary:0,optional:0,unknown:0,recurring:0,reimbursable:0};
 for(const e of activeEntries(l).filter(e=>e.kind==="Expense"&&e.date.startsWith(month+"-"))){
  const d=details.get(e.id);
  if(d?.necessity==="Essential")totals.essential+=e.paise;else if(d?.necessity==="Discretionary")totals.discretionary+=e.paise;else if(d?.necessity==="Optional")totals.optional+=e.paise;else totals.unknown+=e.paise;
  if(d?.frequency==="Recurring")totals.recurring+=e.paise;if(d?.reimbursement==="Reimbursable")totals.reimbursable+=e.paise;
 }
 return totals;
}
export function applySourceRules(l:Ledger,newIds:Set<string>):Ledger{
 const rules=l.operations.sourceRules??[];if(!rules.length||!newIds.size)return l;
 const approved=new Map((l.walletState.sourceBindings??[]).map(b=>[b.sourceAlias,b]));
 const assignments=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs]));
 const captures=new Map(l.captures.map(c=>[c.event.id,c]));
 const rows=activeEntries(l),blocked=new Set<string>();
 const key=(source:string,signer:string|null,method:Method,paise:number)=>[source,signer,method,paise].join("/");
 const byPattern=new Map(rules.map(r=>[key(r.sourceAlias,r.signer,r.method,r.paise),r]));
 for(const e of rows){
  const c=captures.get(e.id),source=c?.evidence?.sourceAlias;if(!source||e.kind!=="Expense"||e.category==="Review"||e.expenseSplit)continue;
  const k=key(source,c?.signer??null,e.method,e.paise),r=byPattern.get(k);
  if(r&&r.category!==e.category)blocked.add(k);
 }
 let next=l;
 for(const e of rows){
  if(!newIds.has(e.id)||e.kind!=="Expense"||e.category!=="Review"||e.expenseSplit)continue;
  const c=captures.get(e.id),source=c?.evidence?.sourceAlias,binding=source?approved.get(source):null,wallet=binding?.walletId;
  if(!binding||binding.signer===undefined||binding.signer!==(c?.signer??null))continue;
  if(!source||!wallet||assignments.get(e.id)?.[0]!==wallet||c?.evidence?.transferAlias||l.operations.matches.some(m=>m.leftId===e.id||m.rightId===e.id))continue;
  const same=l.captures.filter(c=>c.evidence?.sourceAlias===source);
  if(same.some(x=>(x.signer??null)!==(c?.signer??null)))continue;
  if(c?.signer&&(c.confidence!=="Reported"||c.status!=="Confirmed"))continue;
  const k=key(source,c?.signer??null,e.method,e.paise),rule=byPattern.get(k);
  if(rule&&!blocked.has(k))next=correct(next,{id:crypto.randomUUID(),entryId:e.id,date:day(),action:"Category",category:rule.category});
 }
 return next;
}
