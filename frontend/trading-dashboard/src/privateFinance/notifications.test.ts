import {it,expect} from "vitest";
import {emptyLedger,addEntries,validate,correct} from "./ledger";
import {localAlerts,unreadAlerts,acknowledgeAlerts,validateReviewStamps} from "./notifications";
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
