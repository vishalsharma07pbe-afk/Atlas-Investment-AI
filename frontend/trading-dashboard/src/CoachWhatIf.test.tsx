/** @vitest-environment jsdom */
import {openReport} from "./workspaceTestActions";
import {afterEach,beforeEach,describe,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import CoachWhatIf from "./CoachWhatIf";
import type {FundMovesSummary,SessionAnswer} from "./coachSession";

const LARGE="Open Ended Schemes(Equity Scheme - Large Cap Fund)",MID="Open Ended Schemes(Equity Scheme - Mid Cap Fund)";
const summary:FundMovesSummary={version:"FUND-MOVES-1",stamp_duty_percent:"0.005",rung_7:{status:"DISABLED",reason:"tax cannot be estimated for funds yet"},
 last_moves:[{rung:5,scheme_code:"100003",shown_on:"2026-12-11"}],
 funds:[{scheme_code:"100001",name:"Alpha Large Cap",category:LARGE,tag:"STEADY",held_ok:true,sip_monthly:"4000",sip_confirmed:true,weight_percent:40}]};
const diversification={fund_category_exposure:[{label:LARGE,weight_percent:60},{label:MID,weight_percent:40}],asset_exposure:[{label:"MUTUAL_FUND",weight_percent:100}],
 fund_category_coverage_percent:100,priced_value:100000};
const rungs=(current:number[])=>[1,2,3,4,5,6,7].map(n=>({rung:n,label:["Keep going","Raise SIP","Lower SIP","Pause SIP","Redirect future SIP","Stage a lump sum","Worth reviewing a move"][n-1],
 state:(current.includes(n)?"CURRENT":n===7?"OFF":[4,6].includes(n)?"NEEDS_YOUR_NUMBERS":"NOT_NOW") as "CURRENT"|"NOT_NOW"|"NEEDS_YOUR_NUMBERS"|"OFF",
 ...(n===7?{reason:"tax cannot be estimated for funds yet"}:[4,6].includes(n)?{reason:"Add your numbers to see this."}:{})}));
const raise={rung:2,cell:"2-A",kind:"RAISE_SIP",scheme_code:"100001",fund_name:"Alpha Large Cap",headline:"Adding Rs 1000 a month to Alpha Large Cap may help close the gap to your goal.",amount:"1000",review_on:"2027-06-11",
 costs:["Stamp duty on each new payment is 0.005 percent, about Rs 0.05 on Rs 1000.","No units are redeemed, so there is no exit load and no tax."],do_nothing:"If you change nothing, your SIPs stay as they are and the gap to your goal stays about Rs 228282.",
 what_would_change_our_view:["Your goal amount or date changing."],numbers:["Goal shortfall: Rs 228282, about 22.8 percent of your target."],sources:[{name:"Numbers you typed in this session (not stored)",date:"2026-12-11"}],sip:"4000"};
const mixMove={...raise,rung:5,cell:"5-B",kind:"REDIRECT_FUTURE_SIP_MIX",headline:"Part of your Alpha Large Cap SIP could go to Delta Mid Cap, to balance your mix.",
 amount:"2000",from_category:LARGE,to_category:MID,to_scheme_code:"100004",to_fund_name:"Delta Mid Cap"};
const answer=(moves:any[]=[raise]):SessionAnswer=>({version:"SESSION-MOVES-1",stored:false,
 cells:[{rung:2,cell:"2-A",state:"APPLIES",text:raise.headline},{rung:4,cell:"4-D",state:"DISABLED",text:"Add your numbers to see this."}],
 moves,also_noticed:[],suppressed_existing:["100003"],cap_note:"Also noticed. We will look at this again at your next review.",ladder:rungs(moves.map(m=>m.rung)),
 notice:"Research and education, not personalised investment advice. Your typed numbers are used for this answer only and are not stored."});

let calls:{url:string;init?:RequestInit}[];
function mockFetch(a:SessionAnswer|"fail"){
 calls=[];
 vi.stubGlobal("fetch",vi.fn(async(url:string,init?:RequestInit)=>{
  calls.push({url,init});
  if(url.startsWith("/api/v1/portfolio/capital-plan"))return {ok:true,json:async()=>({active:true,mandate:{cash:250000,reserve:100000,cashDate:"2026-12-11",validThrough:"2027-06-11",consent:true}})};
  if(a==="fail")throw Error("down");
  return {ok:true,json:async()=>a};
 }));
}
beforeEach(()=>{localStorage.clear();sessionStorage.clear();});
afterEach(()=>{cleanup();vi.unstubAllGlobals();vi.restoreAllMocks();});
const type=(label:RegExp,v:string)=>fireEvent.change(screen.getByLabelText(label),{target:{value:v}});
const numbersFold=()=>{openReport("See the numbers");return screen.getByRole("dialog");};
const post=()=>calls.find(c=>c.init?.method==="POST");

describe("What if panel",()=>{
 it("is clearly labelled, says the numbers are not saved, and starts empty",()=>{
  mockFetch(answer());render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  expect(screen.getByRole("heading",{name:/What if/})).toBeTruthy();
  openReport("Type your numbers");
  expect(screen.getByText(/not saved anywhere/)).toBeTruthy();
  for(const box of screen.getAllByRole("textbox"))expect((box as HTMLInputElement).value).toBe("");
 });
 it("sends the typed numbers once, keeps them out of storage, cookies and the console, and shows one sentence first",async()=>{
  mockFetch(answer());
  const set=vi.spyOn(Storage.prototype,"setItem");const log=vi.spyOn(console,"log"),warn=vi.spyOn(console,"warn"),err=vi.spyOn(console,"error"),info=vi.spyOn(console,"info"),dbg=vi.spyOn(console,"debug");
  const cookie=document.cookie;
  const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  type(/Money you can put into investments/,"20000");type(/living costs/,"20000");type(/Emergency savings/,"150000");type(/Goal amount/,"1000000");type(/already set aside/,"55555");type(/Yearly return/,"10");
  fireEvent.change(screen.getByLabelText(/Goal date/),{target:{value:"2031-12-11"}});
  fireEvent.click(screen.getByRole("button",{name:/Show me what this suggests/}));
  await waitFor(()=>expect(post()).toBeTruthy());
  await screen.findByText(raise.headline);
  const body=JSON.parse(post()!.init!.body as string);
  expect(post()!.url).toBe("/intelligence/api/v1/intelligence/mutual-funds/coach-session");
  expect(body.inputs.monthly_investable).toBe("20000");expect(body.inputs.goal_target_amount).toBe("1000000");expect(body.inputs.goal_set_aside).toBe("55555");expect(body.inputs.cash_need_amount).toBeNull();
  expect(body.mandate.reserve).toBe("100000");expect(body.stamp_duty_percent).toBe("0.005");
  expect(calls.filter(c=>c.init?.method==="POST").length).toBe(1);
  expect(set).not.toHaveBeenCalled();expect(localStorage.length).toBe(0);expect(sessionStorage.length).toBe(0);expect(document.cookie).toBe(cookie);
  for(const spy of [log,warn,err,info,dbg])expect(spy).not.toHaveBeenCalled();
  // first view: one sentence; the details sit behind the fold
  const fold=numbersFold();
  const clone=container.cloneNode(true) as HTMLElement;clone.querySelectorAll("dialog").forEach(d=>d.remove());
  const first=clone.textContent!;
  expect(first).toContain(raise.headline);expect(first).not.toContain("Stamp duty");expect(first).not.toContain("228282");
  expect(raise.headline).toMatch(/^[^.!?]+\.$/);
  for(const t of ["Stamp duty on each new payment","If you do nothing","What would change our view","dated 2026-12-11","Goal shortfall"])expect(fold.textContent).toContain(t);
  expect(container.textContent).not.toMatch(/\b(sell|buy|switch now)\b|because of|caused by|due to|as a result of|led to/i);
 });
 it("shows the same ladder picture, highlights the steps in play, and explains disabled steps in words",async()=>{
  mockFetch(answer());const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  fireEvent.click(screen.getByRole("button",{name:/Show me/}));await screen.findByText(raise.headline);
  expect(container.querySelectorAll("ol.coach-ladder li").length).toBe(7);
  expect(container.querySelector("ol.coach-ladder li.on b")!.textContent).toBe("2");
  expect(container.querySelector("ol.coach-ladder li.s-off b")!.textContent).toBe("7");
  expect(container.textContent).toContain("Step 4, Pause SIP: Add your numbers to see this.");
  expect(container.textContent).toContain("Step 7, Worth reviewing a move: tax cannot be estimated for funds yet");
 });
 it("tells the cards which fund moves were crowded out",async()=>{
  mockFetch(answer());const seen:{codes:string[];note:string}[]=[];
  render(<CoachWhatIf summary={summary} diversification={diversification} onCapped={(codes,note)=>seen.push({codes,note})}/>);
  openReport("Type your numbers");
  fireEvent.click(screen.getByRole("button",{name:/Show me/}));await screen.findByText(raise.headline);
  expect(seen).toEqual([{codes:["100003"],note:"Also noticed. We will look at this again at your next review."}]);
 });
 it("shows before and after mix pictures for a mix step, inside the fold",async()=>{
  mockFetch(answer([mixMove]));const {container}=render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  fireEvent.click(screen.getByRole("button",{name:/Show me/}));await screen.findByText(mixMove.headline);
  const fold=numbersFold();
  expect(fold.querySelectorAll("[role='img']").length).toBe(2);
  expect(fold.textContent).toContain("Nothing is redeemed and no growth is assumed");
  const clone=container.cloneNode(true) as HTMLElement;clone.querySelectorAll("dialog").forEach(d=>d.remove());
  expect(clone.textContent).not.toContain("Nothing is redeemed");
 });
 it("sends nothing when a box holds something that is not a plain number",async()=>{
  mockFetch(answer());render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  type(/Money you can put into investments/,"20,000 rupees");
  openReport("Type your numbers");
  fireEvent.click(screen.getByRole("button",{name:/Show me/}));
  expect((await screen.findByRole("alert")).textContent).toContain("plain numbers");
  expect(post()).toBeUndefined();
 });
 it("says nothing was saved when the answer cannot be worked out",async()=>{
  mockFetch("fail");render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  fireEvent.click(screen.getByRole("button",{name:/Show me/}));
  expect((await screen.findByRole("alert")).textContent).toContain("Nothing was saved");
 });
 it("forgets everything when the panel is closed",async()=>{
  mockFetch(answer());render(<CoachWhatIf summary={summary} diversification={diversification}/>);
  openReport("Type your numbers");
  type(/Money you can put into investments/,"20000");
  fireEvent.click(screen.getByRole("button",{name:"Close report"}));
  openReport("Type your numbers");
  expect((screen.getByLabelText(/Money you can put into investments/) as HTMLInputElement).value).toBe("");
 });
});
