/** @vitest-environment jsdom */
import {afterEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import CoachHome,{HOME_TEXT} from "./CoachHome";
import {attention,counts,homeFunds,HOME_ATTENTION_LIMIT} from "./homeAttention";
import {HOME_FIRST_VIEW_LIMITS,homeOverLimit,measureHome,withoutDetails} from "./coachFirstView";
import type {CoachCard} from "./FundCoachCard";
import type {FundMovesSummary} from "./coachSession";

afterEach(cleanup);
type Tag=CoachCard["health"]["tag"];
const card=(tag:Tag,o:{event?:boolean;move?:boolean}={}):CoachCard=>({methodology:"COACH-1",health:{tag,headline:"h",why:"w"},periods:[],root_cause:{status:"NOT_IDENTIFIED",text:"t"},
 next_move:{move:"KEEP_GOING",text:"t",review_on:"2027-01-01",what_would_change_our_view:"x"},confidence:{facts:{level:"MEDIUM",periods_compared:3,smallest_group:11},outcome:"o"},notice:"n",
 ...(o.event?{events:[{type:"MANAGER_CHANGE",text:"x",raises_watch:true,detected_on:"2026-11-01",source:{name:"s",url:"u",document_date:"2026-11-01"}}]}:{}),
 ...(o.move?{move:{rung:5,headline:"x",monthly_amount_up_to:"1",costs:[],do_nothing:"d",what_would_change_our_view:[],review_on:"2027-01-01",sources:[]}}:{})}) as CoachCard;
let n=0;
const h=(name:string,tag:Tag,o:{event?:boolean;move?:boolean;w?:number}={})=>{n++;return {holding:{id:n,asset_type:"MUTUAL_FUND",exact_scheme_code:100000+n,weight_percent:o.w??10,coach_card:card(tag,o)},fact:{scheme_code:String(100000+n),name,category:null,tag,held_ok:false,sip_monthly:null,sip_confirmed:false,weight_percent:null}};};
const build=(rows:ReturnType<typeof h>[])=>({holdings:rows.map(r=>r.holding),summary:{version:"V",stamp_duty_percent:"0.005",rung_7:{status:"DISABLED",reason:"r"},last_moves:[],funds:rows.map(r=>r.fact)} as FundMovesSummary});
const TEN=()=>{n=0;return [h("Alpha","STRONG"),h("Beta","STRONG"),h("Gamma","STEADY"),h("Delta","STEADY"),h("Eps","STEADY",{move:true}),h("Zeta","WATCH"),h("Eta","WATCH",{event:true}),h("Theta","FADING"),h("Iota","TOO_EARLY"),h("Kappa","STEADY")];};

describe("CO-23 home summary",()=>{
 it("pins the limits",()=>{expect(HOME_FIRST_VIEW_LIMITS).toEqual({sentences:1,pictures:1,attentionItems:3,tables:0,percentOrRupeeSigns:0,textLines:5});expect(HOME_ATTENTION_LIMIT).toBe(3);});
 it("ten mixed funds: one sentence, one picture, three items, the rest folded",()=>{
  const b=build(TEN());const {container}=render(<CoachHome holdings={b.holdings} summary={b.summary} onOpen={()=>{}}/>);
  const m=measureHome(container);expect(homeOverLimit(m),JSON.stringify(m)).toEqual([]);
  expect(m).toMatchObject({sentences:1,pictures:1,attentionItems:3});
  expect(container.querySelector("p.coach-home-sentence")!.textContent).toBe("Of your 10 funds: 2 doing well, 4 steady, 2 worth watching, 1 closer look, 1 too early.");
  expect(container.querySelector("details")).toBeNull();
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"See all 10 funds"}));
  expect(screen.getByRole("dialog").querySelectorAll(".atlas-fund-row").length).toBe(10);
  expect(withoutDetails(container).textContent).not.toContain("Kappa");
 });
 it("orders FADING, then WATCH with an event, then WATCH, then a fund with only a step",()=>{
  const b=build(TEN());const items=attention(homeFunds(b.holdings as never,b.summary));
  expect(items.map(i=>[i.fund.name,i.kind])).toEqual([["Theta","FADING"],["Eta","WATCH_EVENT"],["Zeta","WATCH"]]);
  n=0;const rows=[h("Eps","STEADY",{move:true}),h("Zeta","WATCH",{w:5}),h("Eta","WATCH",{w:20}),h("Mu","STEADY")];const c=build(rows);
  expect(attention(homeFunds(c.holdings as never,c.summary)).map(i=>[i.fund.name,i.kind])).toEqual([["Eta","WATCH"],["Zeta","WATCH"],["Eps","MOVE"]]);   // bigger holding first
 });
 it("a fund with a move and a fund with only an event each get one short sentence",()=>{
  n=0;const b=build([h("Eps","STEADY",{move:true}),h("Eta","WATCH",{event:true}),h("Mu","STRONG")]);
  const {container}=render(<CoachHome holdings={b.holdings} summary={b.summary} onOpen={()=>{}}/>);
  const texts=[...container.querySelectorAll("ul.coach-home-items button")].map(x=>x.textContent);
  expect(texts).toEqual(["Eta is worth watching after a reported change.","Eps has a step worth a look."]);
  for(const t of texts)expect(t).toMatch(/^[^.!?]+\.$/);
 });
 it("distinguishes too-early funds even without attention items",()=>{
  n=0;const b=build([h("Alpha","STRONG"),h("Beta","STEADY"),h("Gamma","TOO_EARLY")]);
  const {container}=render(<CoachHome holdings={b.holdings} summary={b.summary} onOpen={()=>{}}/>);
  const m=measureHome(container);
  expect(m).toMatchObject({sentences:1,pictures:1,attentionItems:0});expect(homeOverLimit(m)).toEqual([]);
  expect(container.querySelector("p.coach-home-sentence")!.textContent).toBe("Of your 3 funds: 1 doing well, 1 steady, 1 too early.");
  expect(screen.queryByRole("dialog")).toBeNull();
 });
 it("opens the fund's card when an item or a fold entry is pressed",()=>{
  n=0;const b=build([h("Theta","FADING"),h("Alpha","STRONG")]);const open=vi.fn();
  render(<CoachHome holdings={b.holdings} summary={b.summary} onOpen={open}/>);
  fireEvent.click(screen.getByRole("button",{name:"Theta needs a closer look."}));expect(open).toHaveBeenLastCalledWith(1);
  fireEvent.click(screen.getByRole("button",{name:"See all 2 funds"}));
  fireEvent.click(screen.getByRole("button",{name:/Alpha, Doing well/}));expect(open).toHaveBeenLastCalledWith(2);
 });
 it("shows a symbol and a word for every segment of the bar and counts add up",()=>{
  const b=build(TEN());const {container}=render(<CoachHome holdings={b.holdings} summary={b.summary} onOpen={()=>{}}/>);
  const segs=[...container.querySelectorAll("ol.coach-home-bar li")];
  expect(segs.map(s=>s.textContent)).toEqual(["▲ Doing well 2","● Steady 4","◆ Worth watching 2","▼ Closer look 1","… Too early 1"]);
  expect(Object.values(counts(homeFunds(b.holdings as never,b.summary))).reduce((a,x)=>a+x,0)).toBe(10);
  expect(HOME_TEXT.words.WATCH).toBe("Worth watching");
 });
 it("ignores stocks, funds without a card, and does not expose a numeric scheme code as a fund name",()=>{
  const rows=[{id:1,asset_type:"EQUITY",weight_percent:5,coach_card:card("WATCH")},{id:2,asset_type:"MUTUAL_FUND",weight_percent:5},{id:3,asset_type:"MUTUAL_FUND",exact_scheme_code:123456,weight_percent:5,coach_card:card("WATCH")}];
  const f=homeFunds(rows as never);expect(f.length).toBe(1);expect(f[0].name).toBe("Fund name unavailable");
  expect(render(<CoachHome holdings={[]} onOpen={()=>{}}/>).container.textContent).toBe("");
 });
 it("is sensitive: an unfolded list breaks the limits",()=>{
  const b=build(TEN());const {container}=render(<CoachHome holdings={b.holdings} summary={b.summary} onOpen={()=>{}}/>);
  fireEvent.click(screen.getByRole("button",{name:"See all 10 funds"}));
  const loose=container.cloneNode(true) as HTMLElement;const d=loose.querySelector(".atlas-report-entry")!;const rows=d.querySelector(".atlas-fund-list")!;d.replaceWith(rows);
  const m={...measureHome(loose),textLines:measureHome(loose).textLines};expect(homeOverLimit(m).length).toBeGreaterThan(0);
 });
});
