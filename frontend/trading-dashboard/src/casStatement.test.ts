import {expect,it} from "vitest";
import {parseCasText} from "./casStatement";
const head="Consolidated Account Statement\nFolio No: PRIVATE-FOLIO\nScheme ISIN: INF000000001\n";
it("retains only reconciled public security identity and trade fields",()=>{
 const result=parseCasText(head+"01-Jan-2025 Purchase 1,000.00 10.000 100.00 10.000\n02-Feb-2025 Redemption (500.00) (5.000) 100.00 5.000","2026-12-10");
 expect(result.status).toBe("REVIEWABLE");expect(result.trades).toHaveLength(2);
 expect(JSON.stringify(result)).not.toContain("PRIVATE-FOLIO");expect(result.trades[1].type).toBe("SELL");
});
it("withholds unsupported cash events and duplicate identities",()=>{
 const trade="01-Jan-2025 Purchase 1000.00 10.000 100.00 10.000";
 for(const tail of ["\n02-Jan-2025 Stamp Duty 1.00","\n"+trade,"\nFolio No: OTHER\nScheme ISIN: INF000000001\n02-Jan-2025 Purchase 1000.00 10.000 100.00 10.000"]){
  const result=parseCasText(head+trade+tail,"2026-12-10");expect(result.status).toBe("WITHHELD");expect(result.trades).toEqual([]);
 }
});
it("rejects inconsistent arithmetic and future dates",()=>{
 for(const row of ["01-Jan-2025 Purchase 1001 10 100 10","01-Jan-2027 Purchase 1000 10 100 10","31-Feb-2025 Purchase 1000 10 100 10"]){
  expect(parseCasText(head+row,"2026-12-10").status).toBe("WITHHELD");
 }
});

it("rejects incomplete opening balances and discontinuous units",()=>{
 expect(parseCasText(head+"01-Jan-2025 Purchase 1000 10 100 20","2026-12-10").status).toBe("WITHHELD");
 expect(parseCasText(head+"01-Jan-2025 Purchase 1000 10 100 10\n02-Jan-2025 Redemption (500) (5) 100 6","2026-12-10").status).toBe("WITHHELD");
});
