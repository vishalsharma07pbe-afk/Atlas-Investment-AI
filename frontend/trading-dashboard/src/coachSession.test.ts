import {describe,expect,it} from "vitest";
import {buildRequest,EMPTY,num,dateOrNull,type FundMovesSummary} from "./coachSession";

const summary:FundMovesSummary={version:"FUND-MOVES-1",stamp_duty_percent:"0.005",rung_7:{status:"DISABLED",reason:"tax cannot be estimated for funds yet"},
 last_moves:[{rung:5,scheme_code:"100003",shown_on:"2026-12-11"}],
 funds:[{scheme_code:"100001",name:"Alpha Large Cap",category:"Open Ended Schemes(Equity Scheme - Large Cap Fund)",tag:"STEADY",held_ok:true,sip_monthly:"4000",sip_confirmed:true,weight_percent:40},
  {scheme_code:"100002",name:"Beta",category:"Bad <category>",tag:"WATCH",held_ok:false,sip_monthly:null,sip_confirmed:false,weight_percent:null}]};
const cats=[{label:"Open Ended Schemes(Equity Scheme - Large Cap Fund)",weight_percent:60},{label:"Weird <label>",weight_percent:10},{label:"Open Ended Schemes(Equity Scheme - Mid Cap Fund)",weight_percent:30}];

describe("session request",()=>{
 it("sends blanks as not entered and invents nothing",()=>{
  const r=buildRequest(EMPTY,summary,cats,null) as {body:any};
  expect(Object.values(r.body.inputs).every(v=>v===null)).toBe(true);expect(Object.keys(r.body.inputs)).toContain("goal_set_aside");
  expect(r.body.mandate).toBeNull();expect(r.body.inputs.target_mix).toBeNull();
 });
 it("accepts plain numbers and dates and nothing else",()=>{
  for(const ok of ["0","25000","25000.5","7.1234"])expect(num(ok)).toBe(ok);
  for(const bad of ["abc","1e5","-5","1,000"," 1 2","1.","0x10","NaN","Infinity","12345678901234"])expect(num(bad)).toBe("BAD");
  expect(num("  ")).toBeNull();expect(dateOrNull("2027-01-31")).toBe("2027-01-31");expect(dateOrNull("31/01/2027")).toBe("BAD");
  const r=buildRequest({...EMPTY,investable:"12abc"},summary,cats,null);expect("error" in r).toBe(true);
  expect("error" in buildRequest({...EMPTY,setAside:"-1"},summary,cats,null)).toBe(true);
  expect("error" in buildRequest({...EMPTY,goalDate:"tomorrow"},summary,cats,null)).toBe(true);
  expect("error" in buildRequest({...EMPTY,mix:{x:"1e3"}},summary,cats,null)).toBe(true);
 });
 it("sends only known keys, drops odd labels, and sends the mandate only with consent",()=>{
  const f={...EMPTY,setAside:"5000",investable:"20000",goalDate:"2031-12-11",mix:{"Open Ended Schemes(Equity Scheme - Large Cap Fund)":"50","Open Ended Schemes(Equity Scheme - Mid Cap Fund)":"",}};
  const mandate={cash:250000,reserve:100000,cashDate:"2026-12-11",validThrough:"2027-06-11",consent:true};
  const r=buildRequest(f,summary,cats,mandate) as {body:any};
  expect(Object.keys(r.body).sort()).toEqual(["category_weights","existing_moves","funds","inputs","mandate","stamp_duty_percent"]);
  expect(r.body.inputs.monthly_investable).toBe("20000");expect(r.body.inputs.goal_set_aside).toBe("5000");expect(r.body.funds[0].weight_percent).toBe(40);
  expect(r.body.inputs.target_mix).toEqual({"Open Ended Schemes(Equity Scheme - Large Cap Fund)":"50"});
  expect(r.body.category_weights.map((c:any)=>c.label)).not.toContain("Weird <label>");
  expect(r.body.funds[1].category).toBeNull();
  expect(r.body.existing_moves).toEqual([{scheme_code:"100003",rung:5}]);
  expect(r.body.mandate).toEqual({cash:"250000",reserve:"100000",cash_date:"2026-12-11",valid_through:"2027-06-11",consent:true});
  expect((buildRequest(f,summary,cats,{...mandate,consent:false}) as {body:any}).body.mandate).toBeNull();
 });
});
