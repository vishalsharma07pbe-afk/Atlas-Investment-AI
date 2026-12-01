import type {CSSProperties} from "react";

// The 12 approved concept palettes plus the original two. Auto is a preference,
// not a fifteenth palette. Financial up/down colors stay semantically distinct.
export const paletteIds=["dark","light","lavender","peach","orbit","electric","emerald","indigo","gold","coral","sunset","jade","magenta","aurora"] as const;
export type PaletteId=typeof paletteIds[number];
export type AtlasTheme=PaletteId|"system";
type Palette={name:string;mode:"dark"|"light";base:string;surface:string;ink:string;muted:string;primary:string;secondary:string;tertiary:string};
export const palettes:Record<PaletteId,Palette>={
 dark:{name:"Original Dark",mode:"dark",base:"#060815",surface:"#091125",ink:"#f5f7ff",muted:"#aeb9d0",primary:"#77f5cf",secondary:"#9a8cff",tertiary:"#54a7ff"},
 light:{name:"Original Light",mode:"light",base:"#eef3ff",surface:"#f6f9ff",ink:"#10152a",muted:"#414b68",primary:"#087d69",secondary:"#5b43db",tertiary:"#176fce"},
 lavender:{name:"Lavender Cloud",mode:"light",base:"#eeedf9",surface:"#fbfaff",ink:"#201b40",muted:"#595273",primary:"#6744c7",secondary:"#8855c8",tertiary:"#256bb1"},
 peach:{name:"Peach Serenity",mode:"light",base:"#fff1e7",surface:"#fffbf6",ink:"#422923",muted:"#74584e",primary:"#b54427",secondary:"#a54865",tertiary:"#08786d"},
 orbit:{name:"Midnight Orbit",mode:"dark",base:"#070b20",surface:"#111a35",ink:"#f4f6ff",muted:"#aebbdc",primary:"#ac91ff",secondary:"#62b9ff",tertiary:"#41dfc6"},
 electric:{name:"Electric Prism",mode:"dark",base:"#07091c",surface:"#141338",ink:"#f4f2ff",muted:"#c1b8dd",primary:"#70dcff",secondary:"#c275ff",tertiary:"#ff82db"},
 emerald:{name:"Emerald Graphite",mode:"dark",base:"#051317",surface:"#0c2529",ink:"#eafcf7",muted:"#9ccdc2",primary:"#4bf0a4",secondary:"#63d9e4",tertiary:"#a7b8ff"},
 indigo:{name:"Indigo Nebula",mode:"dark",base:"#0b102b",surface:"#192142",ink:"#f0f1ff",muted:"#b6bce0",primary:"#a48bff",secondary:"#64a9ff",tertiary:"#9fe4fc"},
 gold:{name:"Midnight Gold",mode:"dark",base:"#100e0c",surface:"#251f1b",ink:"#fff6e7",muted:"#cebb9f",primary:"#ffc66c",secondary:"#e8a05d",tertiary:"#8bd0cf"},
 coral:{name:"Coral Quartz",mode:"dark",base:"#131126",surface:"#24233d",ink:"#fff2f8",muted:"#d6b9ce",primary:"#ff8c9f",secondary:"#bb9eff",tertiary:"#74d2f4"},
 sunset:{name:"Sunset Ember",mode:"dark",base:"#1a1017",surface:"#30222a",ink:"#fff2e9",muted:"#d6b5ae",primary:"#ffa068",secondary:"#fa86ac",tertiary:"#ffc968"},
 jade:{name:"Jade Forest",mode:"dark",base:"#061c19",surface:"#102c28",ink:"#f0fff6",muted:"#afd1c1",primary:"#6ff1a0",secondary:"#57e1cf",tertiary:"#d3ca80"},
 magenta:{name:"Cyber Magenta",mode:"dark",base:"#0e0c26",surface:"#23173a",ink:"#fff0ff",muted:"#d4b9de",primary:"#ff79d8",secondary:"#69ceff",tertiary:"#b19aff"},
 aurora:{name:"Blue Violet Aurora",mode:"dark",base:"#0b1026",surface:"#1a2240",ink:"#f1f4ff",muted:"#b8c4e3",primary:"#bc9aff",secondary:"#80b8ff",tertiary:"#74e9d0"}
};
export const allThemes:readonly AtlasTheme[]=["system",...paletteIds];
export function isTheme(value:unknown):value is AtlasTheme{return typeof value==="string"&&(allThemes as readonly string[]).includes(value);}
export function readAtlasTheme(value:unknown):AtlasTheme{return isTheme(value)?value:"system";}
export function baseTheme(theme:AtlasTheme):"system"|"dark"|"light"{return theme==="system"?"system":palettes[theme].mode;}
export function themeLabel(theme:AtlasTheme){return theme==="system"?"Auto · system":palettes[theme].name;}
function rgb(hex:string){return [1,3,5].map(n=>parseInt(hex.slice(n,n+2),16)).join(", ");}
export function themeVariables(theme:AtlasTheme):CSSProperties{
 if(theme==="system"||theme==="light"||theme==="dark")return {};
 const p=palettes[theme],light=p.mode==="light",border=light?"rgba(45,36,75,.20)":"rgba(180,200,255,.20)";
 const field=light?"rgba(255,255,255,.85)":"rgba("+rgb(p.base)+",.75)";
 return {"--canvas-base":p.base,"--panel-rgb":rgb(p.surface),"--ink":p.ink,"--ink-soft":p.muted,"--ink-muted":p.muted,"--accent":p.primary,"--accent-2":p.secondary,"--blue":p.tertiary,"--field":field,"--field-border":border,"--glass-border":border,"--row-line":border,"--overlay-surface":p.surface,"--overlay-border":border,"--finance-shell":p.base,"--finance-text":p.ink,"--finance-border":border,"--pf-bg":p.base,"--pf-surface":p.surface,"--pf-text":p.ink,"--pf-muted":p.muted,"--pf-border":border,"--pf-control":field,"--pf-link":p.primary,"--pf-focus":p.primary,"--pf-accent":light?p.primary:p.secondary,"--pf-track":border,"--atlas-primary":p.primary,"--atlas-secondary":p.secondary,"--atlas-tertiary":p.tertiary} as CSSProperties;
}
