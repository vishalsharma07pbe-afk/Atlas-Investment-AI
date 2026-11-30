import {activeEntries,resolveMatch,validate,type Ledger} from "./ledger";
import {undoSourceMatch} from "./sourceEvidence";
export function remainingPending(l:Ledger,id:string,principal:number){
 const entries=new Map(l.entries.map(e=>[e.id,e.paise]));
 return principal-l.operations.matches.filter(m=>m.kind==="Partial transfer"&&m.leftId===id).reduce((n,m)=>n+(entries.get(m.rightId)??0),0);
}
export function validatePartialTransfers(l:Ledger,pending:Set<string>){
 const assignments=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs[0]]));
 for(const m of l.operations.matches.filter(m=>m.kind==="Partial transfer")){
  const a=assignments.get(m.leftId),b=assignments.get(m.rightId);
  if(!pending.has(m.leftId)||!a||!b||a===b)throw Error("Partial transfer requires confirmed pending debit and distinct owned wallets");
 }
}
export function linkPartialTransfer(l:Ledger,debit:string,credit:string){
 const a=activeEntries(l).find(e=>e.id===debit),b=activeEntries(l).find(e=>e.id===credit);
 if(!a||a.kind!=="Transfer out"||!b||b.kind!=="Unclassified credit"||b.paise>remainingPending(l,a.id,a.paise))throw Error("Choose an outstanding transfer and unclassified credit");
 return resolveMatch(l,{id:crypto.randomUUID(),leftId:debit,rightId:credit,kind:"Partial transfer"});
}
export function undoPartialTransfer(l:Ledger,id:string){
 const match=l.operations.matches.find(m=>m.id===id&&m.kind==="Partial transfer");
 if(!match)throw Error("Unknown partial link");
 if(match.origin==="Approved source evidence")return undoSourceMatch(l,id);
 return validate({...l,operations:{...l.operations,matches:l.operations.matches.filter(m=>m.id!==id)}});
}
