/** @vitest-environment jsdom */
import {openReport} from "./workspaceTestActions";
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import FundCoachCard from "./FundCoachCard";
import CoachWhatIf from "./CoachWhatIf";
import {FIRST_VIEW_LIMITS,measure,overLimit,withoutDetails} from "./coachFirstView";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});

describe("CO-20 limits are pinned",()=>{
 it("holds exactly the limits the owner set",()=>{
  expect(FIRST_VIEW_LIMITS).toEqual({tags:1,headlineSentences:1,pictures:1,nextStepSentences:1,dates:1,tables:0,percentOrRupeeSigns:0,textLines:8});
 });
});

import {ANSWERS,card,diversification,summary,TAGS} from "./coachFixtures";
describe("CO-20: fund card first view",()=>{
 const tags=Object.keys(TAGS) as (keyof typeof TAGS)[];
 for(const tag of tags)for(const move of [false,true])for(const events of [false,true]){
  it(`${tag}${move?", with a move":", no move"}${events?", with events":", no events"} stays inside the limits`,()=>{
   const {container}=render(<FundCoachCard card={card(tag,{move,events,ladder:true})}/>);
   const m=measure(container);
   expect(overLimit(m),JSON.stringify(m)).toEqual([]);
   expect(m.tags).toBe(1);expect(m.headlineSentences).toBe(1);expect(m.pictures).toBe(1);expect(m.nextStepSentences).toBe(1);expect(m.dates).toBe(1);
  });
 }
 it("a crowded-out move keeps the same shape",()=>{
  const {container}=render(<FundCoachCard card={card("WATCH",{move:true,events:true})} capped="Also noticed. We will look at this again at your next review."/>);
  expect(overLimit(measure(container))).toEqual([]);
 });
 it("the numbers, tables and the ladder are behind the fold",()=>{
  const {container}=render(<FundCoachCard card={card("WATCH",{move:true,events:true})}/>);
  expect(container.querySelector("table")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"See the numbers"}));
  expect(screen.getByRole("dialog").querySelector("table")).not.toBeNull();
  expect(screen.getByRole("dialog").querySelector("ol.coach-ladder")).not.toBeNull();
  expect(screen.getByRole("dialog").textContent).toContain("%");
  expect(withoutDetails(container).textContent).not.toMatch(/[%₹]/);
 });
 it("is sensitive: a card that lets the table out of the fold is caught",()=>{
  const {container}=render(<FundCoachCard card={card("WATCH")}/>);
  fireEvent.click(screen.getByRole("button",{name:"See the numbers"}));
  const loose=container.cloneNode(true) as HTMLElement;
  const d=loose.querySelector(".atlas-report-entry")!;d.replaceWith(...Array.from(d.querySelector(".atlas-report-body")!.childNodes));
  expect(overLimit(measure(loose)).length).toBeGreaterThan(0);
 });
});

describe("CO-20: What if panel first view",()=>{
 it("before any answer, only a title, one sentence and a closed form",()=>{
  vi.stubGlobal("fetch",vi.fn());
  const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  const m=measure(container);expect(overLimit(m),JSON.stringify(m)).toEqual([]);
  expect(screen.queryByRole("dialog")).toBeNull();
 });
 for(const [name,answer] of Object.entries(ANSWERS)){
  it(`after an answer with ${name}`,async()=>{
   vi.stubGlobal("fetch",vi.fn(async(url:string)=>url.startsWith("/api/v1/portfolio/capital-plan")?{ok:true,json:async()=>({active:false})}:{ok:true,json:async()=>answer}));
   const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
   openReport("Type your numbers");
   fireEvent.click(screen.getByRole("button",{name:/Show me what this suggests/}));
   if(answer.moves.length)await screen.findByText(answer.moves[0].headline);else await screen.findByText("Nothing to change with these numbers.");
   const m=measure(container);expect(overLimit(m),name+" "+JSON.stringify(m)).toEqual([]);
   expect(m.nextStepSentences).toBe(answer.moves.length?1:0);expect(m.dates).toBe(answer.moves.length?1:0);
   if(answer.moves.length>1)expect(container.textContent).toContain("Another step to look at");   // present, but folded
  });
 }
 it("shows an error as one line inside the limits",async()=>{
  vi.stubGlobal("fetch",vi.fn(async()=>{throw Error("down");}));
  const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  fireEvent.click(screen.getByRole("button",{name:/Show me what this suggests/}));await screen.findByRole("alert");
  expect(overLimit(measure(container))).toEqual([]);
 });
});
