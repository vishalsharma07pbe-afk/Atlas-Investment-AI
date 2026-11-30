import {it,expect} from "vitest";
import {addEntries,emptyLedger,validate,summarize,postings,importSanitized} from "./ledger";
import {walletOpening,walletTransfer,walletBalances,walletReview,walletCheckHistory,assignWallet} from "./wallets";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const date="2025-04-01";
function setup(){const l=emptyLedger();return validate({...l,walletState:{...l.walletState,wallets:[{id:id(1),account:"online"},{id:id(2),account:"online"},{id:id(3),account:"card"}]}});}
it("allocates distinct openings and transfers without changing pooled wealth",()=>{
 let l=walletOpening(setup(),id(1),100000,date,id(4));l=walletOpening(l,id(2),50000,date,id(5));
 const next=walletTransfer(l,id(1),id(2),25000,date,id(6));
 expect(walletBalances(next,date).wallets.map(w=>w.paise)).toEqual([75000,75000,0]);
 expect(summarize(next,"2025-04").balances).toEqual(summarize(l,"2025-04").balances);
 expect(summarize(next,"2025-04").expenses).toBe(0);
 expect(postings(next.entries[2]).reduce((n,p)=>n+p[1],0)).toBe(0);
 expect(()=>walletTransfer(l,id(1),id(3),1000,date,id(7))).toThrow();
 expect(()=>walletOpening(l,id(1),50000,date,id(7))).toThrow();
 expect(()=>importSanitized(l,{schema_version:1,currency:"INR",entries:[next.entries[2]]})).toThrow();
});
it("routes new activity only and keeps old pooled activity visible until explicit allocation",()=>{
 let l=addEntries(setup(),[{id:id(4),date,kind:"Opening online",method:"Cash",paise:100000,category:"Review"}]);
 expect(walletBalances(l,date).unassigned.online).toBe(100000);
 expect(()=>walletOpening(l,id(2),1000,date,id(5))).toThrow();
 l=assignWallet(l,id(4),[id(1)]);
 l=validate({...l,walletState:{...l.walletState,routes:[{method:"UPI",account:"online",walletId:id(2)}]}});
 l=addEntries(l,[{id:id(5),date,kind:"Expense",method:"UPI",paise:10000,category:"Food"}]);
 expect(walletBalances(l,date).wallets.map(w=>w.paise)).toEqual([100000,-10000,0]);
 expect(()=>assignWallet(l,id(5),[id(3)])).toThrow();
 expect(()=>validate({...l,walletState:{...l.walletState,wallets:[{...l.walletState.wallets[0],name:"private"}]}})).toThrow();
 l=validate({...l,walletState:{...l.walletState,checks:[{walletId:id(1),date,paise:100000}]}});
 expect(walletReview(l)[0].difference).toBe(0);
});

it("reprojects dated wallet checks after reassignment without adding postings",()=>{
 let l=walletOpening(setup(),id(1),100000,date,id(4));
 l=walletOpening(l,id(2),50000,date,id(5));
 l=walletTransfer(l,id(1),id(2),20000,"2025-04-02",id(6));
 l=validate({...l,walletState:{...l.walletState,checks:[{walletId:id(1),date,paise:100000},{walletId:id(1),date:"2025-04-02",paise:80000}]}});
 expect(walletCheckHistory(l,id(1),"2025-04-02").map(x=>x.difference)).toEqual([0,0]);
 const debit={id:id(7),date:"2025-04-02",kind:"Expense",method:"UPI",paise:1000,category:"Food"} as const;
 l=addEntries(l,[debit]);
 l=assignWallet(l,id(7),[id(2)]);
 const next=assignWallet(l,id(7),[id(1)]);
 expect(walletCheckHistory(next,id(1),"2025-04-02").map(x=>x.difference)).toEqual([0,1000]);
 expect(summarize(next,"2025-04").balances).toEqual(summarize(l,"2025-04").balances);
});
