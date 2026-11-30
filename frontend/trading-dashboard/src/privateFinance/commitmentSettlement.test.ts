import {it,expect} from "vitest";
import {addEntries,emptyLedger,validate,summarize} from "./ledger";
import {settleCommitment,commitmentProgress} from "./commitmentSettlement";
import {forecast,upcoming} from "./operations";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("subtracts only linked actual cash activity and preserves monthly anchor",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:"2025-02-28",kind:"Expense",method:"Bank",paise:4000,category:"Home"},{id:id(2),date:"2025-02-28",kind:"Expense",method:"Bank",paise:6000,category:"Home"}]);
 l=validate({...l,operations:{...l.operations,commitments:[{id:id(3),kind:"Rent",paise:10000,nextOn:"2025-01-31",repeat:"Monthly"}]}});
 // First occurrence is explicitly settled; overdue remains until its full amount is matched.
 l=settleCommitment(l,id(3),"2025-01-31",id(1),4000);
 expect(commitmentProgress(l,"2025-02-28")[0].remaining).toBe(6000);
 expect(forecast(l,"2025-02-28",30).overdue[0].paise).toBe(6000);
 l=settleCommitment(l,id(3),"2025-01-31",id(2),6000);
 expect(commitmentProgress(l,"2025-02-28")[0].dueOn).toBe("2025-02-28");
 expect(upcoming(l,"2025-02-28",32).map(r=>r.date)).toEqual(["2025-02-28","2025-03-31"]);
 expect(summarize(l,"2025-02").expenses).toBe(10000);
 expect(()=>settleCommitment(l,id(3),"2025-02-28",id(1),4000)).toThrow();
 expect(()=>validate({...l,operations:{...l.operations,commitments:[]}})).toThrow();
});
