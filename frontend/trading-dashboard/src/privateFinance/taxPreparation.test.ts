import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate} from "./ledger";
import {taxPeriods} from "./knowledge";
import {blankTaxFacts,taxReceiptReview,taxReview,validateTaxFacts,taxEvidenceReview} from "./taxPreparation";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("separates FY receipts from tax facts and preserves only allowed fields",()=>{
 const l=addEntries(emptyLedger(),["2025-03-31","2025-04-01","2026-03-31","2026-04-01"].map((date,i)=>({id:id(i+1),date,kind:"Income",method:"Bank",category:"Review",paise:100000})));
 expect(taxReceiptReview(l,taxPeriods[0])).toMatchObject({recorded:200000,count:2});
 const facts={...blankTaxFacts(taxPeriods[0]),resident:true,confirmed:true,receiptsConfirmed:true,expectedReceipts:200000,salary:127500000};
 expect(taxReview(l,facts,"2026-11-30")).toMatchObject({receiptDifference:0,estimate:{modern:{tax:0}}});
 expect(validate({...l,taxFacts:[facts]}).taxFacts).toEqual([facts]);
 expect(()=>validateTaxFacts([{...facts,pan:"forbidden"}])).toThrow();
 expect(()=>validateTaxFacts([facts,facts])).toThrow();
});
it("withholds unsupported and incomplete periods without using receipts as taxable income",()=>{
 const f={...blankTaxFacts(taxPeriods[0]),resident:true,confirmed:true,specialIncome:true};
 expect(taxReview(emptyLedger(),f,"2026-11-30").estimate).toBeNull();
 expect(taxReview(emptyLedger(),{...f,specialIncome:false,period:taxPeriods[1]},"2026-11-30").estimate).toBeNull();
 expect(taxReview(emptyLedger(),{...f,specialIncome:false,confirmed:false},"2026-11-30").estimate).toBeNull();
});

it("withholds ordinary-only estimate on unresolved annual evidence and mismatched receipts",()=>{
 const f={...blankTaxFacts(taxPeriods[0]),resident:true,confirmed:true,receiptsConfirmed:true,expectedReceipts:10000};
 const l=addEntries(emptyLedger(),[{id:id(10),date:"2025-05-01",kind:"Unclassified credit",method:"Bank",category:"Review",paise:10000}]);
 expect(taxEvidenceReview(l,taxPeriods[0]).unclassified).toBe(1);expect(taxReview(l,f,"2026-11-30").estimate).toBeNull();expect(taxReview(emptyLedger(),f,"2026-11-30").estimate).toBeNull();
});
