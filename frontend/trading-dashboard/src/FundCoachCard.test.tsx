/** @vitest-environment jsdom */
import {afterEach,describe,expect,it} from "vitest";
import {cleanup,render,screen} from "@testing-library/react";
import FundCoachCard,{type CoachCard} from "./FundCoachCard";

afterEach(cleanup);
const card=(over:Partial<CoachCard>={}):CoachCard=>({
 methodology:"COACH-1",
 health:{tag:"WATCH",headline:"Worth watching",why:"The last year has been weaker than similar funds."},
 periods:[
  {years:1,status:"COMPARED",band:"BEHIND_SIMILAR",fund_percent:4.2,peer_median_percent:9.1,beats_count:2,peer_count:10,cohort_size:11},
  {years:3,status:"COMPARED",band:"AHEAD_OF_SIMILAR",fund_percent:15,peer_median_percent:12,beats_count:8,peer_count:10,cohort_size:11},
  {years:5,status:"NOT_ENOUGH_HISTORY"}],
 root_cause:{status:"NOT_IDENTIFIED",text:"We have not checked fund-house news yet."},
 next_move:{move:"KEEP_AND_REVIEW",text:"No change now. We will check again in 3 months.",review_on:"2027-03-11",what_would_change_our_view:"Weakness that lasts across two reviews."},
 confidence:{facts:{level:"MEDIUM",periods_compared:2,smallest_group:11},outcome:"Future results are uncertain."},
 notice:"Research and education, not personalised investment advice.",
 ...over});

describe("fund coach card",()=>{
 it("shows the tag, a plain next step and honest gaps without leading with numbers",()=>{
  render(<FundCoachCard card={card()}/>);
  expect(screen.getByText("Worth watching")).toBeTruthy();
  expect(screen.getByText("Ahead of 8 of 10 similar funds")).toBeTruthy();
  expect(screen.getByText("Not enough history yet")).toBeTruthy();
  expect(screen.getByText("No change now. We will check again in 3 months.")).toBeTruthy();
  expect(screen.getByText("Next check: 2027-03-11")).toBeTruthy();
  expect(screen.queryByText(/sell/i)).toBeNull();
 });
 it("keeps the numbers inside a collapsed details element",()=>{
  const {container}=render(<FundCoachCard card={card()}/>);
  const details=container.querySelector("details")!;
  expect(details.open).toBe(false);
  expect(details.textContent).toContain("+4.20%");
 });
 it("falls back to a neutral tag for an unknown tag instead of crashing",()=>{
  render(<FundCoachCard card={card({health:{tag:"UNKNOWN" as never,headline:"Too early to judge",why:"Not enough history."}})}/>);
  expect(screen.getByText("Too early to judge")).toBeTruthy();
 });
 it("states survivorship only inside the numbers fold and only when counts exist",()=>{
  const base=card();
  const withCounts=card({periods:base.periods.map(p=>p.years===3?{...p,existed_at_start_count:13,no_longer_listed_count:3}:p)});
  const {container}=render(<FundCoachCard card={withCounts}/>);
  const details=container.querySelector("details")!;
  expect(details.textContent).not.toMatch(/closed or merged/);
  expect(details.textContent).toContain("3 years ago: 13 similar funds existed. At least 3 are no longer listed. They are not ranked.");
  expect(container.querySelector("section > ul[aria-label]")).toBeNull();   // not on the first screen
 });
 it("calls a fund closed or merged only when the owner confirmed it",()=>{
  const base=card();
  const c=card({periods:base.periods.map(p=>p.years===3?{...p,existed_at_start_count:13,no_longer_listed_count:3,confirmed_closed_or_merged_count:1}:p)});
  const {container}=render(<FundCoachCard card={c}/>);
  expect(container.querySelector("details")!.textContent).toContain("At least 3 are no longer listed. 1 of them is confirmed closed or merged. They are not ranked.");
 });
 it("adds the unknown-plan count only inside the numbers fold and only when above zero",()=>{
  const base=card();
  const mk=(n:number)=>card({periods:base.periods.map(p=>p.years===3?{...p,existed_at_start_count:13,no_longer_listed_count:3,unplaced_no_longer_listed_count:n}:p)});
  const {container,unmount}=render(<FundCoachCard card={mk(40)}/>);
  expect(container.querySelector("details")!.textContent).toContain("Another 40 schemes in this category are also no longer listed. AMFI did not say whether they were Direct or Regular, so we can't tell if they're comparable.");
  expect(container.querySelector("p.coach-why")!.textContent).not.toMatch(/Another/);
  unmount();
  expect(render(<FundCoachCard card={mk(0)}/>).container.textContent).not.toMatch(/Another/);
 });
 it("shows no survivorship line and invents nothing without counts",()=>{
  const {container}=render(<FundCoachCard card={card()}/>);
  expect(container.textContent).not.toMatch(/no longer listed|closed or merged/);
 });
});
