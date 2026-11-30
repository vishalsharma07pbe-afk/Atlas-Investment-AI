// Local dispute history is a non-posting annotation of actual recorded activity.
import {activeEntries,day,validate,type Ledger,type Entry} from "./ledger";
import type {Match} from "./operations";
export type DisputeEvent={id:string;entryId:string;date:string;action:"Open"|"Close reviewed"|"Close reversed"};
const uuid=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][a-f0-9]{3}-[0-9a-f]{12}$/.test(v);
const validDate=(v:unknown):v is string=>typeof v==="string"&&/^20\d\d-\d\d-\d\d$/.test(v)&&Number.isFinite(Date.parse(v+"T00:00:00Z"))&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v&&v<=day();
export function disputable(e:Entry){return !e.kind.startsWith("Opening");}
function fullReversal(entry:Entry,date:string,entries:Map<string,Entry>,matches:Match[]){
 const receipts=matches.filter(m=>m.leftId===entry.id&&(m.kind==="Refund"||m.kind==="Transfer reversal")).map(m=>entries.get(m.rightId)).filter((e):e is Entry=>!!e&&e.date<=date);
 return receipts.reduce((n,e)=>n+e.paise,0)===entry.paise;
}
export function readDisputeEvents(raw:unknown,entries:Entry[],voided:Set<string>,matches:Match[]):DisputeEvent[]{
 if(!Array.isArray(raw)||raw.length>10000)throw Error("Dispute history limit");
 const byId=new Map(entries.map(e=>[e.id,e])),seen=new Set<string>(),latest=new Map<string,DisputeEvent>();
 const rows=raw.map(v=>{
  if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="action,date,entryId,id")throw Error("Unexpected dispute fields");
  const r=v as Record<string,unknown>;
  if(!uuid(r.id)||seen.has(r.id)||!uuid(r.entryId)||!validDate(r.date)||r.action!=="Open"&&r.action!=="Close reviewed"&&r.action!=="Close reversed")throw Error("Invalid dispute event");
  const e=byId.get(r.entryId),prior=latest.get(r.entryId);
  if(!e||!disputable(e)||r.date<e.date||prior&&r.date<prior.date||(r.action==="Open")===(prior?.action==="Open"))throw Error("Invalid dispute transition");
  const event:DisputeEvent={id:r.id,entryId:r.entryId,date:r.date,action:r.action};latest.set(r.entryId,event);seen.add(r.id);return event;
 });
 for(const r of latest.values()){
  if(r.action==="Open"&&voided.has(r.entryId))throw Error("Close dispute before removing original payment");
  if(r.action==="Close reversed"&&!fullReversal(byId.get(r.entryId)!,r.date,byId,matches))throw Error("Reopen dispute before undoing linked full reversal");
 }
 return rows;
}
export function disputeOverview(l:Ledger,now=day()){
 const active=new Map(activeEntries(l).map(e=>[e.id,e])),originals=new Map(l.entries.map(e=>[e.id,e])),states=new Map<string,{event:DisputeEvent;openedOn:string;revision:number}>();
 for(const event of l.operations.disputeEvents??[]){
  if(event.date>now)continue;
  const prior=states.get(event.entryId);states.set(event.entryId,{event,openedOn:event.action==="Open"?event.date:prior!.openedOn,revision:(prior?.revision??0)+1});
 }
 return [...states.values()].map(s=>{
  const e=active.get(s.event.entryId)??originals.get(s.event.entryId)!;
  return {...s,entry:e,open:s.event.action==="Open",canCloseReversed:fullReversal(e,now,originals,l.operations.matches)};
 }).sort((a,b)=>Number(b.open)-Number(a.open)||b.event.date.localeCompare(a.event.date));
}
export function openDisputes(l:Ledger,now=day()){return disputeOverview(l,now).filter(s=>s.open);}
export function updateDispute(l:Ledger,entryId:string,action:DisputeEvent["action"]){
 if(action==="Open"&&!activeEntries(l).some(e=>e.id===entryId&&disputable(e)))throw Error("Choose active payment");
 return validate({...l,operations:{...l.operations,disputeEvents:[...(l.operations.disputeEvents??[]),{id:crypto.randomUUID(),entryId,date:day(),action}]}});
}
