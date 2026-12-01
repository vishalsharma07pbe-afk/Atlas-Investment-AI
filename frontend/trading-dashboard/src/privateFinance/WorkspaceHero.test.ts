import {expect,it} from "vitest";
import {activityTarget} from "./WorkspaceHero";
it("routes each payment shortcut to a separate view",()=>{
 expect(["pf-transactions","pf-spending","pf-budgets","pf-wallets","pf-add-payment"].map(activityTarget)).toEqual(["transactions","spending","budgets","wallets","add"]);
 expect(activityTarget("pf-wealth")).toBeUndefined();
});
