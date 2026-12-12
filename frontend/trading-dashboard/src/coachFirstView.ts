/** CO-20: what the first view of a coach card or panel may hold. "First view" is everything outside optional reports.
 * One named constant so the limits live in one place. Raising a number here makes `coachFirstView.test.tsx` fail on purpose:
 * the test pins these values, so a relaxed limit cannot pass unnoticed. */
export const FIRST_VIEW_LIMITS={
 tags:1,                 // one status tag
 headlineSentences:1,    // one sentence saying how the fund is doing
 pictures:1,             // one picture: the period bars or the step ladder, never both
 nextStepSentences:1,    // one sentence saying what to do next
 dates:1,                // one date, the next check
 tables:0,
 percentOrRupeeSigns:0,  // no figure carrying a % or ₹ sign
 textLines:8             // text blocks outside the picture
} as const;

const PICTURES="ol.coach-periods, .coach-ladder-box, ol.coach-ladder, ol.coach-home-bar, [role='img']";
const BLOCK=new Set(["P","LI","UL","OL","DIV","HEADER","SECTION","ARTICLE","H1","H2","H3","H4","H5","H6","SMALL","BUTTON","LABEL","FIELDSET","LEGEND","FORM","SUMMARY"]);

export function withoutDetails(root:HTMLElement):HTMLElement{
 const clone=root.cloneNode(true) as HTMLElement;
 clone.querySelectorAll("details, .atlas-report-entry").forEach(d=>d.remove());
 return clone;
}
const insidePicture=(el:Element)=>!!el.parentElement?.closest(PICTURES);
export type Measure={tags:number;headlineSentences:number;pictures:number;nextStepSentences:number;dates:number;tables:number;percentOrRupeeSigns:number;textLines:number};

export function measure(root:HTMLElement):Measure{
 const first=withoutDetails(root);
 const pictures=[...first.querySelectorAll(PICTURES)].filter(el=>!insidePicture(el)).length;
 const dates=(first.textContent!.match(/\d{4}-\d{2}-\d{2}/g)??[]).length;
 let signs=0;
 const scan=(text:string)=>{signs+=(text.match(/[%₹]/g)??[]).length;};
 scan(first.textContent!);
 first.querySelectorAll("*").forEach(el=>{for(const a of ["aria-label","title","alt"])scan(el.getAttribute(a)??"");});
 first.querySelectorAll(PICTURES).forEach(el=>el.remove());
 const lines:string[]=[];let cur="";
 const flush=()=>{if(cur.trim())lines.push(cur.trim());cur="";};
 const walk=(n:Node)=>{
  if(n.nodeType===3){cur+=n.textContent;return;}
  if(n.nodeType!==1)return;
  const el=n as Element,block=BLOCK.has(el.tagName);
  if(block)flush();
  n.childNodes.forEach(walk);
  if(block)flush();
 };
 walk(first);
 return {tags:first.querySelectorAll(".coach-tag").length,headlineSentences:first.querySelectorAll("p.coach-why").length,pictures,
  nextStepSentences:first.querySelectorAll(".coach-move > p").length,dates,tables:first.querySelectorAll("table").length,
  percentOrRupeeSigns:signs,textLines:lines.length};
}
export function overLimit(m:Measure):string[]{
 return (Object.keys(FIRST_VIEW_LIMITS) as (keyof Measure)[]).filter(k=>m[k]>FIRST_VIEW_LIMITS[k]).map(k=>k+": "+m[k]+" > "+FIRST_VIEW_LIMITS[k]);
}

/** CO-23: the home summary. One sentence, one picture, at most three attention items, no table, no % or ₹, at most five text lines. */
export const HOME_FIRST_VIEW_LIMITS={sentences:1,pictures:1,attentionItems:3,tables:0,percentOrRupeeSigns:0,textLines:5} as const;
export type HomeMeasure={sentences:number;pictures:number;attentionItems:number;tables:number;percentOrRupeeSigns:number;textLines:number};
export function measureHome(root:HTMLElement):HomeMeasure{
 const base=measure(root),first=withoutDetails(root);
 return {sentences:first.querySelectorAll("p.coach-home-sentence").length,pictures:base.pictures,attentionItems:first.querySelectorAll("ul.coach-home-items > li").length,
  tables:base.tables,percentOrRupeeSigns:base.percentOrRupeeSigns,textLines:base.textLines};
}
export function homeOverLimit(m:HomeMeasure):string[]{
 return (Object.keys(HOME_FIRST_VIEW_LIMITS) as (keyof HomeMeasure)[]).filter(k=>m[k]>HOME_FIRST_VIEW_LIMITS[k]).map(k=>k+": "+m[k]+" > "+HOME_FIRST_VIEW_LIMITS[k]);
}

/** Stock detail keeps necessary position figures visible. Its research tools own the expanded view. */
export const STOCK_FIRST_VIEW_LIMITS={reasons:1,actions:1,priceCharts:1,tables:0,toolPanels:0} as const;
export function stockFirstView(root:HTMLElement){
 const first=withoutDetails(root);
 return {
  reasons:measure(first).headlineSentences,
  actions:first.querySelectorAll('[aria-label="Next best move"]').length,
  priceCharts:first.querySelectorAll('[aria-label="Historical closing prices"]').length,
  tables:first.querySelectorAll("table").length,
  toolPanels:first.querySelectorAll(".stock-coach-tool").length,
 };
}
