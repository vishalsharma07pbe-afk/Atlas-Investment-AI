import {it,expect} from "vitest";
import {addEntries,emptyLedger,day,summarize,resolveMatch,correct,validate} from "./ledger";
import {updateDispute,openDisputes,disputeOverview} from "./disputes";
import {integratedPlan} from "./integratedPlan";
import {unreadAlerts,acknowledgeAlerts} from "./notifications";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
it("retains actual postings, blocks planning and requires linked reversal evidence",()=>{
 const l=addEntries(emptyLedger(),[{id:id(1),date:day(),kind:"Expense",method:"Cash",category:"Food",paise:5000},{id:id(2),date:day(),kind:"Refund",method:"Cash",category:"Food",paise:5000}]);
 const open=updateDispute(l,id(1),"Open");
 expect(summarize(open,day().slice(0,7))).toEqual(summarize(l,day().slice(0,7)));
 expect(openDisputes(open)).toHaveLength(1);expect(integratedPlan(open,day()).unsettled).toBe(true);
 expect(()=>updateDispute(open,id(1),"Open")).toThrow();expect(()=>updateDispute(open,id(1),"Close reversed")).toThrow();
 expect(()=>correct(open,{id:id(3),entryId:id(1),date:day(),action:"Void",category:null})).toThrow();
 const linked=resolveMatch(open,{id:id(4),leftId:id(1),rightId:id(2),kind:"Refund"});
 const closed=updateDispute(linked,id(1),"Close reversed");
 expect(openDisputes(closed)).toHaveLength(0);expect(disputeOverview(closed)[0].event.action).toBe("Close reversed");
 expect(validate(closed)).toEqual(closed);
 expect(()=>validate({...closed,operations:{...closed.operations,matches:[]}})).toThrow();
});
it("keeps acknowledgement separate from resolution and reopens notification",()=>{
 let l=addEntries(emptyLedger(),[{id:id(1),date:day(),kind:"Expense",method:"Cash",category:"Food",paise:5000}]);
 l=updateDispute(l,id(1),"Open");const key="dispute:"+id(1);
 expect(unreadAlerts(l,day()).some(a=>a.key===key)).toBe(true);
 l=validate({...l,notificationReviews:acknowledgeAlerts(l,day(),[key])});
 expect(unreadAlerts(l,day()).some(a=>a.key===key)).toBe(false);expect(openDisputes(l)).toHaveLength(1);
 l=updateDispute(updateDispute(l,id(1),"Close reviewed"),id(1),"Open");
 expect(unreadAlerts(l,day()).some(a=>a.key===key)).toBe(true);
});
