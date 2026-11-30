import {activeEntries,day,validate,type Ledger} from "./ledger";
import {walletCoverage} from "./walletCoverage";
import {walletBalances} from "./wallets";
import type {Goal} from "./planning";
export type GoalContribution={id:string;goalId:string;entryId:string;paise:number};
const uuid=(v:unknown):v is string=>typeof v==="string"&&/^[a-f0-9]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[a-f0-9]{12}$/.test(v);
export function readGoalContributions(raw:unknown):GoalContribution[]{
 if(!Array.isArray(raw)||raw.length>5000)throw Error("Goal allocation limit");
 const seen=new Set<string>();
 return raw.map(v=>{if(!v||typeof v!=="object"||Array.isArray(v)||Object.keys(v).sort().join(",")!=="entryId,goalId,id,paise")throw Error("Invalid goal contribution");
 const r=v as Record<string,unknown>;
 if(!uuid(r.id)||seen.has(r.id)||!uuid(r.goalId)||!uuid(r.entryId)||typeof r.paise!=="number"||!Number.isSafeInteger(r.paise)||r.paise<=0||r.paise>100000000000)throw Error("Invalid allocation");
 seen.add(r.id);return {id:r.id,goalId:r.goalId,entryId:r.entryId,paise:r.paise};});
}
export function validateGoalContributions(l:Ledger){
 const goals=new Map(l.goals.map(g=>[g.id,g])),entries=new Map(activeEntries(l).map(e=>[e.id,e])),totals=new Map<string,number>(),allocated=new Map<string,number>();
 for(const r of l.operations.goalContributions??[]){
 const g=goals.get(r.goalId),e=entries.get(r.entryId);
 if(!g||!e||e.kind!=="Income")throw Error("Undo goal allocation before changing its source");
 const n=(totals.get(e.id)??0)+r.paise,v=(allocated.get(g.id)??0)+r.paise;
 if(n>e.paise||v>g.savedPaise)throw Error("Goal contributions exceed recorded source or goal savings");
 totals.set(e.id,n);allocated.set(g.id,v);
 }
}
export function allocateGoalCash(l:Ledger,goalId:string,entryId:string,paise:number,now=day()){
 if(!Number.isSafeInteger(paise)||paise<=0||!walletCoverage(l,now,false).checked)throw Error("Reconcile liquid balances before earmarking");
 const b=walletBalances(l,now),liquid=b.wallets.filter(w=>w.account!=="card").reduce((n,w)=>n+w.paise,0)+b.unassigned.cash+b.unassigned.online;
 const earmarked=l.goals.reduce((n,g)=>n+g.savedPaise,0),g=l.goals.find(g=>g.id===goalId),e=activeEntries(l).find(e=>e.id===entryId);
 if(!g||!e||e.date>now||e.kind!=="Income"||paise>liquid-earmarked)throw Error("Insufficient unallocated recorded cash");
 return validate({...l,goals:l.goals.map(g=>g.id===goalId?{...g,savedPaise:g.savedPaise+paise}:g),operations:{...l.operations,goalContributions:[...(l.operations.goalContributions??[]),{id:crypto.randomUUID(),goalId,entryId,paise}]}});
}
export function undoGoalCash(l:Ledger,id:string){
 const r=l.operations.goalContributions?.find(r=>r.id===id);if(!r)throw Error("Unknown allocation");
 return validate({...l,goals:l.goals.map(g=>g.id===r.goalId?{...g,savedPaise:g.savedPaise-r.paise}:g),operations:{...l.operations,goalContributions:l.operations.goalContributions!.filter(x=>x.id!==id)}});
}
export function goalMonthlyFunding(l:Ledger,g:Goal,month:string){
 const dates=new Map(l.entries.map(e=>[e.id,e.date]));
 return (l.operations.goalContributions??[]).filter(r=>r.goalId===g.id&&dates.get(r.entryId)?.startsWith(month+"-")).reduce((n,r)=>n+r.paise,0);
}
