// Anonymous local unit inventory. Never creates an additional asset valuation.
import {activeEntries,day,validate,type Ledger} from "./ledger";
export const positionKinds=["Equity","Fund","Bond","Metal","Other"] as const;
export type Position={id:string;assetId:string;kind:typeof positionKinds[number]};
export type UnitMovement={id:string;positionId:string;activityId:string;unitsMicros:number};
export type OpeningLot={id:string;positionId:string;acquiredOn:string;unitsMicros:number;costPaise:number};
export type UnitAdjustment={id:string;positionId:string;effectiveOn:string;numerator:number;denominator:number};
export type InvestmentCashLink={id:string;positionId:string;entryId:string;kind:"Distribution"|"Charge"};
export type LotBook={positions:Position[];movements:UnitMovement[];openingLots?:OpeningLot[];adjustments?:UnitAdjustment[];cashLinks?:InvestmentCashLink[]};
const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const id=(v:unknown):v is string=>typeof v==="string"&&uuid.test(v);
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected lot fields");return v as Record<string,unknown>;}
export function readLotBook(raw:unknown):LotBook{
 const has=(k:string)=>!!raw&&typeof raw==="object"&&Object.prototype.hasOwnProperty.call(raw,k);
 const b=exact(raw,["positions","movements",...(has("openingLots")?["openingLots"]:[]),...(has("adjustments")?["adjustments"]:[]),...(has("cashLinks")?["cashLinks"]:[])]);
 if(!Array.isArray(b.positions)||b.positions.length>1000||!Array.isArray(b.movements)||b.movements.length>5000)throw Error("Inventory limit");
 const seen=new Set<string>(),activities=new Set<string>();
 const positions=b.positions.map(v=>{const p=exact(v,["id","assetId","kind"]);if(!id(p.id)||seen.has(p.id)||!id(p.assetId)||!positionKinds.includes(p.kind as Position["kind"]))throw Error("Invalid anonymous position");seen.add(p.id);return {id:p.id,assetId:p.assetId,kind:p.kind as Position["kind"]};});
 const movements=b.movements.map(v=>{const m=exact(v,["id","positionId","activityId","unitsMicros"]);if(!id(m.id)||seen.has(m.id)||!id(m.positionId)||!id(m.activityId)||activities.has(m.activityId)||typeof m.unitsMicros!=="number"||!Number.isSafeInteger(m.unitsMicros)||m.unitsMicros<1||m.unitsMicros>1000000000000)throw Error("Invalid inventory movement");seen.add(m.id);activities.add(m.activityId);return {id:m.id,positionId:m.positionId,activityId:m.activityId,unitsMicros:m.unitsMicros};});
 const date=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v&&v<=day();
 const num=(v:unknown,min:number,max:number):v is number=>typeof v==="number"&&Number.isSafeInteger(v)&&v>=min&&v<=max;
 const positionIds=new Set(positions.map(p=>p.id));
 const openingLots=has("openingLots")?(()=>{if(!Array.isArray(b.openingLots)||b.openingLots.length>5000)throw Error("Opening lot limit");return b.openingLots.map(v=>{const x=exact(v,["id","positionId","acquiredOn","unitsMicros","costPaise"]);if(!id(x.id)||seen.has(x.id)||!id(x.positionId)||!positionIds.has(x.positionId)||!date(x.acquiredOn)||!num(x.unitsMicros,1,1000000000000)||!num(x.costPaise,0,100000000000))throw Error("Invalid opening lot");seen.add(x.id);return {id:x.id,positionId:x.positionId,acquiredOn:x.acquiredOn,unitsMicros:x.unitsMicros,costPaise:x.costPaise};});})():undefined;
 const adjustments=has("adjustments")?(()=>{if(!Array.isArray(b.adjustments)||b.adjustments.length>1000)throw Error("Adjustment limit");const dates=new Set<string>();return b.adjustments.map(v=>{const x=exact(v,["id","positionId","effectiveOn","numerator","denominator"]);if(!id(x.id)||seen.has(x.id)||!id(x.positionId)||!positionIds.has(x.positionId)||!date(x.effectiveOn)||!num(x.numerator,1,1000)||!num(x.denominator,1,1000)||x.numerator===x.denominator||dates.has(x.positionId+"/"+x.effectiveOn))throw Error("Invalid unit adjustment");seen.add(x.id);dates.add(x.positionId+"/"+x.effectiveOn);return {id:x.id,positionId:x.positionId,effectiveOn:x.effectiveOn,numerator:x.numerator,denominator:x.denominator};});})():undefined;
 const cashLinks=has("cashLinks")?(()=>{
  if(!Array.isArray(b.cashLinks)||b.cashLinks.length>5000)throw Error("Investment cash-link limit");
  const entries=new Set<string>();
  return b.cashLinks.map(v=>{const x=exact(v,["id","positionId","entryId","kind"]);
   if(!id(x.id)||seen.has(x.id)||!id(x.positionId)||!positionIds.has(x.positionId)||!id(x.entryId)||entries.has(x.entryId)||x.kind!=="Distribution"&&x.kind!=="Charge")throw Error("Invalid cash link");
   seen.add(x.id);entries.add(x.entryId);return {id:x.id,positionId:x.positionId,entryId:x.entryId,kind:x.kind as InvestmentCashLink["kind"]};
  });
 })():undefined;
 return {positions,movements,...(openingLots?{openingLots}:{}),...(adjustments?{adjustments}:{}),...(cashLinks?{cashLinks}:{})};
}
export function inventory(l:Ledger,book=l.operations.lotBook??{positions:[],movements:[]},allowMissingBasis=false){
 const assets=new Map(l.assets.map(a=>[a.id,a])),positions=new Map(book.positions.map(p=>[p.id,p])),activities=new Map((l.operations.capitalActivities??[]).filter(a=>a.reversedOn===null).map(a=>[a.id,a])),entries=new Map(l.entries.map(e=>[e.id,e]));
 const rows=book.positions.map(p=>{
 if(!assets.has(p.assetId)||assets.get(p.assetId)?.kind==="Other debt"||assets.get(p.assetId)?.personalDebt)throw Error("Inventory requires recorded asset");
 return {...p,lots:[] as {activityId:string;date:string;unitsMicros:number;costPaise:number}[],sales:[] as {activityId:string;date:string;unitsMicros:number;costPaise:number;proceeds:number;gain:number}[]};
 });
 const byId=new Map(rows.map(r=>[r.id,r]));
 const ordered=book.movements.map((m,i)=>{
 const a=activities.get(m.activityId),p=positions.get(m.positionId),e=a?entries.get(a.entryId):null;
 if(!a||!p||!e||a.assetId!==p.assetId||!["Investment contribution","Investment redemption"].includes(a.kind))throw Error("Inventory activity does not match position");
 return {m,a,e,i};
 }).sort((a,b)=>a.e.date.localeCompare(b.e.date)||a.i-b.i);
 // Opening lots are confirmed pre-ledger inventory, never new cash flows.
 const firstDate=new Map<string,string>();
 for(const {m,e} of ordered)if(!firstDate.has(m.positionId))firstDate.set(m.positionId,e.date);
 const adjustments=[...(book.adjustments??[])].sort((a,b)=>a.effectiveOn.localeCompare(b.effectiveOn));
 for(const o of [...(book.openingLots??[])].sort((a,b)=>a.acquiredOn.localeCompare(b.acquiredOn))){
 const row=byId.get(o.positionId);if(!row||firstDate.has(o.positionId)&&o.acquiredOn>=firstDate.get(o.positionId)!)throw Error("Opening acquisition must precede linked activity");
 // Opening lots are entered in original acquisition units, not today's adjusted quantity.
 row.lots.push({activityId:o.id,date:o.acquiredOn,unitsMicros:o.unitsMicros,costPaise:o.costPaise});
 }
 const processed=new Set<string>();
 function applyAdjustments(until:string){
 for(const x of adjustments){if(processed.has(x.id)||x.effectiveOn>until)continue;
 const row=byId.get(x.positionId);if(!row||ordered.some(r=>r.m.positionId===x.positionId&&r.e.date===x.effectiveOn)||row.lots.some(lot=>lot.date===x.effectiveOn))throw Error("Resolve same-day activity before adjusting units");
 const lots=row.lots.filter(lot=>lot.unitsMicros>0&&lot.date<x.effectiveOn);
 if(!lots.length)throw Error("No units on adjustment date");
 for(const lot of lots){const n=BigInt(lot.unitsMicros)*BigInt(x.numerator),d=BigInt(x.denominator);if(n%d!==0n||n/d>1000000000000n)throw Error("Fractional entitlements require separate reconciliation");lot.unitsMicros=Number(n/d);}
 processed.add(x.id);
 }
 }
 for(const {m,a,e} of ordered){
 applyAdjustments(e.date);
 const row=byId.get(m.positionId)!;
 if(a.kind==="Investment contribution"){row.lots.push({activityId:a.id,date:e.date,unitsMicros:m.unitsMicros,costPaise:e.paise});continue;}
 let units=m.unitsMicros,basis=0;
 for(const lot of row.lots){
 if(!units)break;
 if(lot.date>e.date)continue;
 const used=Math.min(units,lot.unitsMicros);if(!used)continue;
 const cost=used===lot.unitsMicros?lot.costPaise:Number(BigInt(lot.costPaise)*BigInt(used)/BigInt(lot.unitsMicros));
 lot.unitsMicros-=used;lot.costPaise-=cost;units-=used;basis+=cost;
 }
 if(units)throw Error("Redemption exceeds recorded units");
 if(!allowMissingBasis&&a.principalPaise!==basis||allowMissingBasis&&a.principalPaise!==null&&a.principalPaise!==basis)throw Error("Recorded basis conflicts with inventory FIFO");
 row.sales.push({activityId:a.id,date:e.date,unitsMicros:m.unitsMicros,costPaise:basis,proceeds:e.paise,gain:e.paise-basis});
 }
 applyAdjustments(day());
 const active=new Map(activeEntries(l).map(e=>[e.id,e]));
 const cash=new Map<string,{entryId:string;date:string;kind:InvestmentCashLink["kind"];paise:number}[]>();
 for(const link of book.cashLinks??[]){
  const e=active.get(link.entryId);
  if(!e||e.capitalActivity||e.expenseSplit||l.operations.matches.some(m=>(m.leftId===e.id||m.rightId===e.id)&&!["Different payments","Separate movements","Rejected source match","Rejected card duplicate"].includes(m.kind))||l.operations.settlements?.some(s=>s.entryId===e.id)||l.operations.creditBook?.allocations.some(a=>a.chargeId===e.id||a.paymentId===e.id))throw Error("Resolve other financial links before attributing investment cash");
  if(link.kind==="Distribution"?e.kind!=="Income"||!["Dividend income","Interest income"].includes(e.incomeCategory??""):e.kind!=="Expense"||e.category!=="Financial fees")throw Error("Investment cash link requires separately posted dividend, interest or fee");
  const list=cash.get(link.positionId)??[];list.push({entryId:e.id,date:e.date,kind:link.kind,paise:e.paise});cash.set(link.positionId,list);
 }
 return rows.map(r=>{const linkedCash=cash.get(r.id)??[],distributions=linkedCash.filter(x=>x.kind==="Distribution").reduce((n,x)=>n+x.paise,0),charges=linkedCash.filter(x=>x.kind==="Charge").reduce((n,x)=>n+x.paise,0),knownGain=r.sales.reduce((n,x)=>n+x.gain,0);
 return {...r,linkedCash,distributions,charges,recordedCashResult:knownGain+distributions-charges,lots:r.lots.filter(x=>x.unitsMicros>0),remainingUnits:r.lots.reduce((n,x)=>n+x.unitsMicros,0),remainingCost:r.lots.reduce((n,x)=>n+x.costPaise,0),knownGain};});
}
export function addPosition(l:Ledger,assetId:string,kind:Position["kind"]){
 const b=l.operations.lotBook??{positions:[],movements:[]};
 return validate({...l,operations:{...l.operations,lotBook:{...b,positions:[...b.positions,{id:crypto.randomUUID(),assetId,kind}]}}});
}
export function linkUnits(l:Ledger,positionId:string,activityId:string,unitsMicros:number){
 const b=l.operations.lotBook??{positions:[],movements:[]},book=readLotBook({...b,movements:[...b.movements,{id:crypto.randomUUID(),positionId,activityId,unitsMicros}]});
 const view=inventory(l,book,true),sale=view.flatMap(r=>r.sales).find(r=>r.activityId===activityId);
 const capitalActivities=l.operations.capitalActivities?.map(a=>sale&&a.id===activityId?{...a,principalPaise:sale.costPaise}:a)??[];
 return validate({...l,operations:{...l.operations,lotBook:book,capitalActivities}});
}
export function undoUnits(l:Ledger,movementId:string){
 const b=l.operations.lotBook,m=b?.movements.find(x=>x.id===movementId);if(!b||!m)throw Error("Unknown inventory movement");
 // A removed purchase cannot invalidate later recorded sales. Keep any
 // previously confirmed realized basis rather than silently rewriting it.
 return validate({...l,operations:{...l.operations,lotBook:{...b,movements:b.movements.filter(x=>x.id!==movementId)}}});
}

export function addOpeningLot(l:Ledger,input:Omit<OpeningLot,"id">){
 const b=l.operations.lotBook;if(!b)throw Error("Create a position first");
 return validate({...l,operations:{...l.operations,lotBook:{...b,openingLots:[...(b.openingLots??[]),{id:crypto.randomUUID(),...input}]}}});
}
export function addUnitAdjustment(l:Ledger,input:Omit<UnitAdjustment,"id">){
 const b=l.operations.lotBook;if(!b)throw Error("Create a position first");
 return validate({...l,operations:{...l.operations,lotBook:{...b,adjustments:[...(b.adjustments??[]),{id:crypto.randomUUID(),...input}]}}});
}
export function undoInventoryRecord(l:Ledger,id:string){
 const b=l.operations.lotBook;if(!b||!b.openingLots?.some(x=>x.id===id)&&!b.adjustments?.some(x=>x.id===id))throw Error("Unknown record");
 return validate({...l,operations:{...l.operations,lotBook:{...b,...(b.openingLots?{openingLots:b.openingLots.filter(x=>x.id!==id)}:{}),...(b.adjustments?{adjustments:b.adjustments.filter(x=>x.id!==id)}:{})}}});
}

export function linkInvestmentCash(l:Ledger,input:Omit<InvestmentCashLink,"id">){
 const b=l.operations.lotBook;if(!b)throw Error("Create a position first");
 return validate({...l,operations:{...l.operations,lotBook:{...b,cashLinks:[...(b.cashLinks??[]),{id:crypto.randomUUID(),...input}]}}});
}
export function undoInvestmentCash(l:Ledger,id:string){
 const b=l.operations.lotBook;if(!b?.cashLinks?.some(x=>x.id===id))throw Error("Unknown investment cash attribution");
 return validate({...l,operations:{...l.operations,lotBook:{...b,cashLinks:b.cashLinks.filter(x=>x.id!==id)}}});
}
