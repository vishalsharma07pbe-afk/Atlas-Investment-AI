import {expect,it} from "vitest";
import {safePlannerWords,checkedModelPlan} from "./financeModel";
it("only releases limited financial words, never arbitrary private details",()=>{
 expect(safePlannerWords("Could you give me a breakdown of my expenses?")).toBe("could you give me a breakdown of my expenses");
 for(const q of ["my salary is 50000","account ABCDE1234F","a@example.com","send money","review my secret notes","review\nmy expenses"])expect(safePlannerWords(q)).toBeNull();
});
it("validates bounded read-only tool output before dispatch",()=>{
 const q={tool:"spending",month:"2026-11",category:"Food"};
 expect(checkedModelPlan({routes:[q,q]}, "2026-11-30")).toEqual([{kind:"tool",request:{kind:"tools",queries:[q]}}]);
 expect(checkedModelPlan({routes:[]},"2026-11-30")).toEqual([]);
 for(const routes of [[{...q,tool:"execute"}],[{...q,month:"2026-12"}],[{...q,url:"https://example.test"}],[null]])expect(()=>checkedModelPlan({routes},"2026-11-30")).toThrow();
});
