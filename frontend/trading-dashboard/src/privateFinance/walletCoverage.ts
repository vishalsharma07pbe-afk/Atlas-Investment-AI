import {activeEntries,type Ledger} from "./ledger";
import {walletBalances,walletLegs,liquidAvailability} from "./wallets";
import {latestChecks} from "./operations";
// Legacy pooled records retain their prior check semantics. Once individual
// wallets exist, a pooled check alone is not sufficient to prove allocation.
export function walletCoverage(l:Ledger,now:string,includeCredit=true){
 const checks=latestChecks(l,now).filter(c=>includeCredit||c.wallet!=="Card debt");
 const pooled=checks.every(c=>c.date===now&&c.difference===0);
 const relevant=l.walletState.wallets.filter(w=>includeCredit||w.account!=="card");
 const balances=walletBalances(l,now),assign=new Map(l.walletState.assignments.map(a=>[a.entryId,a.legs]));
 const hasUnallocated=activeEntries(l).some(e=>e.date<=now&&walletLegs(e).some(([a],i)=>(includeCredit||a!=="card")&&relevant.some(w=>w.account===a)&&!assign.get(e.id)?.[i]));
 const individual=relevant.map(w=>{const check=l.walletState.checks.find(c=>c.walletId===w.id&&c.date===now),balance=balances.wallets.find(x=>x.id===w.id)?.paise??0;return {id:w.id,matched:!!check&&check.paise===(w.account==="card"?-balance:balance)};});
 const liquidity=liquidAvailability(l,now);
 return {checked:pooled&&!hasUnallocated&&!liquidity.stale&&!liquidity.inconsistent&&individual.every(w=>w.matched),pooled,unallocated:hasUnallocated,individual};
}
