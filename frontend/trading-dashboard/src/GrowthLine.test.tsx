/** @vitest-environment jsdom */
import {afterEach,describe,expect,it} from "vitest";
import {fireEvent,cleanup,render,screen} from "@testing-library/react";
import FundCoachCard,{type CoachCard} from "./FundCoachCard";
import GrowthLine,{GROWTH_TEXT,type GrowthLineData} from "./GrowthLine";
import {overLimit,measure} from "./coachFirstView";

afterEach(cleanup);
const dates=Array.from({length:60},(_,i)=>new Date(Date.UTC(2025,0,1+i*7)).toISOString().slice(0,10));
const fund=dates.map((_,i)=>100+i*0.7);
const AVAILABLE:GrowthLineData={status:"AVAILABLE",label:"Past results only",start_date:dates[0],end_date:dates[59],years:1.1,dates,fund,similar_median:dates.map((_,i)=>100+i*0.5),similar_count:7};
const NO_MEDIAN:GrowthLineData={status:"AVAILABLE",label:"Past results only",start_date:dates[0],end_date:dates[59],years:1.1,dates,fund,similar_median_note:"Not enough similar funds with the same history to draw their middle line."};
const SHORT:GrowthLineData={status:"NOT_ENOUGH_HISTORY",label:"Past results only",text:"Not enough history yet"};
const base=(g?:GrowthLineData):CoachCard=>({methodology:"COACH-1",health:{tag:"STEADY",headline:"Steady",why:"In line with similar funds, with no clear concern."},periods:[],
 root_cause:{status:"NOT_IDENTIFIED",text:"We have not checked."},next_move:{move:"KEEP_GOING",text:"Keep your SIP going.",review_on:"2027-06-11",what_would_change_our_view:"x"},
 confidence:{facts:{level:"MEDIUM",periods_compared:3,smallest_group:11},outcome:"o"},notice:"n",...(g?{growth_line:g}:{})});

describe("CO-01 growth line",()=>{
 it("draws two lines, a plain sentence and the words 'past results only'",()=>{
  const {container}=render(<GrowthLine line={AVAILABLE}/>);
  expect(container.querySelector("figcaption")!.textContent).toBe("Growth of 100: Past results only");
  expect(container.querySelectorAll("svg path").length).toBe(2);
  expect(container.querySelector(".coach-growth-sentence")!.textContent).toBe("100 became 141.3 over 1.1 years. Similar funds, middle: 129.5.");
  expect(container.querySelector("svg")!.getAttribute("aria-label")).toContain("past results only");
  expect(container.textContent).toContain("╌ Similar funds, middle");
 });
 it("omits the middle line and says so when the cohort does not support it",()=>{
  const {container}=render(<GrowthLine line={NO_MEDIAN}/>);
  expect(container.querySelectorAll("svg path").length).toBe(1);
  expect(container.textContent).toContain("Not enough similar funds with the same history to draw their middle line.");
  expect(container.textContent).not.toContain("Similar funds, middle:");
 });
 it("shows 'not enough history yet' and no picture when history is short",()=>{
  const {container}=render(<GrowthLine line={SHORT}/>);
  expect(container.querySelector("svg")).toBeNull();
  expect(container.textContent).toContain(GROWTH_TEXT.notEnough);
 });
 it("draws nothing for a missing, malformed or mismatched line, never a guess",()=>{
  expect(render(<GrowthLine/>).container.innerHTML).toBe("");
  cleanup();expect(render(<GrowthLine line={{...AVAILABLE,fund:fund.slice(0,10)}}/>).container.innerHTML).toBe("");
  cleanup();expect(render(<GrowthLine line={{...AVAILABLE,fund:fund.map((v,i)=>i===5?NaN:v)}}/>).container.innerHTML).toBe("");
  cleanup();expect(render(<GrowthLine line={{...AVAILABLE,dates:[dates[0]],fund:[100]}}/>).container.innerHTML).toBe("");
 });
 it("lives inside 'See the numbers' only, so the first view keeps its single picture",()=>{
  const {container}=render(<FundCoachCard card={base(AVAILABLE)}/>);
  expect(container.querySelector(".coach-growth")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"See the numbers"}));
  const fold=screen.getByRole("dialog");
  expect(fold.querySelector(".coach-growth")).not.toBeNull();
  expect(container.querySelectorAll(".coach-growth").length).toBe(1);
  const m=measure(container);expect(overLimit(m),JSON.stringify(m)).toEqual([]);expect(m.pictures).toBe(1);
  expect(container.querySelector("section > .coach-growth")).toBeNull();
 });
 it("a card without a line is unchanged",()=>{
  const {container}=render(<FundCoachCard card={base()}/>);
  expect(container.querySelector(".coach-growth")).toBeNull();
 });
 it("the payload shape carries no private fields",()=>{
  const keys=new Set(Object.keys(AVAILABLE));
  for(const banned of ["amount","units","invested","value","weight","quantity","account"])expect([...keys].some(k=>k.includes(banned))).toBe(false);
 });
});
