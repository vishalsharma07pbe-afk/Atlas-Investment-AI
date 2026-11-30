// Shared decision prerequisite. Never infer completeness from an empty queue.
import {activeEntries,expenseParts,summarize,type Ledger} from "./ledger";
import {openDisputes} from "./disputes";
import {candidatePairs,transferCandidates} from "./operations";
export function unresolvedFinancialReview(l:Ledger,now:string){
 const s=summarize(l,now.slice(0,7)),active=activeEntries(l);
 return {
 disputes:openDisputes(l,now).length>0,
 unclassified:s.unclassifiedCount>0,
 transit:s.moneyInTransit!==0,
 pending:l.captures.some(c=>c.status==="Pending"),
 categories:active.some(e=>expenseParts(e).some(p=>p.category==="Review")),
 possibleDuplicates:candidatePairs(l,1).length>0,
 possibleTransfers:transferCandidates(l,1).length>0,
 };
}
export function hasUnresolvedFinancialReview(l:Ledger,now:string){return Object.values(unresolvedFinancialReview(l,now)).some(Boolean);}
