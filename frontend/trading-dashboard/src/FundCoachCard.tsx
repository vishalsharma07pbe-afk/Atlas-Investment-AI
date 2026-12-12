import {ReportDialog} from "./WorkspaceUI";
import {finite,signed} from "./ResearchVisuals";
import CoachTerms from "./CoachTerms";
import GrowthLine,{type GrowthLineData} from "./GrowthLine";

export type CoachPeriod={years:number;status:string;band?:"AHEAD_OF_SIMILAR"|"IN_LINE_WITH_SIMILAR"|"BEHIND_SIMILAR";fund_percent?:number|null;peer_median_percent?:number;beats_count?:number;peer_count?:number;cohort_size?:number;no_longer_listed_count?:number;confirmed_closed_or_merged_count?:number;unplaced_no_longer_listed_count?:number;existed_at_start_count?:number};
export type CoachEvent={type:string;text:string;origin?:"AUTOMATIC"|"OWNER_ATTESTED";raises_watch?:boolean;before?:string;after?:string;detected_on:string;source:{name:string;url:string;document_date:string;previous_document_date?:string;effective_date?:string}};
export type CoachRung={rung:number;label:string;state:"CURRENT"|"NOT_NOW"|"NEEDS_YOUR_NUMBERS"|"OFF";reason?:string};
export type CoachMove={rung:number;headline:string;monthly_amount_up_to:string;costs:string[];do_nothing:string;what_would_change_our_view:string[];review_on:string;sources:{name:string;url?:string;date:string}[]};
export type CoachCard={
 methodology:string;
 health:{tag:"STRONG"|"STEADY"|"WATCH"|"FADING"|"TOO_EARLY";headline:string;why:string};
 periods:CoachPeriod[];
 root_cause:{status:string;text:string;caveat?:string};
 events?:CoachEvent[];
 next_move:{move:string;text:string;review_on:string;what_would_change_our_view:string};
 confidence:{facts:{level:"HIGH"|"MEDIUM"|"LOW";periods_compared:number;smallest_group:number};outcome:string};
 ladder?:{current:number;head:string;rungs:CoachRung[]};
 move?:CoachMove;
 why_no_change?:string;
 comparison_note?:string;
 growth_line?:GrowthLineData;
 notice:string;
};

export const TAGS:Record<CoachCard["health"]["tag"],{label:string;mark:string;className:string}>={
 STRONG:{label:"Strong",mark:"▲",className:"coach-strong"},
 STEADY:{label:"Steady",mark:"●",className:"coach-steady"},
 WATCH:{label:"Watch",mark:"◆",className:"coach-watch"},
 FADING:{label:"Closer look",mark:"▼",className:"coach-fading"},
 TOO_EARLY:{label:"Too early",mark:"…",className:"coach-early"}
};
const BANDS={
 BEHIND_SIMILAR:{slot:0,text:"Behind most similar funds"},
 IN_LINE_WITH_SIMILAR:{slot:1,text:"In line with similar funds"},
 AHEAD_OF_SIMILAR:{slot:2,text:"Ahead of most similar funds"}
} as const;
/** Every word the card adds on its own sits here. The rest comes from the server in one place (FundMoveRules). */
const TEXT={
 ladderTitle:"The steps we can suggest, gentlest first",
 ladderSays:(n:number,label:string)=>"This fund is at step "+n+" of 7: "+label+".",
 ladderSaysMany:(items:string[])=>"The steps in play are "+items.join(" and ")+".",
 stateMarks:{CURRENT:"●",NOT_NOW:"–",NEEDS_YOUR_NUMBERS:"?",OFF:"×"} as Record<CoachRung["state"],string>,
 stateWords:{CURRENT:"you are here",NOT_NOW:"not now",NEEDS_YOUR_NUMBERS:"needs your numbers",OFF:"off"} as Record<CoachRung["state"],string>,
 moveTitle:"The step we are looking at",upTo:"Up to Rs ",perMonth:" a month, into a fund you already hold.",
 costs:"Costs",doNothing:"If you do nothing",wouldChange:"What would change our view",sources:"Sources",
 noChange:"Why no change yet"
};
/** The one line under each period. Also the words the term notes are chosen from. */
function periodNote(p:CoachPeriod):string{
 const band=p.status==="COMPARED"&&p.band?BANDS[p.band]:null;
 if(!band)return p.status==="SMALL_COHORT"?"Too few similar funds to compare":"Not enough history yet";
 return finite(p.beats_count)&&finite(p.peer_count)?"Ahead of "+p.beats_count+" of "+p.peer_count+" similar funds":band.text;
}
const yearsLabel=(y:number)=>y===1?"1 year":y+" years";

/** The ladder picture and the same words under it. Used on each fund card and in the What if panel. */
export function CoachLadder({rungs,current}:{rungs:CoachRung[];current:number}){
 const highlighted=rungs.filter(r=>r.state==="CURRENT");
 const label=(n:number)=>rungs.find(r=>r.rung===n)?.label??"";
 return <div className="coach-ladder-box">
  <ol className="coach-ladder" aria-label={TEXT.ladderTitle}>
   {rungs.map(r=><li key={r.rung} className={(r.state==="CURRENT"?"on ":"")+"s-"+r.state.toLowerCase()} title={r.label+" ("+TEXT.stateWords[r.state]+")"} aria-current={r.state==="CURRENT"?"step":undefined}><b>{r.rung}</b><i aria-hidden="true">{TEXT.stateMarks[r.state]}</i><span className="coach-sr">{"Step "+r.rung+", "+r.label+": "+TEXT.stateWords[r.state]}</span></li>)}
  </ol>
  <p className="muted tiny">{highlighted.length>1?TEXT.ladderSaysMany(highlighted.map(r=>r.rung+" ("+r.label+")")):TEXT.ladderSays(current,label(current))}</p>
 </div>;
}

/** Layer 1: one tag, one picture, one next step. Numbers sit one tap away. */
export default function FundCoachCard({card,capped}:{card:CoachCard;capped?:string}){
 const tag=TAGS[card.health.tag]??TAGS.TOO_EARLY;
 return <section className={"coach-card "+tag.className} aria-label="Coach summary">
  <header><span className="coach-tag"><b aria-hidden="true">{tag.mark}</b> {tag.label}</span><strong>{card.health.headline}</strong></header>
  <p className="coach-why">{card.health.why}</p>
  <ol className="coach-periods" aria-label="How this fund compares with similar funds">
   {card.periods.map(p=>{
    const band=p.status==="COMPARED"&&p.band?BANDS[p.band]:null;
    return <li key={p.years}>
     <span className="coach-year">{yearsLabel(p.years)}</span>
     {band?<>
      <span className="coach-scale" role="img" aria-label={band.text}>{[0,1,2].map(i=><i key={i} className={i===band.slot?"on":""}/>)}</span>
      <span className="coach-note">{periodNote(p)}</span>
     </>:<span className="coach-note muted">{periodNote(p)}</span>}
    </li>;
   })}
  </ol>
  <div className="coach-move"><strong>Next step</strong><p>{capped??card.next_move.text}</p><small>Next check: {card.next_move.review_on}</small></div>
  <p className="coach-confidence">Facts behind this: <b>{card.confidence.facts.level.toLowerCase()}</b> confidence.</p>
  <ReportDialog title={<>See the numbers</>}>
   {card.ladder&&<CoachLadder rungs={card.ladder.rungs} current={card.ladder.current}/>}
   <GrowthLine line={card.growth_line}/>
   <table><thead><tr><th>Period</th><th>This fund (yearly)</th><th>Similar funds, middle</th></tr></thead>
    <tbody>{card.periods.filter(p=>p.status==="COMPARED").map(p=><tr key={p.years}><td>{yearsLabel(p.years)}</td><td>{signed(p.fund_percent)}</td><td>{signed(p.peer_median_percent)}</td></tr>)}</tbody></table>
   {card.periods.some(p=>finite(p.existed_at_start_count))&&<ul className="muted tiny" aria-label="Funds that are no longer listed">
    {card.periods.filter(p=>finite(p.existed_at_start_count)&&finite(p.no_longer_listed_count)).map(p=><li key={p.years}>{yearsLabel(p.years)} ago: {p.existed_at_start_count} similar funds existed. At least {p.no_longer_listed_count} {p.no_longer_listed_count===1?"is":"are"} no longer listed.{finite(p.confirmed_closed_or_merged_count)&&p.confirmed_closed_or_merged_count>0?` ${p.confirmed_closed_or_merged_count} of ${p.confirmed_closed_or_merged_count===1?"them is":"them are"} confirmed closed or merged.`:""} They are not ranked.{finite(p.unplaced_no_longer_listed_count)&&p.unplaced_no_longer_listed_count>0?` Another ${p.unplaced_no_longer_listed_count} ${p.unplaced_no_longer_listed_count===1?"scheme in this category is":"schemes in this category are"} also no longer listed. AMFI did not say whether they were Direct or Regular, so we can't tell if they're comparable.`:""}</li>)}
   </ul>}
   {card.ladder&&<ul className="muted tiny" aria-label={TEXT.ladderTitle}>
    {card.ladder.rungs.map(r=><li key={r.rung}>Step {r.rung}, {r.label}: {TEXT.stateWords[r.state]}{r.reason?". "+r.reason:""}</li>)}
   </ul>}
   {card.why_no_change&&<p className="muted tiny"><b>{TEXT.noChange}:</b> {card.why_no_change}</p>}
   {card.move&&!capped&&<div className="muted tiny" aria-label={TEXT.moveTitle}>
    <p><b>{TEXT.moveTitle}:</b> {TEXT.upTo}{card.move.monthly_amount_up_to}{TEXT.perMonth}</p>
    <p><b>{TEXT.costs}:</b></p><ul>{card.move.costs.map(c=><li key={c}>{c}</li>)}</ul>
    <p><b>{TEXT.doNothing}:</b> {card.move.do_nothing}</p>
    <p><b>{TEXT.wouldChange}:</b></p><ul>{card.move.what_would_change_our_view.map(c=><li key={c}>{c}</li>)}</ul>
    <p><b>{TEXT.sources}:</b></p><ul>{card.move.sources.map(src=><li key={src.name+src.date}>{src.name}, dated {src.date}{src.url?<> (<a href={src.url} rel="noreferrer noopener" target="_blank">link</a>)</>:null}</li>)}</ul>
   </div>}
   <p className="muted tiny">What would change our view: {card.next_move.what_would_change_our_view}</p>
   {card.events&&card.events.length>0?<>
    <ul className="muted tiny" aria-label="Changes found at the fund">
     {card.events.map(e=><li key={e.type+e.source.document_date+(e.source.effective_date??"")}>{e.text} Source: {e.source.name}, {e.origin==="OWNER_ATTESTED"?`dated ${e.source.document_date}. It took effect on ${e.source.effective_date}. You recorded it on ${e.detected_on}.`:`document dated ${e.source.document_date} (the one before was dated ${e.source.previous_document_date}). We noticed it on ${e.detected_on}. Before: ${e.before}. Now: ${e.after}.`}{e.raises_watch===false?" Shown for reference. It does not change the tag or the next step.":""}</li>)}
    </ul>
    {card.root_cause.caveat&&<p className="muted tiny">{card.root_cause.caveat}</p>}
   </>:<p className="muted tiny">{card.root_cause.text}</p>}
   <p className="muted tiny">{card.confidence.outcome}</p>
   {card.comparison_note&&<p className="muted tiny">{card.comparison_note}</p>}
  </ReportDialog>
  <CoachTerms strings={[card.health.headline,card.health.why,capped??card.next_move.text,...card.periods.map(periodNote),...(card.periods.length?["How this fund compares with similar funds"]:[])]}/>
  <p className="muted tiny">{card.notice}</p>
 </section>;
}
