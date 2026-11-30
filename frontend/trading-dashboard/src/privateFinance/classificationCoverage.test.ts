import {it,expect} from "vitest";
import {addEntries,emptyLedger,entry,postings,summarize,validate,categories,methods} from "./ledger";
import {budgetScopes} from "./budgetPlans";
import {walletSourceLabel} from "./wallets";
import {transferCandidates} from "./operations";
import {validateReviewStamps} from "./notifications";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),date="2025-01-01";
it("supports additional closed expense categories and methods across budgets and notifications",()=>{
 expect(budgetScopes.filter(s=>s!=="All spending")).toEqual(categories.filter(c=>c!=="Review"));
 for(const c of categories.filter(c=>c!=="Review")){
  expect(()=>validateReviewStamps([{key:"budget:2025-01:"+c,revision:"2:100"}])).not.toThrow();
 }
 for(const method of methods){
  const e=entry({id:id(1),date,paise:100,kind:"Expense",category:"Insurance",method});
  expect(postings(e).reduce((n,[,p])=>n+p,0)).toBe(0);
 }
 const l=addEntries(emptyLedger(),[{id:id(1),date,paise:100,kind:"Expense",category:"Insurance",method:"Credit card UPI"},{id:id(2),date,paise:100,kind:"Income",category:"Review",method:"Bank"}]);
 expect(summarize(l,"2025-01")).toMatchObject({expenses:100,spending:{Insurance:100},balances:{card:-100,online:100}});
 expect(transferCandidates(l)).toHaveLength(0);
 expect(()=>entry({id:id(3),date,paise:100,kind:"Income",category:"Review",method:"Credit card UPI"})).toThrow();
});
it("keeps legacy wallets valid and accepts only compatible typed anonymous funding sources",()=>{
 const l=emptyLedger(),wallets=[{id:id(1),account:"online"},{id:id(2),account:"online",sourceType:"Digital wallet"},{id:id(3),account:"card",sourceType:"Credit card"}];
 const next=validate({...l,walletState:{...l.walletState,wallets}});
 expect(next.walletState.wallets.map(walletSourceLabel)).toEqual(["Unspecified online","Digital wallet","Credit card"]);
 expect(()=>validate({...l,walletState:{...l.walletState,wallets:[{id:id(1),account:"cash",sourceType:"Credit card"}]}})).toThrow();
 expect(()=>validate({...l,walletState:{...l.walletState,wallets:[{id:id(1),account:"online",sourceType:"Bank account",accountNumber:"private"}]}})).toThrow();
});
