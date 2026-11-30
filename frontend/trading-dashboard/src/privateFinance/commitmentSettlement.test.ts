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

it("keeps future recurring payments visible even while an earlier occurrence is overdue",()=>{
 let l=emptyLedger();
 l=validate({...l,operations:{...l.operations,commitments:[{id:id(10),kind:"Rent",paise:10000,nextOn:"2025-01-31",repeat:"Monthly"},{id:id(11),kind:"Other bill",paise:1000,nextOn:"2025-01-01",repeat:"Once"}]}});
 const f=forecast(l,"2025-02-28",32);
 expect(f.rows.map(r=>r.date)).toEqual(["2025-02-28","2025-03-31"]);
 expect(f.outflow).toBe(20000);
 expect(f.overdue).toHaveLength(2);
});
it("uses conservative same-day payment ordering and requires individual wallet coverage",()=>{
 let l=addEntries(emptyLedger(),[{id:id(20),date:"2025-02-01",kind:"Opening online",method:"Cash",paise:5000,category:"Review"}]);
 l=validate({...l,walletState:{...l.walletState,wallets:[{id:id(21),account:"online"}]},operations:{...l.operations,checks:[{id:id(22),wallet:"Cash",date:"2025-02-01",paise:0},{id:id(23),wallet:"Online",date:"2025-02-01",paise:5000}],commitments:[{id:id(24),kind:"Salary",paise:10000,nextOn:"2025-02-01",repeat:"Once"},{id:id(25),kind:"Rent",paise:8000,nextOn:"2025-02-01",repeat:"Once"}]}});
 const f=forecast(l,"2025-02-01",30);
 expect(f).toMatchObject({start:5000,projected:7000,minimum:-3000,confirmed:false});
});
