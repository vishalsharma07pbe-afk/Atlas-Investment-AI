import type {CSSProperties} from "react";
import lavenderHero from "./reference-art/lavender-hero.webp";
import lavenderRibbon from "./reference-art/lavender-ribbon.webp";
import lavenderReference from "./reference-art/lavender-reference.webp";
import peachHero from "./reference-art/peach-hero.webp";
import peachRibbon from "./reference-art/peach-ribbon.webp";
import peachReference from "./reference-art/peach-reference.webp";
import orbitHero from "./reference-art/orbit-hero.webp";
import orbitRibbon from "./reference-art/orbit-ribbon.webp";
import orbitReference from "./reference-art/orbit-reference.webp";
import electricHero from "./reference-art/electric-hero.webp";
import electricRibbon from "./reference-art/electric-ribbon.webp";
import electricReference from "./reference-art/electric-reference.webp";
import emeraldHero from "./reference-art/emerald-hero.webp";
import emeraldRibbon from "./reference-art/emerald-ribbon.webp";
import emeraldReference from "./reference-art/emerald-reference.webp";
import indigoHero from "./reference-art/indigo-hero.webp";
import indigoRibbon from "./reference-art/indigo-ribbon.webp";
import indigoReference from "./reference-art/indigo-reference.webp";
import goldHero from "./reference-art/gold-hero.webp";
import goldRibbon from "./reference-art/gold-ribbon.webp";
import goldReference from "./reference-art/gold-reference.webp";
import coralHero from "./reference-art/coral-hero.webp";
import coralRibbon from "./reference-art/coral-ribbon.webp";
import coralReference from "./reference-art/coral-reference.webp";
import sunsetHero from "./reference-art/sunset-hero.webp";
import sunsetRibbon from "./reference-art/sunset-ribbon.webp";
import sunsetReference from "./reference-art/sunset-reference.webp";
import jadeHero from "./reference-art/jade-hero.webp";
import jadeRibbon from "./reference-art/jade-ribbon.webp";
import jadeReference from "./reference-art/jade-reference.webp";
import magentaHero from "./reference-art/magenta-hero.webp";
import magentaRibbon from "./reference-art/magenta-ribbon.webp";
import magentaReference from "./reference-art/magenta-reference.webp";
import auroraHero from "./reference-art/aurora-hero.webp";
import auroraRibbon from "./reference-art/aurora-ribbon.webp";
import auroraReference from "./reference-art/aurora-reference.webp";
import darkHero from "./reference-art/dark-hero.webp";
import darkRibbon from "./reference-art/dark-ribbon.webp";
import darkReference from "./reference-art/dark-reference.webp";
import lightHero from "./reference-art/light-hero.webp";
import lightRibbon from "./reference-art/light-ribbon.webp";
import lightReference from "./reference-art/light-reference.webp";

// The 12 approved concept palettes plus the original two. Auto is a preference,
// not a fifteenth palette. Financial up/down colors stay semantically distinct.
export const paletteIds=["dark","light","lavender","peach","orbit","electric","emerald","indigo","gold","coral","sunset","jade","magenta","aurora"] as const;
export type PaletteId=typeof paletteIds[number];
export type AtlasTheme=PaletteId|"system";
type Palette={name:string;mode:"dark"|"light";base:string;surface:string;ink:string;muted:string;primary:string;secondary:string;tertiary:string};
export const palettes:Record<PaletteId,Palette>={
 dark:{name:"Original Dark",mode:"dark",base:"#0b1228",surface:"#16213d",ink:"#f5f7ff",muted:"#aeb9d0",primary:"#9765f2",secondary:"#3568e9",tertiary:"#5ddbf7"},
 light:{name:"Original Light",mode:"light",base:"#f3f6ff",surface:"#fcfdff",ink:"#10152a",muted:"#414b68",primary:"#8671e9",secondary:"#aab9f5",tertiary:"#75b5e9"},
 lavender:{name:"Lavender Cloud",mode:"light",base:"#f3f2fc",surface:"#f9f8ff",ink:"#201b40",muted:"#595273",primary:"#9d71ed",secondary:"#c59bfa",tertiary:"#82bbf2"},
 peach:{name:"Peach Serenity",mode:"light",base:"#fff1e5",surface:"#fff8f0",ink:"#35231f",muted:"#68524c",primary:"#f37e53",secondary:"#fdb36c",tertiary:"#52b8a9"},
 orbit:{name:"Midnight Orbit",mode:"dark",base:"#0a142c",surface:"#17264a",ink:"#f4f6ff",muted:"#aebbdc",primary:"#995ff7",secondary:"#3ebbfc",tertiary:"#4fdefa"},
 electric:{name:"Electric Prism",mode:"dark",base:"#0c1028",surface:"#192344",ink:"#f4f2ff",muted:"#c1b8dd",primary:"#8a3dfa",secondary:"#32d9fa",tertiary:"#f662c6"},
 emerald:{name:"Emerald Graphite",mode:"dark",base:"#021b20",surface:"#093239",ink:"#eafcf7",muted:"#9ccdc2",primary:"#20f6a2",secondary:"#00dfc6",tertiary:"#36a7f9"},
 indigo:{name:"Indigo Nebula",mode:"dark",base:"#0a112a",surface:"#172342",ink:"#f0f1ff",muted:"#b6bce0",primary:"#9361f3",secondary:"#3a7cfd",tertiary:"#51ecff"},
 gold:{name:"Midnight Gold",mode:"dark",base:"#160f11",surface:"#2c2121",ink:"#fff6e7",muted:"#cebb9f",primary:"#ffbb4b",secondary:"#e19e50",tertiary:"#ffd990"},
 coral:{name:"Coral Quartz",mode:"dark",base:"#12182c",surface:"#25253e",ink:"#fff2f8",muted:"#d6b9ce",primary:"#f76781",secondary:"#fc9070",tertiary:"#a892f9"},
 sunset:{name:"Sunset Ember",mode:"dark",base:"#21151d",surface:"#34272b",ink:"#fff2e9",muted:"#d6b5ae",primary:"#f68051",secondary:"#febe60",tertiary:"#f65f9d"},
 jade:{name:"Jade Forest",mode:"dark",base:"#051e20",surface:"#143437",ink:"#f0fff6",muted:"#afd1c1",primary:"#4ae89e",secondary:"#16c2d4",tertiary:"#98f6cb"},
 magenta:{name:"Cyber Magenta",mode:"dark",base:"#160f30",surface:"#2a2248",ink:"#fff0ff",muted:"#d4b9de",primary:"#f14ae2",secondary:"#44ceff",tertiary:"#a172fd"},
 aurora:{name:"Blue Violet Aurora",mode:"dark",base:"#101b32",surface:"#1d2b48",ink:"#f1f4ff",muted:"#b8c4e3",primary:"#a27dff",secondary:"#2fa7f0",tertiary:"#66e6ea"}
};
export const referenceArt = {
 lavender:{hero:lavenderHero,ribbon:lavenderRibbon,preview:lavenderReference,layout:"rail",heroSide:"right",actions:"pills"},
 peach:{hero:peachHero,ribbon:peachRibbon,preview:peachReference,layout:"rail",heroSide:"right",actions:"pills"},
 orbit:{hero:orbitHero,ribbon:orbitRibbon,preview:orbitReference,layout:"wide",heroSide:"left",actions:"tiles"},
 electric:{hero:electricHero,ribbon:electricRibbon,preview:electricReference,layout:"rail",heroSide:"right",actions:"pills"},
 emerald:{hero:emeraldHero,ribbon:emeraldRibbon,preview:emeraldReference,layout:"wide",heroSide:"left",actions:"tiles"},
 indigo:{hero:indigoHero,ribbon:indigoRibbon,preview:indigoReference,layout:"wide",heroSide:"right",actions:"tiles"},
 gold:{hero:goldHero,ribbon:goldRibbon,preview:goldReference,layout:"wide",heroSide:"right",actions:"tiles"},
 coral:{hero:coralHero,ribbon:coralRibbon,preview:coralReference,layout:"rail",heroSide:"right",actions:"tiles"},
 sunset:{hero:sunsetHero,ribbon:sunsetRibbon,preview:sunsetReference,layout:"rail",heroSide:"right",actions:"tiles"},
 jade:{hero:jadeHero,ribbon:jadeRibbon,preview:jadeReference,layout:"rail",heroSide:"right",actions:"tiles"},
 magenta:{hero:magentaHero,ribbon:magentaRibbon,preview:magentaReference,layout:"rail",heroSide:"right",actions:"tiles"},
 aurora:{hero:auroraHero,ribbon:auroraRibbon,preview:auroraReference,layout:"rail",heroSide:"right",actions:"pills"},
 dark:{hero:darkHero,ribbon:darkRibbon,preview:darkReference,layout:"rail",heroSide:"left",actions:"pills"},
 light:{hero:lightHero,ribbon:lightRibbon,preview:lightReference,layout:"rail",heroSide:"right",actions:"pills"}
} as const;
export function referenceFor(theme:AtlasTheme){return theme==="system"?referenceArt.dark:referenceArt[theme];}
export function referenceTitle(theme:AtlasTheme){const hour=new Date().getHours(),greeting=hour<12?"Good morning":hour<17?"Good afternoon":"Good evening";return ["system","dark","light","lavender","peach","electric","indigo","aurora"].includes(theme)?greeting:theme==="jade"?"How can I help you today?":"ATLAS Personal AI";}
export const allThemes:readonly AtlasTheme[]=["system",...paletteIds];
export function isTheme(value:unknown):value is AtlasTheme{return typeof value==="string"&&(allThemes as readonly string[]).includes(value);}
export function readAtlasTheme(value:unknown):AtlasTheme{return isTheme(value)?value:"system";}
export function baseTheme(theme:AtlasTheme):"system"|"dark"|"light"{return theme==="system"?"system":palettes[theme].mode;}
export function themeLabel(theme:AtlasTheme){return theme==="system"?"Auto · system":palettes[theme].name;}
function rgb(hex:string){return [1,3,5].map(n=>parseInt(hex.slice(n,n+2),16)).join(", ");}
export function themeVariables(theme:AtlasTheme):CSSProperties{
 if(theme==="system")return {};
 const p=palettes[theme],light=p.mode==="light",border=light?"rgba(80,60,75,.14)":"rgba(180,200,255,.24)",art=referenceFor(theme);
 const field=light?"rgba(255,255,255,.79)":"rgba("+rgb(p.surface)+",.72)";
 return {"--atlas-hero":`url("${art.hero}")`,"--atlas-ribbon":`url("${art.ribbon}")`,"--atlas-active-text":theme==="peach"?"#fff":light?"#24172c":(["emerald","jade","gold"].includes(theme)?"#07151a":"#fff"),"--canvas-base":p.base,"--panel-rgb":rgb(p.surface),"--ink":p.ink,"--ink-soft":p.muted,"--ink-muted":p.muted,"--accent":p.primary,"--accent-2":p.secondary,"--blue":p.tertiary,"--field":field,"--field-border":border,"--glass-border":border,"--row-line":border,"--overlay-surface":p.surface,"--overlay-border":border,"--finance-shell":p.base,"--finance-text":p.ink,"--finance-border":border,"--pf-bg":p.base,"--pf-surface":p.surface,"--pf-text":p.ink,"--pf-muted":p.muted,"--pf-border":border,"--pf-control":field,"--pf-link":light?(theme==="peach"?"#bc4b28":"#6551bf"):p.primary,"--pf-focus":p.primary,"--pf-accent":light?(theme==="peach"?"#bc4b28":"#6551bf"):p.secondary,"--pf-track":border,"--atlas-primary":p.primary,"--atlas-secondary":p.secondary,"--atlas-tertiary":p.tertiary} as CSSProperties;
}
