import {describe,it,expect} from "vitest";
import {emptyLedger,validate} from "./ledger";
import {effectiveGoals,linkedGoalValue,goalPlan} from "./planning";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
const asset={id:id(1),kind:"Fixed deposit" as const,valuePaise:100000,valuedOn:"2025-01-01",maturityOn:null};
const goal={id:id(2),kind:"Home" as const,targetPaise:200000,savedPaise:10000,targetOn:"2027-01-01",links:[{assetId:id(1),shareBps:6000}]};
describe("automatic linked goal progress",()=>{
 it("recomputes from recorded asset values without modifying saved cash or wealth",()=>{
  const l=validate({...emptyLedger(),assets:[asset],goals:[goal]});
  expect(linkedGoalValue(l.goals[0],l.assets)).toBe(60000);
  expect(goalPlan(effectiveGoals(l.goals,l.assets)[0],"2026-01-01").remaining).toBe(130000);
  expect(effectiveGoals(l.goals,[{...asset,valuePaise:120000}])[0].savedPaise).toBe(82000);
  expect(l.goals[0].savedPaise).toBe(10000);expect(l.assets[0].valuePaise).toBe(100000);
 });
 it("rejects overallocated, missing, debt and emergency links",()=>{
  const l={...emptyLedger(),assets:[asset],goals:[goal]};
  expect(()=>validate({...l,goals:[goal,{...goal,id:id(3)}]})).toThrow();
  expect(()=>validate({...l,assets:[]})).toThrow();
  expect(()=>validate({...l,assets:[{...asset,kind:"Other debt"}]})).toThrow();
  expect(()=>validate({...l,goals:[{...goal,kind:"Emergency savings"}]})).toThrow();
 });
});
