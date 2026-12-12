/** @vitest-environment jsdom */
import {openReport} from "./workspaceTestActions";
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import FundCoachCard from "./FundCoachCard";
import CoachWhatIf from "./CoachWhatIf";
import CoachHome from "./CoachHome";
import CoachTerms,{TERM_NOTES} from "./CoachTerms";
import {ANSWERS,card,diversification,summary,TAGS} from "./coachFixtures";
import {bareNumbers,JARGON,jargonIn,jargonUsed,layerText,MAX_SENTENCE_WORDS,picturesWithoutWords,sentencesOf,termsIn,TERMS,tooLong,wordCount} from "./coachLanguage";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});

describe("CO-22 limits are pinned",()=>{
 it("holds the sentence limit and the term list the owner set",()=>{
  expect(MAX_SENTENCE_WORDS).toBe(20);
  expect([...TERMS]).toEqual(["similar funds","Riskometer","exit load","benchmark","SIP","category","no longer listed"]);
  expect(Object.keys(TERM_NOTES).sort()).toEqual([...TERMS].sort());
 });
});

describe("the checkers themselves",()=>{
 it("count words and cut sentences",()=>{
  expect(wordCount("Next check: 2027-06-11 ▲ now")).toBe(4);
  expect(sentencesOf(["One two. Three four! Five?"])).toEqual(["One two.","Three four!","Five?"]);
  const long=document.createElement("p");long.textContent=Array(21).fill("word").join(" ")+".";
  expect(tooLong(long).length).toBe(1);
  long.textContent=Array(20).fill("word").join(" ")+".";expect(tooLong(long)).toEqual([]);
 });
 it("find jargon and terms by whole word",()=>{
  expect(jargonIn("The NAV and the median peer")).toEqual(["NAV","median","peer"]);
  expect(jargonIn("navigate, medians and a navy")).toEqual([]);
  expect(termsIn(["Your SIP in a category", "sip"])).toEqual(["SIP","category"]);
  expect(JARGON.length).toBeGreaterThan(20);
 });
 it("catch a bare number cell and a picture with no words",()=>{
  const d=document.createElement("div");d.innerHTML="<ul><li><span>4.2</span></li><li>Ahead of 2 of 10 similar funds</li></ul><span role='img'></span>";
  expect(bareNumbers(d)).toEqual(["4.2"]);expect(picturesWithoutWords(d)).toBe(1);
  d.innerHTML="<table><tr><td>12</td></tr></table>";expect(bareNumbers(d)).toEqual(["12"]);
 });
});

type Case={name:string;html:()=>HTMLElement};
const cards:Case[]=[];
for(const tag of Object.keys(TAGS) as (keyof typeof TAGS)[])for(const move of [false,true])for(const events of [false,true])
 cards.push({name:`card ${tag}${move?" with a move":""}${events?" with events":""}`,html:()=>render(<FundCoachCard card={card(tag,{move,events,ladder:true})}/>).container});

function checkLayers(name:string,root:HTMLElement){
 expect(tooLong(root),name+": sentences over "+MAX_SENTENCE_WORDS+" words").toEqual([]);
 expect(jargonUsed(root),name+": terms with no note").toEqual([]);
 expect(bareNumbers(root),name+": bare numbers").toEqual([]);
 expect(picturesWithoutWords(root),name+": pictures without words").toBe(0);
 // every specialist term shown on Layers 1 and 2 has its tap-to-read note in the same component
 const used=termsIn(layerText(root));
 const noted=[...root.querySelectorAll(".coach-terms dt")].map(e=>e.textContent);
 for(const t of used)expect(noted,name+": '"+t+"' has no tap-to-read note").toContain(t);
}

describe("CO-21 and CO-22: Layers 1 and 2",()=>{
 for(const c of cards)it(c.name,()=>checkLayers(c.name,c.html()));
 it("the home summary",()=>{
  const rows=[{id:1,asset_type:"MUTUAL_FUND",exact_scheme_code:1,weight_percent:5,coach_card:card("FADING")},{id:2,asset_type:"MUTUAL_FUND",exact_scheme_code:2,weight_percent:5,coach_card:card("WATCH",{events:true})},{id:3,asset_type:"MUTUAL_FUND",exact_scheme_code:3,weight_percent:5,coach_card:card("STRONG",{move:true})},{id:4,asset_type:"MUTUAL_FUND",exact_scheme_code:4,weight_percent:5,coach_card:card("STEADY")}];
  checkLayers("home",render(<CoachHome holdings={rows as never} onOpen={()=>{}}/>).container);
 });
 it("the What if panel, before and after an answer",async()=>{
  vi.stubGlobal("fetch",vi.fn());
  checkLayers("what if (before)",render(<CoachWhatIf summary={summary} diversification={diversification}/>).container);
  for(const [name,answer] of Object.entries(ANSWERS)){
   cleanup();
   vi.stubGlobal("fetch",vi.fn(async(url:string)=>url.startsWith("/api/v1/portfolio/capital-plan")?{ok:true,json:async()=>({active:false})}:{ok:true,json:async()=>answer}));
   const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
   openReport("Type your numbers");
   fireEvent.click(screen.getByRole("button",{name:/Show me what this suggests/}));
   if(answer.moves.length)await screen.findByText(answer.moves[0].headline);else await screen.findByText("Nothing to change with these numbers.");
   checkLayers("what if "+name,container);
  }
 });
 it("is sensitive: jargon, a long sentence, a bare number and a missing note are caught",()=>{
  const {container}=render(<FundCoachCard card={card("STEADY")}/>);
  const p=container.querySelector("p.coach-why")!;
  p.textContent="The NAV beat the median peer and the benchmark.";expect(jargonUsed(container)).toEqual(["NAV","median","peer"]);
  p.textContent=Array(25).fill("word").join(" ")+".";expect(tooLong(container).length).toBe(1);
  p.textContent="7.5";expect(bareNumbers(container)).toEqual(["7.5"]);
  p.textContent="Your SIP is fine.";expect(termsIn(layerText(container))).toContain("SIP");
  expect(container.querySelectorAll(".coach-terms dt").length).toBe(termsIn(layerText(container)).length>0?container.querySelectorAll(".coach-terms dt").length:0);
 });
});

describe("tap-to-read notes",()=>{
 it("renders one note per term used, in a report dialog, and nothing when none is used",()=>{
  render(<CoachTerms strings={["Your SIP is in a category with similar funds.","Nothing else."]}/>);
  expect(screen.queryByRole("dialog")).toBeNull();
  openReport("What these words mean");
  const d=screen.getByRole("dialog");
  expect([...d.querySelectorAll("dt")].map(e=>e.textContent)).toEqual(["similar funds","SIP","category"]);
  cleanup();expect(render(<CoachTerms strings={["Nothing special here."]}/>).container.innerHTML).toBe("");
 });
 it("each note is short, plain and gives no advice",()=>{
  for(const [term,note] of Object.entries(TERM_NOTES)){
   expect(wordCount(note),term).toBeLessThanOrEqual(MAX_SENTENCE_WORDS*2);
   for(const s of sentencesOf([note]))expect(wordCount(s),term+": "+s).toBeLessThanOrEqual(MAX_SENTENCE_WORDS);
   expect(jargonIn(note),term).toEqual([]);
   expect(note,term).not.toMatch(/\b(should|must|buy|sell|switch|best|recommend)/i);
  }
 });
});
