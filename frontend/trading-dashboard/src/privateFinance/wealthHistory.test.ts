import {expect,it} from "vitest";
import {addEntries,day,emptyLedger,validate} from "./ledger";
import {historyWindow,recordWealth,validateHistory} from "./wealthHistory";
it("captures only observed dates, does not recreate past returns, and updates today's point once",()=>{
 const now=day(),id="00000000-0000-4000-8000-000000000001";
 const l=addEntries(emptyLedger(),[{id,date:now,kind:"Opening cash",method:"Cash",category:"Review",paise:10000}]);
 const first=recordWealth(l);expect(first.wealthHistory[0]).toMatchObject({date:now,net:10000,cash:10000});
 expect(recordWealth(first)).toBe(first);
 const next=recordWealth(addEntries(first,[{id:"00000000-0000-4000-8000-000000000002",date:now,kind:"Expense",method:"Cash",category:"Food",paise:1000}]));
 expect(next.wealthHistory).toHaveLength(1);expect(next.wealthHistory[0].net).toBe(9000);
 expect(validate(next)).toEqual(next);expect(historyWindow(next,now,30)).toEqual(next.wealthHistory);
 expect(()=>validateHistory([{...next.wealthHistory[0],net:1}])).toThrow();
 expect(()=>validateHistory([{...next.wealthHistory[0],account:"private"}])).toThrow();
 expect(recordWealth(emptyLedger()).wealthHistory).toEqual([]);
});
