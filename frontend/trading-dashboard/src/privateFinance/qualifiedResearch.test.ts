import {it,expect} from "vitest";
import {parseQualifiedResearch} from "./qualifiedResearch";
const now="2026-11-30",fund={code:"1001",name:"Synthetic public fund",category:"LARGE_CAP",list:"top_performers",rank:1,score:80,risk:"MODERATE",navOn:now};
const pack={version:1,kind:"QUALIFIED_PUBLIC_RESEARCH",methodology:"MF-RESEARCH-1.1.0",issuedOn:now,expiresOn:now,horizonMonths:60,riskTolerance:"MODERATE",stockStatus:"WITHHELD_FINAL_VALIDATION"};
it("rejects duplicate category ranks and inconsistent cross-list scheme identities",()=>{
 expect(parseQualifiedResearch({...pack,funds:[fund]},now).funds).toHaveLength(1);
 expect(()=>parseQualifiedResearch({...pack,funds:[fund,{...fund,code:"1002"}]},now)).toThrow();
 expect(()=>parseQualifiedResearch({...pack,funds:[fund,{...fund,list:"growth_outlook",risk:"HIGH"}]},now)).toThrow();
 expect(parseQualifiedResearch({...pack,funds:[fund,{...fund,list:"growth_outlook",score:70}]},now).funds).toHaveLength(2);
});
