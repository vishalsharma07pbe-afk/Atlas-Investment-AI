import {withoutDetails} from "./coachFirstView";

/** CO-21 and CO-22: plain-language checks for Layers 1 and 2 (everything outside a <details> fold).
 * One place for the limits so a relaxed value cannot slip in unseen: `coachLanguage.test.tsx` pins them. */
export const MAX_SENTENCE_WORDS=20;

/** The only specialist terms Layers 1 and 2 may use. Each one needs a tap-to-read note (see CoachTerms.tsx). */
export const TERMS=["similar funds","Riskometer","exit load","benchmark","SIP","category","no longer listed"] as const;
export type Term=typeof TERMS[number];

/** Words a beginner would not know and that have no note. They must not appear on Layers 1 and 2. */
export const JARGON:{word:string;caseSensitive?:boolean}[]=[
 {word:"NAV",caseSensitive:true},{word:"TRI",caseSensitive:true},{word:"CAGR",caseSensitive:true},{word:"XIRR",caseSensitive:true},
 {word:"AUM",caseSensitive:true},{word:"AMC",caseSensitive:true},{word:"ELSS",caseSensitive:true},{word:"STP",caseSensitive:true},{word:"SWP",caseSensitive:true},
 {word:"alpha",caseSensitive:true},{word:"beta",caseSensitive:true},{word:"drawdown"},{word:"quartile"},{word:"percentile"},{word:"cohort"},{word:"median"},{word:"peer"},{word:"peers"},
 {word:"rolling"},{word:"expense ratio"},{word:"tracking error"},{word:"redemption"},{word:"folio"},{word:"ISIN",caseSensitive:true},
 {word:"rung"},{word:"mandate"},{word:"stamp duty"},{word:"volatility"},{word:"sharpe"},{word:"annualised"},{word:"annualized"},{word:"units"}
];

const escape=(w:string)=>w.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
const wordRe=(w:string,caseSensitive=false)=>new RegExp("(?<![\\p{L}\\p{N}])"+escape(w)+"(?![\\p{L}\\p{N}])",caseSensitive?"u":"iu");

/** Terms from TERMS that appear in these strings. */
export function termsIn(strings:string[]):Term[]{
 const text=strings.join(" \n ");
 return TERMS.filter(t=>wordRe(t,t==="SIP").test(text));
}
export function jargonIn(text:string):string[]{
 return JARGON.filter(j=>wordRe(j.word,j.caseSensitive).test(text)).map(j=>j.word);
}

const BLOCK=new Set(["P","LI","UL","OL","DIV","HEADER","SECTION","ARTICLE","H1","H2","H3","H4","H5","H6","SMALL","BUTTON","LABEL","FIELDSET","LEGEND","FORM","SUMMARY","TR","TD","TH","DT","DD","DL"]);

/** Marks inside a picture (the dots of a scale, the numbers on the ladder). The picture's words come from its text alternative. */
const MARKS_ONLY="[role='img'], ol.coach-ladder";
/** Text lines of Layers 1 and 2, plus the text alternative of each picture. Every element edge is a space, so
 * neighbouring spans never fuse into one word; only block edges start a new line. */
export function layerText(root:HTMLElement):string[]{
 const first=withoutDetails(root);
 const lines:string[]=[];let cur="";
 const flush=()=>{if(cur.trim())lines.push(cur.replace(/\s+/g," ").trim());cur="";};
 const walk=(n:Node)=>{
  if(n.nodeType===3){cur+=n.textContent;return;}
  if(n.nodeType!==1)return;
  const el=n as Element,block=BLOCK.has(el.tagName);
  if(el.getAttribute("aria-hidden")==="true")return;
  if(el.matches(MARKS_ONLY)){const label=el.getAttribute("aria-label");if(label)lines.push(label);return;}
  if(block)flush();else cur+=" ";
  n.childNodes.forEach(walk);
  if(block)flush();else cur+=" ";
 };
 walk(first);
 return lines;
}

/** Sentences are cut at . ! ? followed by a space or the end. A date such as 2027-06-11 is one word. */
export function sentencesOf(lines:string[]):string[]{
 return lines.flatMap(l=>l.split(/(?<=[.!?])\s+/)).map(s=>s.trim()).filter(Boolean);
}
export const wordCount=(s:string)=>s.split(/\s+/).filter(w=>/[\p{L}\p{N}]/u.test(w)).length;

export function tooLong(root:HTMLElement):string[]{
 return sentencesOf(layerText(root)).filter(s=>wordCount(s)>MAX_SENTENCE_WORDS);
}
export function jargonUsed(root:HTMLElement):string[]{
 return [...new Set(layerText(root).flatMap(jargonIn))];
}

const PICTURE="[role='img'], ol.coach-ladder, ol.coach-periods, ol.coach-home-bar";
const NUMBER_ONLY=/^[\s\d.,+\-−–%₹:/()]*\d[\s\d.,+\-−–%₹:/()]*$/;
/** CO-21: lines on Layers 1 and 2 that hold nothing but a number (a bare number cell). A number must sit inside a
 * sentence, beside a word, or inside a picture that has a text alternative. */
export function bareNumbers(root:HTMLElement):string[]{
 return layerText(root).filter(l=>NUMBER_ONLY.test(l));
}
/** CO-21: every picture on Layers 1 and 2 carries words for people who cannot see it. */
export function picturesWithoutWords(root:HTMLElement):number{
 const first=withoutDetails(root);
 return [...first.querySelectorAll(PICTURE)].filter(el=>!(el.getAttribute("aria-label")??"").trim()&&!(el.textContent??"").replace(/\d/g,"").trim()).length;
}
