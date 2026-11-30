// Anonymous local unit inventory. Never creates an additional asset valuation.
import {validate,type Ledger} from "./ledger";
export const positionKinds=["Equity","Fund","Bond","Metal","Other"] as const;
export type Position={id:string;assetId:string;kind:typeof positionKinds[number]};
export type UnitMovement={id:string;positionId:string;activityId:string;unitsMicros:number};
export type LotBook={positions:Position[];movements:UnitMovement[]};
const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const id=(v:unknown):v is string=>typeof v==="string"&&uuid.test(v);
function exact(v:unknown,keys:string[]):Record<string,unknown>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==[...keys].sort().join(","))throw Error("Unexpected lot fields");return v as Record<string,unknown>;}
export function readLotBook(raw:unknown):LotBook{
 const b=exact(raw,["positions","movements"]);
 if(!Array.isArray(b.positions)||b.positions.length>1000||!Array.isArray(b.movements)||b.movements.length>5000)throw Error("Inventory limit");
 const seen=new Set<string>(),activities=new Set<string>();
 const positions=b.positions.map(v=>{const p=exact(v,["id","assetId","kind"]);if(!id(p.id)||seen.has(p.id)||!id(p.assetId)||!positionKinds.includes(p.kind as Position["kind"]))throw Error("Invalid anonymous position");seen.add(p.id);return {id:p.id,assetId:p.assetId,kind:p.kind as Position["kind"]};});
 const movements=b.movements.map(v=>{const m=exact(v,["id","positionId","activityId","unitsMicros"]);if(!id(m.id)||seen.has(m.id)||!id(m.positionId)||!id(m.activityId)||activities.has(m.activityId)||typeof m.unitsMicros!=="number"||!Number.isSafeInteger(m.unitsMicros)||m.unitsMicros<1||m.unitsMicros>1000000000000)throw Error("Invalid inventory movement");seen.add(m.id);activities.add(m.activityId);return {id:m.id,positionId:m.positionId,activityId:m.activityId,unitsMicros:m.unitsMicros};});
 return {positions,movements};
}
export function inventory(l:Ledger,book=l.operations.lotBook??{positions:[],movements:[]},allowMissingBasis=false){
 const assets=new Map(l.assets.map(a=>[a.id,a])),positions=new Map(book.positions.map(p=>[p.id,p])),activities=new Map((l.operations.capitalActivities??[]).filter(a=>a.reversedOn===null).map(a=>[a.id,a])),entries=new Map(l.entries.map(e=>[e.id,e]));
 const rows=book.positions.map(p=>{
 if(!assets.has(p.assetId)||assets.get(p.assetId)?.kind==="Other debt")throw Error("Inventory requires recorded asset");
 return {...p,lots:[] as {activityId:string;date:string;unitsMicros:number;costPaise:number}[],sales:[] as {activityId:string;date:string;unitsMicros:number;costPaise:number;proceeds:number;gain:number}[]};
 });
 const byId=new Map(rows.map(r=>[r.id,r]));
 const ordered=book.movements.map((m,i)=>{
 const a=activities.get(m.activityId),p=positions.get(m.positionId),e=a?entries.get(a.entryId):null;
 if(!a||!p||!e||a.assetId!==p.assetId||!["Investment contribution","Investment redemption"].includes(a.kind))throw Error("Inventory activity does not match position");
 return {m,a,e,i};
 }).sort((a,b)=>a.e.date.localeCompare(b.e.date)||a.i-b.i);
 for(const {m,a,e} of ordered){
 const row=byId.get(m.positionId)!;
 if(a.kind==="Investment contribution"){row.lots.push({activityId:a.id,date:e.date,unitsMicros:m.unitsMicros,costPaise:e.paise});continue;}
 let units=m.unitsMicros,basis=0;
 for(const lot of row.lots){
 if(!units)break;
 const used=Math.min(units,lot.unitsMicros);if(!used)continue;
 const cost=used===lot.unitsMicros?lot.costPaise:Number(BigInt(lot.costPaise)*BigInt(used)/BigInt(lot.unitsMicros));
 lot.unitsMicros-=used;lot.costPaise-=cost;units-=used;basis+=cost;
 }
 if(units)throw Error("Redemption exceeds recorded units");
 if(!allowMissingBasis&&a.principalPaise!==basis||allowMissingBasis&&a.principalPaise!==null&&a.principalPaise!==basis)throw Error("Recorded basis conflicts with inventory FIFO");
 row.sales.push({activityId:a.id,date:e.date,unitsMicros:m.unitsMicros,costPaise:basis,proceeds:e.paise,gain:e.paise-basis});
 }
 return rows.map(r=>({...r,lots:r.lots.filter(x=>x.unitsMicros>0),remainingUnits:r.lots.reduce((n,x)=>n+x.unitsMicros,0),remainingCost:r.lots.reduce((n,x)=>n+x.costPaise,0),knownGain:r.sales.reduce((n,x)=>n+x.gain,0)}));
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
