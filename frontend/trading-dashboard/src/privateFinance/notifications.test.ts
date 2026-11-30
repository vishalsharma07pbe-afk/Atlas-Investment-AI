import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate,correct,resolveMatch,summarize} from "./ledger";
import {localAlerts,unreadAlerts,acknowledgeAlerts,validateReviewStamps} from "./notifications";
import {recordSharedExpense,removeSharedExpense} from "./sharedExpenses";
import {financialHealth} from "./financialHealth";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("deduplicates acknowledgements without resolving accounting issues",()=>{
 const now="2025-04-01",row={id:id(1),date:now,kind:"Expense",method:"Cash",category:"Review",paise:10000};
 const l=addEntries(emptyLedger(),[row]),key="category:"+id(1);
 expect(unreadAlerts(l,now).some(a=>a.key===key)).toBe(true);
 const next=validate({...l,notificationReviews:acknowledgeAlerts(l,now,[key])});
 expect(unreadAlerts(next,now).some(a=>a.key===key)).toBe(false);
 expect(localAlerts(next,now).some(a=>a.key===key)).toBe(true);
 const cleared=correct(next,{id:id(2),entryId:id(1),date:now,action:"Category",category:"Food"});
 expect(localAlerts(cleared,now).some(a=>a.key===key)).toBe(false);
 expect(()=>validateReviewStamps([{key,revision:"1",name:"private"}])).toThrow();
});
it("new material severity and due date revive the same notification",()=>{
 const now="2025-04-01",l=validate({...emptyLedger(),assets:[{id:id(1),kind:"Fixed deposit",valuePaise:100000,valuedOn:"2025-01-01",maturityOn:"2025-04-02"}]});
 const key="calendar:asset/"+id(1),next=validate({...l,notificationReviews:acknowledgeAlerts(l,now,[key])});
 expect(unreadAlerts(next,now).some(a=>a.key===key)).toBe(false);
 expect(unreadAlerts(next,"2025-04-02").some(a=>a.key===key)).toBe(true);
});

it("surfaces due reimbursements, revives alerts on partial settlement and never posts expected cash",()=>{
 const now="2025-04-03",original=addEntries(emptyLedger(),[{id:id(1),date:"2025-04-01",kind:"Expense",method:"Bank",category:"Food",paise:10000},{id:id(2),date:"2025-04-02",kind:"Income",method:"Bank",category:"Review",paise:3000}]);
 let l=recordSharedExpense(original,id(1),6000,now);
 const key="shared:"+l.operations.sharedExpenses![0].id;
 expect(summarize(l,"2025-04")).toEqual(summarize(original,"2025-04"));
 expect(localAlerts(l,"2025-04-02").some(a=>a.key===key)).toBe(false);
 expect(unreadAlerts(l,now).some(a=>a.key===key)).toBe(true);
 l=validate({...l,notificationReviews:acknowledgeAlerts(l,now,[key])});
 expect(unreadAlerts(l,now).some(a=>a.key===key)).toBe(false);
 expect(unreadAlerts(l,"2025-04-04").some(a=>a.key===key)).toBe(true);
 l=resolveMatch(l,{id:id(3),leftId:id(1),rightId:id(2),kind:"Reimbursement"});
 expect(unreadAlerts(l,now).some(a=>a.key===key)).toBe(true);
 expect(financialHealth(l,now).actions.some(a=>a.code==="shared")).toBe(true);
 expect(localAlerts(removeSharedExpense(l,l.operations.sharedExpenses![0].id),now).some(a=>a.key===key)).toBe(false);
});
