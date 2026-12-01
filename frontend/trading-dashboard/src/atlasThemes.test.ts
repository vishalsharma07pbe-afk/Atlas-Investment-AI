import {expect,it} from "vitest";
import {paletteIds,palettes,allThemes,baseTheme,readAtlasTheme,themeVariables} from "./atlasThemes";
import {frameControl} from "./financeOverlayProtocol";
it("provides exactly fourteen palettes plus system preference",()=>{
 expect(paletteIds).toHaveLength(14);expect(new Set(paletteIds).size).toBe(14);
 expect(allThemes).toHaveLength(15);expect(readAtlasTheme("bad")).toBe("system");
 for(const id of paletteIds){expect(baseTheme(id)).toBe(palettes[id].mode);expect(frameControl({type:"atlas:finance:display",visible:true,theme:id})?.theme).toBe(id);}
 expect(frameControl({type:"atlas:finance:display",visible:true,theme:"https://evil.test"})).toBeNull();
});
it("shares custom palette variables between terminal and financial vault without changing legacy themes",()=>{
 expect(themeVariables("dark")).toEqual({});expect(themeVariables("light")).toEqual({});expect(themeVariables("system")).toEqual({});
 for(const id of paletteIds.slice(2)){const v=themeVariables(id) as Record<string,string>;expect(v["--canvas-base"]).toBe(v["--pf-bg"]);expect(v["--ink"]).toBe(v["--pf-text"]);expect(v["--finance-shell"]).toBe(v["--pf-bg"]);expect(v["--accent"]).toBe(palettes[id].primary);}
});
