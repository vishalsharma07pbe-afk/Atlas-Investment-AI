import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate,summarize} from "./ledger";
import {linkCapitalActivity,undoCapitalActivity} from "./capitalActivities";
import {addPosition,linkUnits,inventory,undoUnits,linkInvestmentCash,undoInvestmentCash} from "./investmentLots";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0"),asset=id(10);
const row=(n:number,kind:string,paise:number,date:string)=>({id:id(n),kind,paise,date,method:"Bank",category:"Review"});
it("derives FIFO basis with exact partial lot conservation and no extra wealth asset",()=>{
 let l=addEntries(emptyLedger(),[row(1,"Investment",10001,"2025-01-01"),row(2,"Investment",20000,"2025-02-01"),row(3,"Unclassified credit",12000,"2025-03-01"),row(4,"Unclassified credit",21000,"2025-04-01")]);
 l=validate({...l,assets:[{id:asset,kind:"Existing stocks & funds (total)",valuePaise:50000,valuedOn:"2025-04-02",maturityOn:null}]});
 for(let i=1;i<=4;i++)l=linkCapitalActivity(l,{entryId:id(i),assetId:asset,kind:i<=2?"Investment contribution":"Investment redemption",principalPaise:i===1?10001:i===2?20000:null,interestPaise:0,feePaise:0,observedValue:null});
 const acts=l.operations.capitalActivities!;l=addPosition(l,asset,"Equity");const p=l.operations.lotBook!.positions[0].id;
 l=linkUnits(l,p,acts[0].id,3000000);l=linkUnits(l,p,acts[1].id,2000000);
 l=linkUnits(l,p,acts[2].id,1000000);expect(inventory(l)[0].remainingCost).toBe(26668);
 l=linkUnits(l,p,acts[3].id,4000000);expect(inventory(l)[0]).toMatchObject({remainingUnits:0,remainingCost:0,knownGain:2999});
 expect(l.assets).toHaveLength(1);expect(l.assets[0].valuePaise).toBe(50000);expect(summarize(l,"2025-03").realizedResult).toBe(8667);
 expect(()=>undoUnits(l,l.operations.lotBook!.movements[0].id)).toThrow();
 expect(()=>undoCapitalActivity(l,acts[0].id)).toThrow();
 expect(validate(l)).toEqual(l);
});
it("attributes separate dividend and fee cash flows without creating ledger postings",()=>{
 let l=addEntries(emptyLedger(),[{...row(1,"Income",20000,"2025-01-01"),incomeCategory:"Dividend income"},{...row(2,"Expense",5000,"2025-01-02"),category:"Financial fees"}]);
 l=validate({...l,assets:[{id:asset,kind:"Other asset",valuePaise:100000,valuedOn:"2025-01-02",maturityOn:null}]});l=addPosition(l,asset,"Equity");const positionId=l.operations.lotBook!.positions[0].id;
 const before=summarize(l,"2025-01");l=linkInvestmentCash(l,{positionId,entryId:id(1),kind:"Distribution"});l=linkInvestmentCash(l,{positionId,entryId:id(2),kind:"Charge"});
 expect(inventory(l)[0]).toMatchObject({distributions:20000,charges:5000,recordedCashResult:15000});expect(summarize(l,"2025-01")).toEqual(before);
 expect(()=>linkInvestmentCash(l,{positionId,entryId:id(1),kind:"Distribution"})).toThrow();
 l=undoInvestmentCash(l,l.operations.lotBook!.cashLinks![0].id);expect(inventory(l)[0].recordedCashResult).toBe(-5000);
});
