import {it,expect} from "vitest";
import {emptyLedger,validate} from "./ledger";
import {startJourney,reviewJourneyStep,updateJourney,journeyStatus,journeyReminders,removeJourney} from "./journeyEngine";
import {template,templateKeys} from "./journeyCatalog";
import {financialCalendar} from "./financialInsights";
import {acknowledgeAlerts,unreadAlerts} from "./notifications";
import {sourceKeys} from "./knowledge";
const now="2026-11-30";
function start(k:"banking"|"fraud"|"property"|"tax"="banking"){const l=startJourney(emptyLedger(),k,k==="property"?"Delhi":"India — national",now,now);return {l,id:l.operations.journeyCases![0].id};}
it("covers mandatory workflow domains, preserves old checklist without inflating new progress, supports multiple cases",()=>{
 expect(templateKeys).toHaveLength(13);expect(template("inheritance").stateRequired).toBe(true);
 const legacy=validate({...emptyLedger(),journeys:[{journey:"ITR preparation",version:1,checked:["ais"]}]});
 let l=startJourney(legacy,"tax","India — national",null,now);
 expect(journeyStatus(l,l.operations.journeyCases![0],now)).toMatchObject({completed:0,legacy:["ais"]});
 l=startJourney(l,"tax","India — national",null,now);
 expect(l.operations.journeyCases).toHaveLength(2);expect(l.journeys).toEqual(legacy.journeys);
 expect(()=>startJourney(l,"property","India — national",null,now)).toThrow();
 expect(()=>validate({...l,operations:{...l.operations,journeyCases:[{...l.operations.journeyCases![0],name:"private"}]}})).toThrow();
});
it("requires external actions, refuses arbitrary N/A, gates reviews and withholds expired conclusions",()=>{
 let {l,id}=start();
 expect(()=>reviewJourneyStep(l,id,"choose","Not applicable — confirmed externally",now)).toThrow();
 expect(()=>reviewJourneyStep(l,id,"choose","Completed externally",now)).toThrow();
 for(const st of template("banking").steps)l=reviewJourneyStep(l,id,st.id,st.kind==="External action"?"Completed externally":"Reviewed",now);
 expect(journeyStatus(l,l.operations.journeyCases![0],now)).toMatchObject({completed:5,finished:false});
 l=updateJourney(l,id,{reviewOn:now,eligibility:"Confirmed externally",archived:false},false,now);
 expect(journeyStatus(l,l.operations.journeyCases![0],now).finished).toBe(true);
 expect(journeyStatus(l,l.operations.journeyCases![0],"2027-01-01").finished).toBe(false);
 const state={retrievedOn:now,hash:"a".repeat(64),records:sourceKeys.map(sourceId=>({sourceId,sha256:"b".repeat(64)})),changedSources:[]};
 const next=validate({...l,operations:{...l.operations,evidenceState:state}});
 expect(journeyStatus(next,next.operations.journeyCases![0],now).completed).toBe(0);
 expect(validate(l)).toEqual(l);
});
it("retains urgent fraud actions even when source is blocked and never counts them as verified",()=>{
 let {l,id}=start("fraud");l=validate({...l,operations:{...l.operations,evidenceState:{retrievedOn:now,hash:"a".repeat(64),records:[],changedSources:[]}}});
 expect(()=>reviewJourneyStep(l,id,"secure","Completed externally",now)).not.toThrow();
 l=reviewJourneyStep(l,id,"secure","Completed externally",now);
 expect(journeyStatus(l,l.operations.journeyCases![0],now).completed).toBe(0);
 expect(()=>reviewJourneyStep(l,id,"preserve","Reviewed",now)).toThrow();
});
it("reminds on personal dates, revives acknowledgements on material change and suppresses archived or removed cases",()=>{
 let {l,id}=start();
 expect(journeyReminders(l,now)).toHaveLength(1);expect(financialCalendar(l,now).find(x=>x.key==="journey/"+id)?.amount).toBeNull();
 const key="calendar:journey/"+id;expect(unreadAlerts(l,now).some(x=>x.key===key)).toBe(true);
 l=validate({...l,notificationReviews:acknowledgeAlerts(l,now,[key])});expect(unreadAlerts(l,now).some(x=>x.key===key)).toBe(false);
 l=reviewJourneyStep(l,id,"choose","Reviewed",now);expect(unreadAlerts(l,now).some(x=>x.key===key)).toBe(true);
 l=updateJourney(l,id,{reviewOn:now,eligibility:"Unknown",archived:true});expect(journeyReminders(l,now)).toEqual([]);
 expect(removeJourney(l,id).entries).toEqual(l.entries);
});

it("does not silently carry eligibility confirmation across evidence changes or expiry",()=>{
 let {l,id}=start();
 l=updateJourney(l,id,{reviewOn:now,eligibility:"Not eligible",archived:false},false,now);
 expect(journeyStatus(l,l.operations.journeyCases![0],now).notEligibleCurrent).toBe(true);
 expect(journeyReminders(l,now)).toHaveLength(0);
 const state={retrievedOn:now,hash:"b".repeat(64),records:sourceKeys.map(sourceId=>({sourceId,sha256:"c".repeat(64)})),changedSources:[]};
 l=validate({...l,operations:{...l.operations,evidenceState:state}});
 expect(journeyStatus(l,l.operations.journeyCases![0],now).eligibilityCurrent).toBe(false);
 expect(journeyReminders(l,now)).toHaveLength(1);
 l=updateJourney(l,id,{reviewOn:now,eligibility:"Not eligible",archived:false},true,now);
 expect(journeyStatus(l,l.operations.journeyCases![0],now).notEligibleCurrent).toBe(true);
});
