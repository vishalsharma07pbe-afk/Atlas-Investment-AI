import {it,expect} from "vitest";
import {routeQuestionPlan,localAnswerPlan} from "./localQuestions";
import {emptyLedger} from "./ledger";
const now="2026-11-30";
it("runs only bounded complete deterministic compound plans",()=>{
 const p=routeQuestionPlan("income last month and credit cards then financial health",now)!;
 expect(p.map(q=>q.tool)).toEqual(["income","cards","health"]);expect(p[0].month).toBe("2026-10");
 expect(localAnswerPlan(p,emptyLedger(),now)).toHaveLength(3);
 expect(routeQuestionPlan("income and export my accounts",now)).toBeNull();
 expect(routeQuestionPlan("income and wealth and debt and goals and budget",now)).toBeNull();
 expect(routeQuestionPlan("income and income",now)).toHaveLength(1);
});