import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate,markTransferPending,summarize,pendingTransferEntries,restorePendingTransfer,activeEntries,postings} from "./ledger";
import {linkPartialTransfer,undoPartialTransfer} from "./partialTransfers";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("conserves a partial transfer across distinct owned wallets without inventing charges",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:"2025-01-01",kind:"Unclassified debit",method:"Bank",paise:10000,category:"Review"},{id:id(2),date:"2025-01-02",kind:"Unclassified credit",method:"Bank",paise:4000,category:"Review"},{id:id(3),date:"2025-01-03",kind:"Unclassified credit",method:"Bank",paise:6000,category:"Review"}]);
 l=validate({...l,walletState:{...l.walletState,wallets:[{id:id(10),account:"online"},{id:id(11),account:"online"}],assignments:[{entryId:id(1),legs:[id(10)]},{entryId:id(2),legs:[id(11)]},{entryId:id(3),legs:[id(11)]}]}});
 l=markTransferPending(l,id(1));l=linkPartialTransfer(l,id(1),id(2));
 expect(summarize(l,"2025-01")).toMatchObject({income:0,expenses:0,moneyInTransit:6000});
 expect(pendingTransferEntries(l)[0].paise).toBe(6000);expect(()=>restorePendingTransfer(l,id(1))).toThrow();
 expect(()=>linkPartialTransfer(l,id(1),id(2))).toThrow();
 l=linkPartialTransfer(l,id(1),id(3));expect(summarize(l,"2025-01")).toMatchObject({income:0,expenses:0,moneyInTransit:0,unclassifiedCount:0,balances:{online:0}});
 expect(activeEntries(l).every(e=>postings(e).reduce((n,[,p])=>n+p,0)===0)).toBe(true);
 expect(pendingTransferEntries(l)).toHaveLength(0);
 l=undoPartialTransfer(l,l.operations.matches[1].id);expect(pendingTransferEntries(l)[0].paise).toBe(6000);
 expect(validate(l)).toEqual(l);
});
