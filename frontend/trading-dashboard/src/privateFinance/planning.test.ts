import {describe,it,expect} from "vitest";
import {depositScenario,goalPlan,validateAssets,validateGoals,wealth} from "./planning";
const id="00000000-0000-4000-8000-000000000001";
describe("private planning",()=>{
 it("calculates zero-rate savings exactly and rounds nominal interest once",()=>{
  expect(depositScenario(100000,5000,0,12)).toEqual({contributed:160000,projected:160000,interest:0});
  expect(depositScenario(100000,10000,1200,2)).toEqual({contributed:120000,projected:122110,interest:2110});
  expect(()=>depositScenario(1,1,4000,1)).toThrow();
 });
 it("prevents duplicate existing portfolio totals and identity fields",()=>{
  const a={id,kind:"Existing stocks & funds (total)",valuePaise:200000,valuedOn:"2025-01-01",maturityOn:null};
  const assets=validateAssets([a]);expect(wealth(assets,{cash:10000,online:100000,card:-5000}).recordedNet).toBe(305000);
  expect(()=>validateAssets([{...a,account:"private"}])).toThrow();
  expect(()=>validateAssets([a,{...a,id:"00000000-0000-4000-8000-000000000002"}])).toThrow();
 });
 it("does not invent returns or feasible monthly amounts for expired goals",()=>{
  const g=validateGoals([{id,kind:"Home",targetPaise:1000000,savedPaise:400000,targetOn:"2027-01-01"}])[0];
  expect(goalPlan(g,"2026-01-01").monthly).toBe(50000);
  expect(goalPlan(g,"2027-01-02").monthly).toBeNull();
 });
});
