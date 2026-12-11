/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import FundCoachCard,{type CoachCard} from "./FundCoachCard";
import CoachWhatIf from "./CoachWhatIf";
import type {FundMovesSummary,SessionAnswer} from "./coachSession";
import {FIRST_VIEW_LIMITS,measure,overLimit,withoutDetails} from "./coachFirstView";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});

describe("CO-20 limits are pinned",()=>{
 it("holds exactly the limits the owner set",()=>{
  expect(FIRST_VIEW_LIMITS).toEqual({tags:1,headlineSentences:1,pictures:1,nextStepSentences:1,dates:1,tables:0,percentOrRupeeSigns:0,textLines:8});
 });
});

// ---------- the fund card ----------
const RUNGS=[1,2,3,4,5,6,7].map(n=>({rung:n,label:["Keep going","Raise SIP","Lower SIP","Pause SIP","Redirect future SIP","Stage a lump sum","Worth reviewing a move"][n-1],
 state:(n===5?"CURRENT":n===7?"OFF":[2,3,4,6].includes(n)?"NEEDS_YOUR_NUMBERS":"NOT_NOW") as "CURRENT"|"NOT_NOW"|"NEEDS_YOUR_NUMBERS"|"OFF"}));
const MOVE={rung:5,headline:"Worth thinking about sending part of your monthly SIP from Fund A to Fund B, a fund you already hold.",monthly_amount_up_to:"2500",
 costs:["Stamp duty on the new purchase is 0.005 percent, about Rs 0.13 on each payment of Rs 2500.","No units are redeemed, so there is no exit load and no tax."],
 do_nothing:"If you change nothing, your SIP keeps going.",what_would_change_our_view:["The fund catching up."],review_on:"2027-03-11",sources:[{name:"Comparison",date:"2026-12-11"}]};
const EVENT={type:"MANAGER_CHANGE",origin:"AUTOMATIC" as const,raises_watch:true,text:"The fund managers named in the fund's scheme document changed.",before:"A",after:"B",detected_on:"2026-11-25",
 source:{name:"AMFI scheme information document",url:"https://example.org/x",document_date:"2026-11-25",previous_document_date:"2026-10-25"}};
const PERIODS:CoachCard["periods"]=[
 {years:1,status:"COMPARED",band:"BEHIND_SIMILAR",fund_percent:4.2,peer_median_percent:9.1,beats_count:2,peer_count:10,cohort_size:11,existed_at_start_count:20,no_longer_listed_count:3},
 {years:2,status:"COMPARED",band:"IN_LINE_WITH_SIMILAR",fund_percent:8,peer_median_percent:8.5,beats_count:5,peer_count:10,cohort_size:11},
 {years:3,status:"COMPARED",band:"AHEAD_OF_SIMILAR",fund_percent:15,peer_median_percent:12,beats_count:8,peer_count:10,cohort_size:11},
 {years:5,status:"NOT_ENOUGH_HISTORY"}];
const TAGS={
 STRONG:{headline:"Doing well",why:"Ahead of or in line with similar funds over every period we can compare."},
 STEADY:{headline:"Steady",why:"In line with similar funds, with no clear concern."},
 WATCH:{headline:"Worth watching",why:"Behind similar funds over 2 of 3 periods. We have not found a specific reason yet."},
 FADING:{headline:"Worth a closer look",why:"The fund's manager change was reported, and the fund has also been behind similar funds across two reviews."},
 TOO_EARLY:{headline:"Too early to judge",why:"We do not have enough comparable history yet to say how this fund is doing."}};
function card(tag:keyof typeof TAGS,o:{move?:boolean;events?:boolean;ladder?:boolean}={}):CoachCard{
 const t=TAGS[tag];
 return {methodology:"COACH-1",health:{tag,headline:t.headline,why:t.why},periods:tag==="TOO_EARLY"?[{years:1,status:"COMPARED",band:"IN_LINE_WITH_SIMILAR",cohort_size:11}]:PERIODS,
  root_cause:o.events?{status:"SOURCED_EVENTS",text:EVENT.text+" caveat",caveat:"We cannot say they explain the fund's results."}:{status:"NOT_IDENTIFIED",text:"We have not checked fund-house news yet."},
  ...(o.events?{events:[EVENT]}:{}),
  next_move:o.move?{move:"REDIRECT_FUTURE_SIP",text:MOVE.headline,review_on:"2027-03-11",what_would_change_our_view:"The fund catching up."}
   :{move:tag==="WATCH"||tag==="FADING"?"KEEP_AND_REVIEW":"KEEP_GOING",text:"Keep your SIP going. We will look again at your next review.",review_on:"2027-06-11",what_would_change_our_view:"Weakness that lasts across two reviews."},
  confidence:{facts:{level:"MEDIUM",periods_compared:3,smallest_group:11},outcome:"Future results are uncertain."},
  ...(o.ladder||o.move?{ladder:{current:o.move?5:1,head:"Gentlest step first.",rungs:RUNGS.map(r=>({...r,state:o.move?r.state:r.rung===1?"CURRENT" as const:r.state==="CURRENT"?"NOT_NOW" as const:r.state}))}}:{}),
  ...(o.move?{move:MOVE}:{}),
  comparison_note:"Funds are compared within the same category, plan and option.",
  notice:"Research and education, not personalised investment advice."};
}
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
  expect(container.querySelector("details table")).not.toBeNull();
  expect(container.querySelector("details ol.coach-ladder")).not.toBeNull();
  expect(container.querySelector("details")!.textContent).toContain("%");
  expect(withoutDetails(container).textContent).not.toMatch(/[%₹]/);
 });
 it("is sensitive: a card that lets the table out of the fold is caught",()=>{
  const {container}=render(<FundCoachCard card={card("WATCH")}/>);
  const loose=container.cloneNode(true) as HTMLElement;
  const d=loose.querySelector("details")!;d.replaceWith(...Array.from(d.childNodes));        // remove the <details>
  expect(overLimit(measure(loose)).length).toBeGreaterThan(0);
 });
});

// ---------- the What if panel ----------
const LARGE="Open Ended Schemes(Equity Scheme - Large Cap Fund)",MID="Open Ended Schemes(Equity Scheme - Mid Cap Fund)";
const summary:FundMovesSummary={version:"FUND-MOVES-1",stamp_duty_percent:"0.005",rung_7:{status:"DISABLED",reason:"tax cannot be estimated for funds yet"},last_moves:[],
 funds:[{scheme_code:"100001",name:"Alpha Large Cap",category:LARGE,tag:"STEADY",held_ok:true,sip_monthly:"4000",sip_confirmed:true,weight_percent:40}]};
const diversification={fund_category_exposure:[{label:LARGE,weight_percent:60},{label:MID,weight_percent:40}],asset_exposure:[{label:"MUTUAL_FUND",weight_percent:100}],fund_category_coverage_percent:100,priced_value:100000};
const ladder=(on:number[])=>RUNGS.map(r=>({...r,state:on.includes(r.rung)?"CURRENT" as const:r.rung===7?"OFF" as const:[2,3,4,6].includes(r.rung)?"NEEDS_YOUR_NUMBERS" as const:"NOT_NOW" as const,
 ...(r.rung===7?{reason:"tax cannot be estimated for funds yet"}:[2,3,4,6].includes(r.rung)?{reason:"Add your numbers to see this."}:{})}));
const mv=(rung:number,headline:string,extra:object={})=>({rung,cell:rung+"-A",kind:"K",scheme_code:"100001",fund_name:"Alpha Large Cap",headline,amount:"1000",review_on:"2027-06-11",
 costs:["Stamp duty on each new payment is 0.005 percent, about Rs 0.05 on Rs 1000."],do_nothing:"If you change nothing, the gap stays.",what_would_change_our_view:["Your goal changing."],
 numbers:["Goal shortfall: Rs 228282, about 22.8 percent of your target."],sources:[{name:"Numbers you typed in this session (not stored)",date:"2026-12-11"}],sip:"4000",...extra});
const ANSWERS:Record<string,SessionAnswer>={
 "no moves":{version:"V",stored:false,cells:[{rung:2,cell:"2-E",state:"DISABLED",text:"Add your numbers to see this."}],moves:[],also_noticed:[],suppressed_existing:[],cap_note:"Also noticed.",ladder:ladder([1]),notice:"Research and education, not personalised investment advice."},
 "one move":{version:"V",stored:false,cells:[{rung:2,cell:"2-A",state:"APPLIES",text:"x"}],moves:[mv(2,"Adding Rs 1000 a month to Alpha Large Cap may help close the gap to your goal.")],also_noticed:[],suppressed_existing:[],cap_note:"Also noticed.",ladder:ladder([2]),notice:"Research and education, not personalised investment advice."},
 "two moves and a crowded-out one":{version:"V",stored:false,cells:[{rung:2,cell:"2-A",state:"APPLIES",text:"x"}],
  moves:[mv(2,"Adding Rs 1000 a month to Alpha Large Cap may help close the gap to your goal."),mv(6,"Splitting your Rs 60000 into 6 monthly parts of about Rs 10000, into Alpha Large Cap, is a calm way in.")],
  also_noticed:[{rung:3,scheme_code:"100001",text:"Also noticed. We will look at this again at your next review."}],suppressed_existing:["100003"],cap_note:"Also noticed. We will look at this again at your next review.",ladder:ladder([2,6]),notice:"Research and education, not personalised investment advice."},
 "mix move":{version:"V",stored:false,cells:[{rung:5,cell:"5-B",state:"APPLIES",text:"x"}],
  moves:[mv(5,"Your Large Cap Fund holdings sit a bit above your target and Mid Cap Fund a bit below, so you could send part of your Alpha Large Cap SIP to Delta Mid Cap, a fund you already hold.",
   {from_category:LARGE,to_category:MID,to_scheme_code:"100004",to_fund_name:"Delta Mid Cap"})],also_noticed:[],suppressed_existing:[],cap_note:"Also noticed.",ladder:ladder([5]),notice:"Research and education, not personalised investment advice."}};

describe("CO-20: What if panel first view",()=>{
 it("before any answer, only a title, one sentence and a closed form",()=>{
  vi.stubGlobal("fetch",vi.fn());
  const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  const m=measure(container);expect(overLimit(m),JSON.stringify(m)).toEqual([]);
  expect(container.querySelector("details")!.hasAttribute("open")).toBe(false);
 });
 for(const [name,answer] of Object.entries(ANSWERS)){
  it(`after an answer with ${name}`,async()=>{
   vi.stubGlobal("fetch",vi.fn(async(url:string)=>url.startsWith("/api/v1/portfolio/capital-plan")?{ok:true,json:async()=>({active:false})}:{ok:true,json:async()=>answer}));
   const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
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
  fireEvent.click(screen.getByRole("button",{name:/Show me what this suggests/}));await screen.findByRole("alert");
  expect(overLimit(measure(container))).toEqual([]);
 });
});
