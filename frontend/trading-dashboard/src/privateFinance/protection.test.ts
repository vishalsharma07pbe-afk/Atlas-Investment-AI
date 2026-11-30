import {describe,it,expect} from "vitest";
import {emptyLedger,validate,summarize} from "./ledger";
import {protectionOverview,validatePolicies} from "./protection";
import {wealth} from "./planning";
import {doctor} from "./operations";
const id=(n:number)=>"00000000-0000-4000-8000-"+String(n).padStart(12,"0");
describe("typed protection records",()=>{
 it("tracks insurance renewal without adding cover to wealth",()=>{
 const p={id:id(1),kind:"Health",coverage:50000000,premium:120000,renewalOn:"2025-04-10",frequency:"Yearly"};
 const l=validate({...emptyLedger(),policies:[p]});
 expect(protectionOverview(l,"2025-04-01")).toMatchObject({monthlyPremium:10000,duePolicies:1});
 expect(wealth(l.assets,summarize(l,"2025-04").balances).recordedNet).toBe(0);
 expect(doctor(l,"2025-04-01").alerts.some(a=>a.label.includes("Insurance"))).toBe(true);
 expect(()=>validatePolicies([{...p,policyNumber:"private"}])).toThrow();
 });
 it("reuses existing debt without double counting and rejects identity fields",()=>{
 const a={id:id(2),kind:"Other debt",valuePaise:1200000,valuedOn:"2025-01-01",maturityOn:null,loanTerms:{kind:"Home",annualBps:0,months:12,nextDue:"2025-04-05"}};
 const l=validate({...emptyLedger(),assets:[a]});
 expect(protectionOverview(l,"2025-04-01")).toMatchObject({debt:1200000,monthlyLoan:100000,dueLoans:1});
 expect(wealth(l.assets,summarize(l,"2025-04").balances).recordedNet).toBe(-1200000);
 expect(()=>validate({...l,assets:[{...a,loanTerms:{...a.loanTerms,lender:"private"}}]})).toThrow();
 expect(()=>validate({...l,assets:[{...a,kind:"Property"}]})).toThrow();
 });
});
