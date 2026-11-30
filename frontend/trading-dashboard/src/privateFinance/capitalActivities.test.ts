import {it,expect} from "vitest";
import {activeEntries,addEntries,emptyLedger,postings,summarize,validate} from "./ledger";
import {linkCapitalActivity,undoCapitalActivity} from "./capitalActivities";
import {wealth} from "./planning";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const row=(n:number,kind:string,paise:number,date="2025-02-01")=>({id:id(n),kind,paise,date,method:"Bank",category:"Review"});
function base(){let l=addEntries(emptyLedger(),[row(1,"Opening online",100000,"2025-01-01")].map(r=>({...r,method:"Cash"})));return validate({...l,assets:[{id:id(10),kind:"Other debt",valuePaise:50000,valuedOn:"2025-01-01",maturityOn:null},{id:id(11),kind:"Other asset",valuePaise:20000,valuedOn:"2025-01-01",maturityOn:null}]});}
it("links a loan payment to principal, interest and fee without double counting debt or spending",()=>{
 const l=addEntries(base(),[row(2,"Debt payment",12000)]);
 const next=linkCapitalActivity(l,{entryId:id(2),assetId:id(10),kind:"Loan repayment",principalPaise:10000,interestPaise:1500,feePaise:500,observedValue:40000});
 const s=summarize(next,"2025-02");
 expect(s).toMatchObject({debt:10000,expenses:2000,loanInterest:1500,loanFees:500,surplus:-12000,balances:{online:88000}});
 expect(wealth(next.assets,s.balances).recordedNet).toBe(68000);
 expect(next.entries).toEqual(l.entries);expect(validate(next)).toEqual(next);
 expect(activeEntries(next).every(e=>postings(e).reduce((n,[,p])=>n+p,0)===0)).toBe(true);
 expect(()=>linkCapitalActivity(l,{entryId:id(2),assetId:id(10),kind:"Loan repayment",principalPaise:10000,interestPaise:1500,feePaise:500,observedValue:39000})).toThrow();
 const undone=undoCapitalActivity(next,next.operations.capitalActivities![0].id);
 expect(undone.assets).toEqual(l.assets);expect(summarize(undone,"2025-02").debt).toBe(12000);
});
it("recognizes borrowed principal and redemption proceeds without creating salary or spending",()=>{
 let l=addEntries(base(),[row(2,"Unclassified credit",10000),row(3,"Unclassified credit",25000,"2025-02-02")]);
 l=linkCapitalActivity(l,{entryId:id(2),assetId:id(10),kind:"Loan disbursement",principalPaise:10000,interestPaise:0,feePaise:0,observedValue:60000});
 l=linkCapitalActivity(l,{entryId:id(3),assetId:id(11),kind:"Investment redemption",principalPaise:20000,interestPaise:0,feePaise:0,observedValue:0});
 const s=summarize(l,"2025-02");
 expect(s).toMatchObject({borrowed:10000,redeemed:25000,realizedResult:5000,income:0,expenses:0,unclassifiedCount:0,balances:{online:135000}});
 expect(wealth(l.assets,s.balances).recordedNet).toBe(75000);
 expect(activeEntries(l).every(e=>postings(e).reduce((n,[,p])=>n+p,0)===0)).toBe(true);
 expect(()=>validate({...l,assets:l.assets.filter(a=>a.id!==id(11))})).toThrow();
});
it("keeps unknown redemption basis unknown and never rewrites a newer asset valuation",()=>{
 let l=addEntries(base(),[row(2,"Unclassified credit",10000)]);
 l=validate({...l,assets:l.assets.map(a=>a.id===id(11)?{...a,valuedOn:"2025-02-02",valuePaise:10000}:a)});
 const input={entryId:id(2),assetId:id(11),kind:"Investment redemption" as const,principalPaise:null,interestPaise:0,feePaise:0,observedValue:null};
 expect(()=>linkCapitalActivity(l,{...input,observedValue:0})).toThrow();
 const next=linkCapitalActivity(l,input);
 expect(next.assets).toEqual(l.assets);expect(summarize(next,"2025-02")).toMatchObject({redeemed:10000,realizedResult:0,unknownRedemptionBasis:1});
});