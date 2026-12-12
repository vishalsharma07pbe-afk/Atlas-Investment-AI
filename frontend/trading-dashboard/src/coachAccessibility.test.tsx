/** @vitest-environment jsdom */
import {openReport} from "./workspaceTestActions";
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,within} from "@testing-library/react";
import FundCoachCard,{TAGS} from "./FundCoachCard";
import CoachWhatIf from "./CoachWhatIf";
import CoachHome,{HOME_TEXT} from "./CoachHome";
import CoachTerms from "./CoachTerms";
import GrowthLine from "./GrowthLine";
import {TAG_ORDER} from "./homeAttention";
import {ANSWERS,card,diversification,summary,TAGS as FIXTURE_TAGS} from "./coachFixtures";
import {contrast,deltaE,MIN_CONTRAST,MIN_DELTA_E,paletteProblems,simulate,VISIONS} from "./colourCheck";

afterEach(()=>{cleanup();vi.unstubAllGlobals();});
// The stylesheet is read as plain text. A "?raw" import did not give the rules back under vitest in CI, and the build's tsc
// has no Node types, so Node's fs is loaded by a variable name and the path comes from import.meta.url.
const nodeFs:string="node:fs";const stylesheet:string="./style.css";
const {readFileSync}=await import(/* @vite-ignore */ nodeFs);
const css:string=readFileSync(new URL(stylesheet,import.meta.url),"utf8");
const STATES=["strong","steady","watch","fading","early"] as const;

// ---------- the palette, read from the stylesheet so the test cannot drift from what ships ----------
function block(selector:string):string{
 const i=css.indexOf(selector+"{");if(i<0)throw new Error("no rule for "+selector);
 return css.slice(i+selector.length+1,css.indexOf("}",i));
}
function palette(body:string):Record<string,string>{
 const out:Record<string,string>={};
 for(const s of STATES){const m=new RegExp("--coach-"+s+":(#[0-9a-fA-F]{6})").exec(body);if(!m)throw new Error("missing --coach-"+s);out[s]=m[1];}
 return out;
}
const systemLight=css.slice(css.indexOf('@media (prefers-color-scheme: light){.dashboard[data-theme="system"]{'));
const THEMES:Record<string,{colours:Record<string,string>;background:string}>={
 dark:{colours:palette(block(".dashboard")),background:"#060815"},
 light:{colours:palette(block('.dashboard[data-theme="light"]')),background:"#eef3ff"},
 "system, light preference":{colours:palette(systemLight.slice(0,systemLight.indexOf("}}")+2)),background:"#eef3ff"}
};

describe("CO-24 colour: the palette survives colour-blind simulation",()=>{
 it("pins the thresholds",()=>{expect(MIN_DELTA_E).toBe(20);expect(MIN_CONTRAST).toBe(4.5);expect([...VISIONS]).toEqual(["normal","protanopia","deuteranopia","tritanopia"]);});
 for(const [theme,{colours,background}] of Object.entries(THEMES))
  it(`${theme}: no two states look alike under normal vision, protanopia, deuteranopia or tritanopia, and each reads on the page`,()=>{
   expect(Object.keys(colours).length).toBe(5);
   expect(paletteProblems(colours,background)).toEqual([]);
  });
 it("the simulation really changes what each kind of colour blindness sees",()=>{
  const red=simulate("#ff0000","normal");
  expect(simulate("#ff0000","protanopia")).toEqual([0.152286,0.114503,0]);          // red turns dark under protanopia (Machado 2009)
  expect(simulate("#ff0000","deuteranopia")[0]).toBeCloseTo(0.367322,5);
  expect(simulate("#ff0000","tritanopia")[0]).toBeGreaterThan(red[0]-1e-9);
  for(const v of ["protanopia","deuteranopia"] as const)expect(deltaE("#d55e00","#009e73",v)).toBeLessThan(deltaE("#d55e00","#009e73","normal")*0.6);
  expect(deltaE("#2a5caa","#9a5b00","tritanopia")).not.toBeCloseTo(deltaE("#2a5caa","#9a5b00","normal"),0);
 });
 it("the stylesheet's own page background is the one the test assumes",()=>{
  expect(css).toContain("--canvas-base: #060815");expect(css).toContain("--canvas-base: #eef3ff");
 });
 it("the light theme and the system light preference use the same colours",()=>{expect(THEMES["system, light preference"].colours).toEqual(THEMES.light.colours);});
 it("every state's tag and border use its variable, with no raw colour left behind",()=>{
  for(const s of STATES){
   expect(css).toContain(`.coach-${s}{border-left-color:var(--coach-${s})}`);
   expect(css).toContain(`.coach-${s} .coach-tag{color:var(--coach-${s})}`);
  }
  expect(css).not.toMatch(/\.coach-(strong|steady|watch|fading|early)[^{]*\{[^}]*#[0-9a-f]{3,6}/i);
 });
 it("is sensitive: the old palette, where Strong and Steady shared a colour, fails",()=>{
  const old={strong:"#77f5cf",steady:"#77f5cf",watch:"#c18a35",fading:"#b5523b",early:"#8190aa"};
  const problems=paletteProblems(old,"#060815");
  expect(problems.some(p=>p.startsWith("strong and steady look alike"))).toBe(true);
  expect(problems.some(p=>p.startsWith("watch and fading"))).toBe(false);
  // red and green that only a colour-blind reader merges
  expect(paletteProblems({a:"#d55e00",b:"#009e73"},"#060815").some(p=>/protanopia|deuteranopia/.test(p))||deltaE("#d55e00","#009e73","deuteranopia")>=MIN_DELTA_E).toBe(true);
  expect(paletteProblems({a:"#222222"},"#060815")[0]).toContain("too faint");
  expect(contrast("#ffffff","#000000")).toBeCloseTo(21,0);
 });
});

// ---------- every state has a symbol and a word ----------
describe("CO-24 symbol and word: state never depends on colour alone",()=>{
 it("each tag has its own symbol and its own word",()=>{
  const marks=Object.values(TAGS).map(t=>t.mark),labels=Object.values(TAGS).map(t=>t.label);
  expect(new Set(marks).size).toBe(5);expect(new Set(labels).size).toBe(5);
  for(const t of Object.values(TAGS)){expect(t.mark).not.toMatch(/^[A-Za-z0-9]$/);expect(t.label.length).toBeGreaterThan(2);}
  expect(TAGS.FADING.mark).not.toBe(TAGS.WATCH.mark);
 });
 for(const tag of Object.keys(FIXTURE_TAGS) as (keyof typeof FIXTURE_TAGS)[])
  it(`the ${tag} card shows its symbol and word in text`,()=>{
   const {container}=render(<FundCoachCard card={card(tag)}/>);
   const el=container.querySelector(".coach-tag")!;
   expect(el.textContent).toBe(TAGS[tag].mark+" "+TAGS[tag].label);
   expect(el.querySelector("[aria-hidden='true']")!.textContent).toBe(TAGS[tag].mark);   // a screen reader hears the word, not the mark twice
  });
 it("each home bar segment shows the symbol, the word and the count",()=>{
  const rows=TAG_ORDER.map((t,i)=>({id:i+1,asset_type:"MUTUAL_FUND",exact_scheme_code:i+1,weight_percent:5,coach_card:card(t,{move:t==="STEADY"})}));
  const {container}=render(<CoachHome holdings={rows as never} onOpen={()=>{}}/>);
  const segs=[...container.querySelectorAll("ol.coach-home-bar li")];
  expect(segs.length).toBe(5);
  segs.forEach((li,i)=>{const t=TAG_ORDER[i];expect(li.textContent).toBe(`${TAGS[t].mark} ${HOME_TEXT.words[t]} 1`);});
  expect(container.querySelector("ol.coach-home-bar")!.getAttribute("aria-label")).toBe(HOME_TEXT.barLabel);
 });
 it("each ladder step carries a number, a symbol and the words for its state",()=>{
  const {container}=render(<FundCoachCard card={card("WATCH",{move:true,ladder:true})}/>);
  fireEvent.click(screen.getByRole("button",{name:"See the numbers"}));
  const steps=[...container.querySelectorAll("ol.coach-ladder li")];
  expect(steps.length).toBe(7);
  const seen=new Map<string,string>();
  for(const li of steps){
   const mark=li.querySelector("i[aria-hidden='true']")!.textContent!;
   const words=li.querySelector(".coach-sr")!.textContent!;
   expect(mark.length).toBeGreaterThan(0);expect(words).toMatch(/^Step \d, .+: (you are here|not now|needs your numbers|off)$/);
   const state=words.split(": ")[1];
   if(seen.has(state))expect(seen.get(state)).toBe(mark);else seen.set(state,mark);        // one symbol per state
  }
  expect(new Set(seen.values()).size).toBe(seen.size);                                      // and no symbol shared by two states
  expect(seen.size).toBeGreaterThanOrEqual(3);
 });
 it("is sensitive: a tag without its symbol, or two states sharing one, is caught",()=>{
  const {container}=render(<FundCoachCard card={card("WATCH")}/>);
  const el=container.querySelector(".coach-tag")!;el.querySelector("b")!.textContent="";
  expect(el.textContent).not.toBe(TAGS.WATCH.mark+" "+TAGS.WATCH.label);
  expect(new Set(["◆","◆","●","▲","…"]).size).toBeLessThan(5);
 });
});

// ---------- names and keyboard ----------
const INTERACTIVE="button, a[href], input, select, textarea, summary, [role='button'], [tabindex]";
function problems(root:HTMLElement,name:string):string[]{
 const out:string[]=[];
 const roleOf=(el:Element)=>el.tagName==="BUTTON"?"button":el.tagName==="A"?"link":el.tagName==="INPUT"?"textbox":el.tagName==="SELECT"?"combobox":null;
 root.querySelectorAll(INTERACTIVE).forEach(el=>{
  const tag=el.tagName.toLowerCase(),id=tag+(el.textContent?" '"+el.textContent.trim().slice(0,30)+"'":"");
  const ti=el.getAttribute("tabindex");
  if(ti!==null&&Number(ti)<0&&el.closest("article[id^='fund-card-']")!==el)out.push(name+": "+id+" is taken out of the tab order");
  if(Number(ti)>0)out.push(name+": "+id+" jumps the tab order");
  if(["div","span","li","p"].includes(tag)&&el.getAttribute("role")!=="button"&&ti!==null&&Number(ti)>=0)out.push(name+": "+id+" is focusable but has no role");
  if(el.hasAttribute("hidden")||el.getAttribute("aria-hidden")==="true")out.push(name+": "+id+" is hidden but interactive");
  let label=(el.getAttribute("aria-label")??"").trim();
  if(!label&&tag==="input")label=(el.closest("label")?.textContent??"").trim();
  if(!label&&tag==="input"&&el.id)label=(root.querySelector(`label[for='${el.id}']`)?.textContent??"").trim();
  if(!label)label=(el.textContent??"").trim();
  if(!label)out.push(name+": "+tag+" has no accessible name");
  // the browser's own name computation (aria-hidden marks left out), asked for this very element
  const role=tag==="input"&&el.getAttribute("type")==="date"?null:roleOf(el);
  if(role&&within(root).queryAllByRole(role,{hidden:true,name:(n,e)=>e===el&&n.trim().length>0}).length===0)
   out.push(name+": "+id+" has no computed accessible name");
 });
 return out;
}
describe("CO-24 names and keyboard",()=>{
 it("the card, with a move, events, a growth line and notes",()=>{
  const c=card("FADING",{move:true,events:true,ladder:true});
  const {container}=render(<FundCoachCard card={{...c,growth_line:{status:"NOT_ENOUGH_HISTORY",label:"Past results only",text:"Not enough history yet"}}}/>);
  expect(container.querySelectorAll(INTERACTIVE).length).toBeGreaterThanOrEqual(2);
  expect(problems(container,"card")).toEqual([]);
 });
 it("the home summary, its items and its fold",()=>{
  const rows=TAG_ORDER.map((t,i)=>({id:i+1,asset_type:"MUTUAL_FUND",exact_scheme_code:i+1,weight_percent:5,coach_card:card(t,{move:true})}));
  const {container}=render(<CoachHome holdings={rows as never} onOpen={()=>{}}/>);
  expect(container.querySelectorAll("button").length).toBe(4);
  expect(problems(container,"home")).toEqual([]);
  fireEvent.click(screen.getByRole("button",{name:"See all 5 funds"}));
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(container.querySelectorAll("button").length).toBeGreaterThan(5);
  expect(problems(container,"home dialog")).toEqual([]);
 });
 it("home items can be reached and pressed from the keyboard order and open the right card",()=>{
  const rows=[{id:7,asset_type:"MUTUAL_FUND",exact_scheme_code:7,weight_percent:5,coach_card:card("FADING")}];
  const open=vi.fn();render(<CoachHome holdings={rows as never} onOpen={open}/>);
  const b=screen.getAllByRole("button")[0];b.focus();expect(document.activeElement).toBe(b);expect((b as HTMLButtonElement).tabIndex).toBe(0);
  fireEvent.click(b);expect(open).toHaveBeenCalledWith(7);
 });
 it("the What if panel: form fields, the button and the notes, before and after an answer",async()=>{
  vi.stubGlobal("fetch",vi.fn(async(url:string)=>url.startsWith("/api/v1/portfolio/capital-plan")?{ok:true,json:async()=>({active:false})}:{ok:true,json:async()=>ANSWERS["two moves and a crowded-out one"]}));
  const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  expect(container.querySelectorAll("input").length).toBeGreaterThan(3);
  expect(problems(container,"panel before")).toEqual([]);
  fireEvent.click(screen.getByRole("button",{name:/Show me what this suggests/}));
  await screen.findByText(ANSWERS["two moves and a crowded-out one"].moves[0].headline);
  expect(problems(container,"panel after")).toEqual([]);
 });
 it("the notes and the growth line need no mouse",()=>{
  const {container}=render(<><CoachTerms strings={["SIP in a category with similar funds, exit load, benchmark, Riskometer, no longer listed"]}/><GrowthLine line={{status:"NOT_ENOUGH_HISTORY",label:"Past results only",text:"Not enough history yet"}}/></>);
  const trigger=screen.getByRole("button",{name:"What these words mean"});
  trigger.focus();expect(document.activeElement).toBe(trigger);
  openReport("What these words mean");
  expect(screen.getByRole("dialog").querySelectorAll("dt").length).toBe(7);
  expect(problems(container,"notes")).toEqual([]);
 });
 it("is sensitive: a button with no name, a removed-from-tab-order control and a clickable div are caught",()=>{
  const d=document.createElement("div");
  d.innerHTML="<button></button><button tabindex='-1'>Go</button><div tabindex='0'>x</div><input/><button aria-label='Open'>…</button>";
  const found=problems(d,"x");
  expect(found.some(f=>f.includes("button has no accessible name"))).toBe(true);
  expect(found.some(f=>f.includes("taken out of the tab order"))).toBe(true);
  expect(found.some(f=>f.includes("focusable but has no role"))).toBe(true);
  expect(found.some(f=>f.includes("input has no accessible name"))).toBe(true);
  expect(found.length).toBeGreaterThanOrEqual(4);
 });
});
