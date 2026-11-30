import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate,summarize} from "./ledger";
import {allocateGoalCash,undoGoalCash} from "./goalEarmarks";
import {walletCoverage} from "./walletCoverage";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("requires individual checks and conserves goal funding without a new posting",()=>{
 const now="2025-04-01";
 let l=addEntries(emptyLedger(),[{id:id(1),date:now,kind:"Income",method:"Bank",paise:10000,category:"Review"}]);
 l=validate({...l,goals:[{id:id(2),kind:"Car",targetPaise:20000,savedPaise:0,targetOn:"2025-12-01",priority:1}],operations:{...l.operations,checks:[{id:id(3),wallet:"Cash",date:now,paise:0},{id:id(4),wallet:"Online",date:now,paise:10000}]},walletState:{...l.walletState,wallets:[{id:id(5),account:"online"}],assignments:[{entryId:id(1),legs:[id(5)]}]}});
 expect(walletCoverage(l,now,false).checked).toBe(false);expect(()=>allocateGoalCash(l,id(2),id(1),5000,now)).toThrow();
 l=validate({...l,walletState:{...l.walletState,checks:[{walletId:id(5),date:now,paise:10000}]}});
 expect(walletCoverage(l,now,false).checked).toBe(true);
 const funded=allocateGoalCash(l,id(2),id(1),6000,now);expect(funded.goals[0].savedPaise).toBe(6000);
 expect(summarize(funded,"2025-04")).toEqual(summarize(l,"2025-04"));
 expect(()=>allocateGoalCash(funded,id(2),id(1),5000,now)).toThrow();
 expect(undoGoalCash(funded,funded.operations.goalContributions![0].id).goals[0].savedPaise).toBe(0);
});