import {it,expect} from "vitest";
import {floatingLoanScenario,protectionNeed} from "./protectionPlanning";
import {emptyLedger,validate} from "./ledger";
it("conserves repayment principal through a rate reset",()=>{
 const x={principal:100000,months:12,initialBps:0,resets:[{month:2,annualBps:1200}],mode:"Keep term" as const};
 const r=floatingLoanScenario(x);expect(r.status).toBe("Repaid");expect(r.total-r.interest).toBe(x.principal);
 expect(r.rows[1].annualBps).toBe(1200);expect(r.rows[1].payment).toBeGreaterThan(r.rows[0].payment);
 expect(()=>floatingLoanScenario({...x,resets:[...x.resets,...x.resets]})).toThrow();
 expect(floatingLoanScenario({principal:100000,months:480,initialBps:0,resets:[{month:2,annualBps:4000}],mode:"Keep payment"}).status).toBe("Payment does not cover interest");
});
it("uses only explicitly selected current term policies and no inferred cover",()=>{
 const id="00000000-0000-4000-8000-000000000001",l=validate({...emptyLedger(),policies:[{id,kind:"Term life",coverage:100000,premium:1000,renewalOn:"2027-01-01",frequency:"Yearly"}]});
 const x={monthlySupport:10000,supportMonths:24,oneTimeNeeds:50000,accessibleAssets:40000,confirmedPolicyIds:[id],confirmed:true};
 expect(protectionNeed(l,"2026-11-30",x)).toMatchObject({need:290000,cover:100000,gap:150000,premiumAnnual:1000});
 expect(()=>protectionNeed(l,"2027-02-01",x)).toThrow();expect(()=>protectionNeed(l,"2026-11-30",{...x,confirmedPolicyIds:[id,id]})).toThrow();
});