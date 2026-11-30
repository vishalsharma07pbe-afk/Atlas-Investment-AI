import {it,expect} from "vitest";
import {emptyLedger,addEntries} from "./ledger";
import {applyImport} from "./ingestion";
import {hasUnresolvedFinancialReview,unresolvedFinancialReview} from "./financialReviewGate";
it("uses the same fail-closed pending and category review prerequisites for planning",()=>{
 const l=emptyLedger(),now="2025-05-01",id="00000000-0000-4000-8000-000000000001";
 expect(hasUnresolvedFinancialReview(l,now)).toBe(false);
 const entry={id,date:"2025-04-01",kind:"Expense",method:"Cash",paise:500,category:"Review"} as const;
 expect(unresolvedFinancialReview(addEntries(l,[entry]),now).categories).toBe(true);
 const pending=applyImport(l,{schema_version:2,currency:"INR",entries:[{...entry,source:"Sanitized statement",status:"Pending",confidence:"Reported"}]});
 expect(unresolvedFinancialReview(pending,now).pending).toBe(true);
});
