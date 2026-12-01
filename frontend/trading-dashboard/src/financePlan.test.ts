import {expect,it} from "vitest";
import {financePlan,planTitle} from "./financePlan";
const now="2026-11-30";
it("plans multiple domains in a single request with typed tools",()=>{
 const plan=financePlan("Review my investments and taxes and my expenses",now);
 expect(plan).toEqual([{kind:"intent",intent:"investments"},{kind:"intent",intent:"tax"},{kind:"intent",intent:"expenses"}]);
 expect(planTitle(plan!)).toBe("Investment review · Tax review · Expense review");
});
it("keeps explicit single-tool follow-ups and refuses unrecognized clauses",()=>{
 const first=financePlan("How much did I spend on food this month?",now);
 if(first?.[0].kind!=="tool")throw Error("Expected a typed tool");
 expect(financePlan("What about last month?",now,first[0].request)).toEqual([{kind:"tool",request:{kind:"tools",queries:[{tool:"spending",month:"2026-10",category:"Food"}]}}]);
 expect(financePlan("Review my expenses and transfer money",now)).toBeNull();
 expect(financePlan("Review my taxes and send to a@example.com",now)).toBeNull();
 expect(financePlan("Review my taxes and taxes",now)).toEqual([{kind:"intent",intent:"tax"}]);
});

it("recognizes compound purchase, EMI and SIP questions without arbitrary dispatch",()=>{
 expect(financePlan("Can I afford a 12 lakh car while paying EMIs and continuing my SIPs?",now)).toEqual([{kind:"tool",request:{kind:"afford",paise:120000000}}]);
 expect(financePlan("Can I afford a car while paying EMIs and continuing my SIPs?",now)).toEqual([{kind:"tool",request:{kind:"afford",paise:null}}]);
 expect(financePlan("Can I afford a car while paying EMIs and continuing my SIPs and send money",now)).toBeNull();
});
