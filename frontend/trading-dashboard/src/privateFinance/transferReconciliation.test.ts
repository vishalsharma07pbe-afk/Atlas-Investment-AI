import {describe,it,expect} from "vitest";
import {activeEntries,addEntries,correct,emptyLedger,importSanitized,postings,resolveMatch,summarize,validate,type Entry} from "./ledger";
import {transferCandidates} from "./operations";
import {walletBalances,walletTransfer} from "./wallets";
const date="2025-01-10",month="2025-01";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const row=(n:number,kind:Entry["kind"],method:Entry["method"]="UPI",paise=100000):Entry=>({id:id(n),date,kind,method,paise,category:"Review"});
const match=(kind:"Self transfer"|"Separate movements"="Self transfer",rightId=id(2))=>({id:id(8),leftId:id(1),rightId,kind});
describe("private transfer reconciliation",()=>{
 it("suggests but never assumes ownership; preserves source records, balances and replay",()=>{
  const rows=[row(1,"Expense"),row(2,"Income","Bank")];
  const envelope={schema_version:1,currency:"INR",entries:rows};
  const original=importSanitized(emptyLedger(),envelope);
  expect(transferCandidates(original)).toHaveLength(1);
  expect(summarize(original,month)).toMatchObject({income:100000,expenses:100000});
  const l=resolveMatch(original,match());
  expect(l.entries).toEqual(original.entries);expect(l.captures).toEqual(original.captures);
  expect(activeEntries(l).map(e=>e.kind)).toEqual(["Transfer out","Transfer in"]);
  expect(activeEntries(l).every(e=>postings(e).reduce((s,[,p])=>s+p,0)===0)).toBe(true);
  expect(summarize(l,month)).toMatchObject({income:0,expenses:0,balances:{online:0,cash:0,card:0}});
  expect(transferCandidates(l)).toHaveLength(0);
  expect(importSanitized(l,envelope)).toEqual(l);
  expect(validate(l)).toEqual(l);
  expect(()=>correct(l,{id:id(9),entryId:id(1),date,action:"Void",category:null})).toThrow();
  const undo=validate({...l,operations:{...l.operations,matches:[]}});
  expect(summarize(undo,month)).toMatchObject({income:100000,expenses:100000});
 });
 it("does not classify separate movements and rejects duplicate links and mismatches",()=>{
  const base=addEntries(emptyLedger(),[row(1,"Expense"),row(2,"Income"),row(3,"Income"),row(4,"Income","Bank",99999)]);
  const separate=resolveMatch(base,match("Separate movements"));
  expect(transferCandidates(separate).map(([,b])=>b.id)).toEqual([id(3)]);
  expect(summarize(separate,month).income).toBe(299999);
  expect(()=>resolveMatch(base,match("Self transfer",id(4)))).toThrow();
  const l=resolveMatch(base,match());
  expect(()=>resolveMatch(l,{...match("Self transfer",id(3)),id:id(9)})).toThrow();
  expect(()=>addEntries(emptyLedger(),[row(1,"Transfer out")])).toThrow();
  const card=addEntries(emptyLedger(),[row(1,"Expense","Credit card"),row(2,"Income")]);
  expect(transferCandidates(card)).toHaveLength(0);
 });
 it("moves funds between anonymous cash and online wallets without changing income or expense",()=>{
  const e=emptyLedger(),l=validate({...e,walletState:{...e.walletState,wallets:[{id:id(10),account:"online"},{id:id(11),account:"cash"}]}});
  const moved=walletTransfer(l,id(10),id(11),100000,date,id(12));
  expect(walletBalances(moved,date).wallets.map(w=>w.paise)).toEqual([-100000,100000]);
  expect(summarize(moved,month)).toMatchObject({income:0,expenses:0,cashFlow:0});
  const back=walletTransfer(moved,id(11),id(10),100000,date,id(13));
  expect(walletBalances(back,date).wallets.map(w=>w.paise)).toEqual([0,0]);
 });
});
