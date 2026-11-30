import {it,expect} from "vitest";
import {addEntries,emptyLedger,summarize,validate} from "./ledger";
import {assignWallet,cardOverview,reconcileCardPayment,walletOpening} from "./wallets";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const bank=id(1),card=id(2),other=id(3);
const row=(n:number,kind:string,method:string,paise=10000,date="2025-01-02")=>({id:id(n),kind,method,paise,date,category:"Review"});
function base(){const l=emptyLedger();return validate({...l,walletState:{...l.walletState,wallets:[{id:bank,account:"online"},{id:card,account:"card",sourceType:"Credit card"},{id:other,account:"card",sourceType:"Credit card"}]}});}
it("settles bank debit and card credit once, with distinct card balances and statement checks",()=>{
 let l=walletOpening(base(),card,30000,"2025-01-01",id(4));l=walletOpening(l,other,50000,"2025-01-01",id(5));
 l=addEntries(l,[row(6,"Unclassified debit","Bank"),row(7,"Unclassified credit","Credit card")]);l=assignWallet(l,id(6),[bank]);
 l=validate({...l,walletState:{...l.walletState,cardTerms:[{walletId:card,limitPaise:100000,billingDay:1}],cardStatements:[{walletId:card,asOf:"2025-01-01",dueOn:"2025-01-20",balancePaise:30000,minimumPaise:5000}]}});
 const next=reconcileCardPayment(l,id(6),id(7),card);
 expect(summarize(next,"2025-01")).toMatchObject({expenses:0,income:0,unclassifiedCount:0,cardPaid:10000,balances:{online:-10000,card:-70000}});
 expect(cardOverview(next,"2025-01-10")[0]).toMatchObject({outstanding:20000,statementDifference:0,payments:10000,statementRemaining:20000,minimumRemaining:0,utilization:.2,availableCredit:80000});
 expect(cardOverview(next,"2025-01-10")[1].outstanding).toBe(50000);
 expect(validate(next)).toEqual(next);
});
it("deduplicates card credit when the bank payment already posts both legs",()=>{
 let l=addEntries(base(),[row(4,"Credit card payment","Bank"),row(5,"Unclassified credit","Credit card")]);l=assignWallet(l,id(4),[bank,card]);
 expect(()=>reconcileCardPayment(l,id(4),id(5),other)).toThrow();
 const next=reconcileCardPayment(l,id(4),id(5),card);
 expect(summarize(next,"2025-01")).toMatchObject({expenses:0,income:0,unclassifiedCount:0,cardPaid:10000,balances:{online:-10000,card:10000}});
 expect(next.entries).toEqual(l.entries);
 expect(next.corrections[0].action).toBe("Void");
 expect(cardOverview(next,"2025-01-10")[0].paise).toBe(10000);
});