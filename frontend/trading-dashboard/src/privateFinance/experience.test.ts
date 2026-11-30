import {it,expect} from "vitest";
import {navigationGroups,workspaceMatches,readTheme} from "./experience";
import {workspaceTitles} from "./workspace";
it("covers all stable workspace routes exactly once and only searches static feature aliases",()=>{
 const ids=navigationGroups.flatMap(g=>[...g.items]);expect(new Set(ids).size).toBe(ids.length);expect(ids.sort()).toEqual(Object.keys(workspaceTitles).sort());
 expect(workspaceMatches("tax property")).toEqual(["pf-guidance"]);expect(workspaceMatches("backup")).toEqual(["pf-vault"]);expect(workspaceMatches("123456789")).toEqual([]);expect(workspaceMatches("")).toEqual([]);
 expect(readTheme("dark")).toBe("dark");expect(readTheme("unknown")).toBe("system");
});
