import {it,expect} from "vitest";
import {day,emptyLedger,validate} from "./ledger";
import {healthProgress,recordHealth,readHealthHistory} from "./healthHistory";
it("records only observed reviews and does not manufacture historical capacity",()=>{
 const l=recordHealth(emptyLedger()),p=l.operations.healthHistory![0];
 expect(p.date).toBe(day());expect(p.monthly).toBeNull();expect(p.cashBoundary).toBeNull();
 expect(recordHealth(l).operations.healthHistory).toHaveLength(1);
 expect(healthProgress(l,day()).debtChange).toBeNull();
 expect(()=>recordHealth(l,"2025-01-01")).toThrow();
 expect(()=>readHealthHistory([{...p,monthly:100,checked:false}])).toThrow();
 expect(validate(l)).toEqual(l);
});
it("withholds debt and capacity deltas when coverage changes",()=>{
 const base={checked:true,unsettled:false,monthly:100,cashBoundary:200,debt:1000,unclassified:0,priorityActions:2};
 const l=validate({...emptyLedger(),operations:{...emptyLedger().operations,healthHistory:[{...base,date:"2025-01-01"},{...base,date:"2025-01-10",checked:false,monthly:null,cashBoundary:null,debt:0,priorityActions:1}]}});
 expect(healthProgress(l,"2025-01-10")).toMatchObject({debtChange:null,monthlyChange:null,reviewChange:-1});
});