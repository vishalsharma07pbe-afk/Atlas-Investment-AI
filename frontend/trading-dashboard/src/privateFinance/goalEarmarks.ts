import {activeEntries,day,validate,type Ledger} from "./ledger";
import {walletCoverage} from "./walletCoverage";
import {liquidAvailability} from "./wallets";
import type {Goal} from "./planning";
export type GoalContribution={id:string;goalId:string;entryId:string;paise:number;allocatedOn?:string};
const uuid=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[a-f0-9]{12}$/.test(v);
export function readGoalContributions(raw:unknown):GoalContribution[]{
 if(!Array.isArray(raw)||raw.length>5000)throw Error("Goal allocation limit");
 const seen=new Set<string>();
 return raw.map(v=>{const dated=!!v&&typeof v==="object"&&Object.prototype.hasOwnProperty.call(v,"allocatedOn");if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!==(dated?"allocatedOn,entryId,goalId,id,paise":"entryId,goalId,id,paise"))throw Error("Invalid goal contribution");
 const r=v as Record<string,unknown>;
 if(!uuid(r.id)||seen.has(r.id)||!uuid(r.goalId)||!uuid(r.entryId)||typeof r.paise!=="number"||!Number.isSafeInteger(r.paise)||r.paise<=0||r.paise>100000000000)throw Error("Invalid allocation");
 if(dated&&(typeof r.allocatedOn!=="string"||!/^20\d\d-\d\d-\d\d$/.test(r.allocatedOn)||!Number.isFinite(Date.parse(r.allocatedOn+"T00:00:00Z"))||new Date(r.allocatedOn+"T00:00:00Z").toISOString().slice(0,10)!==r.allocatedOn||r.allocatedOn>day()))throw Error("Invalid allocation date");
 seen.add(r.id);return {id:r.id,goalId:r.goalId,entryId:r.entryId,paise:r.paise,...(dated?{allocatedOn:r.allocatedOn as string}:{})};});
}
export function validateGoalContributions(l:Ledger){
 const goals=new Map(l.goals.map(g=>[g.id,g])),entries=new Map(activeEntries(l).map(e=>[e.id,e])),totals=new Map<string,number>(),allocated=new Map<string,number>();
 for(const r of l.operations.goalContributions??[]){
 const g=goals.get(r.goalId),e=entries.get(r.entryId);
 if(!g||!e||e.kind!=="Income"||r.allocatedOn&&r.allocatedOn<e.date)throw Error("Undo goal allocation before changing its source");
 const n=(totals.get(e.id)??0)+r.paise,v=(allocated.get(g.id)??0)+r.paise;
 if(n>e.paise||v>g.savedPaise)throw Error("Goal contributions exceed recorded source or goal savings");
 totals.set(e.id,n);allocated.set(g.id,v);
 }
}
export function allocateGoalCash(l:Ledger,goalId:string,entryId:string,paise:number,now=day()){
 if(!Number.isSafeInteger(paise)||paise<=0||!walletCoverage(l,now,false).checked)throw Error("Reconcile liquid balances before earmarking");
 const liquid=liquidAvailability(l,now).available;
 const earmarked=l.goals.reduce((n,g)=>n+g.savedPaise,0),g=l.goals.find(g=>g.id===goalId),e=activeEntries(l).find(e=>e.id===entryId);
 if(!g||!e||e.date>now||e.kind!=="Income"||paise>liquid-earmarked)throw Error("Insufficient unallocated recorded cash");
 return validate({...l,goals:l.goals.map(g=>g.id===goalId?{...g,savedPaise:g.savedPaise+paise}:g),operations:{...l.operations,goalContributions:[...(l.operations.goalContributions??[]),{id:crypto.randomUUID(),goalId,entryId,paise,allocatedOn:now}]}});
}
export function undoGoalCash(l:Ledger,id:string){
 const r=l.operations.goalContributions?.find(r=>r.id===id);if(!r)throw Error("Unknown allocation");
 return validate({...l,goals:l.goals.map(g=>g.id===r.goalId?{...g,savedPaise:g.savedPaise-r.paise}:g),operations:{...l.operations,goalContributions:l.operations.goalContributions!.filter(x=>x.id!==id)}});
}
export function goalMonthlyFunding(l:Ledger,g:Goal,month:string){
 const dates=new Map(l.entries.map(e=>[e.id,e.date]));
 return (l.operations.goalContributions??[]).filter(r=>r.goalId===g.id&&dates.get(r.entryId)?.startsWith(month+"-")).reduce((n,r)=>n+r.paise,0);
}

export function goalFundingBudgets(l:Ledger,now:string){
 const month=now.slice(0,7),entries=new Map(l.entries.map(e=>[e.id,e.date]));
 return l.goals.flatMap(g=>{
 const b=g.fundingBudget;if(!b||b.startsOn>now||g.targetOn.slice(0,7)<month)return [];
 const records=(l.operations.goalContributions??[]).filter(r=>r.goalId===g.id);
 const funded=records.filter(r=>r.allocatedOn?.startsWith(month+"-")&&r.allocatedOn<=now).reduce((n,r)=>n+r.paise,0);
 const undated=records.filter(r=>!r.allocatedOn&&entries.get(r.entryId)!<=now).reduce((n,r)=>n+r.paise,0);
 return [{id:g.id,kind:g.kind,month,target:b.monthlyPaise,funded,undated,remaining:Math.max(0,b.monthlyPaise-funded)}];
 });
}
