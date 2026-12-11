import {finite,signed} from "./ResearchVisuals";

export type CoachPeriod={years:number;status:string;band?:"AHEAD_OF_SIMILAR"|"IN_LINE_WITH_SIMILAR"|"BEHIND_SIMILAR";fund_percent?:number|null;peer_median_percent?:number;beats_count?:number;peer_count?:number;cohort_size?:number;no_longer_listed_count?:number;confirmed_closed_or_merged_count?:number;unplaced_no_longer_listed_count?:number;existed_at_start_count?:number};
export type CoachEvent={type:string;text:string;origin?:"AUTOMATIC"|"OWNER_ATTESTED";raises_watch?:boolean;before?:string;after?:string;detected_on:string;source:{name:string;url:string;document_date:string;previous_document_date?:string;effective_date?:string}};
export type CoachCard={
 methodology:string;
 health:{tag:"STRONG"|"STEADY"|"WATCH"|"TOO_EARLY";headline:string;why:string};
 periods:CoachPeriod[];
 root_cause:{status:string;text:string;caveat?:string};
 events?:CoachEvent[];
 next_move:{move:string;text:string;review_on:string;what_would_change_our_view:string};
 confidence:{facts:{level:"HIGH"|"MEDIUM"|"LOW";periods_compared:number;smallest_group:number};outcome:string};
 comparison_note?:string;
 notice:string;
};

const TAGS:Record<CoachCard["health"]["tag"],{label:string;mark:string;className:string}>={
 STRONG:{label:"Strong",mark:"▲",className:"coach-strong"},
 STEADY:{label:"Steady",mark:"●",className:"coach-steady"},
 WATCH:{label:"Watch",mark:"◆",className:"coach-watch"},
 TOO_EARLY:{label:"Too early",mark:"…",className:"coach-early"}
};
const BANDS={
 BEHIND_SIMILAR:{slot:0,text:"Behind most similar funds"},
 IN_LINE_WITH_SIMILAR:{slot:1,text:"In line with similar funds"},
 AHEAD_OF_SIMILAR:{slot:2,text:"Ahead of most similar funds"}
} as const;
const yearsLabel=(y:number)=>y===1?"1 year":y+" years";

/** Layer 1: one tag, one picture, one next step. Numbers sit one tap away. */
export default function FundCoachCard({card}:{card:CoachCard}){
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
      <span className="coach-note">{finite(p.beats_count)&&finite(p.peer_count)?"Ahead of "+p.beats_count+" of "+p.peer_count+" similar funds":band.text}</span>
     </>:<span className="coach-note muted">{p.status==="SMALL_COHORT"?"Too few similar funds to compare":"Not enough history yet"}</span>}
    </li>;
   })}
  </ol>
  <div className="coach-move"><strong>Next step</strong><p>{card.next_move.text}</p><small>Next check: {card.next_move.review_on}</small></div>
  <p className="coach-confidence">Facts behind this: <b>{card.confidence.facts.level.toLowerCase()}</b> confidence.</p>
  <details><summary>See the numbers</summary>
   <table><thead><tr><th>Period</th><th>This fund (yearly)</th><th>Similar funds, middle</th></tr></thead>
    <tbody>{card.periods.filter(p=>p.status==="COMPARED").map(p=><tr key={p.years}><td>{yearsLabel(p.years)}</td><td>{signed(p.fund_percent)}</td><td>{signed(p.peer_median_percent)}</td></tr>)}</tbody></table>
   {card.periods.some(p=>finite(p.existed_at_start_count))&&<ul className="muted tiny" aria-label="Funds that are no longer listed">
    {card.periods.filter(p=>finite(p.existed_at_start_count)&&finite(p.no_longer_listed_count)).map(p=><li key={p.years}>{yearsLabel(p.years)} ago: {p.existed_at_start_count} similar funds existed. At least {p.no_longer_listed_count} {p.no_longer_listed_count===1?"is":"are"} no longer listed.{finite(p.confirmed_closed_or_merged_count)&&p.confirmed_closed_or_merged_count>0?` ${p.confirmed_closed_or_merged_count} of ${p.confirmed_closed_or_merged_count===1?"them is":"them are"} confirmed closed or merged.`:""} They are not ranked.{finite(p.unplaced_no_longer_listed_count)&&p.unplaced_no_longer_listed_count>0?` Another ${p.unplaced_no_longer_listed_count} ${p.unplaced_no_longer_listed_count===1?"scheme in this category is":"schemes in this category are"} also no longer listed. AMFI did not say whether they were Direct or Regular, so we can't tell if they're comparable.`:""}</li>)}
   </ul>}
   <p className="muted tiny">What would change our view: {card.next_move.what_would_change_our_view}</p>
   {card.events&&card.events.length>0?<>
    <ul className="muted tiny" aria-label="Changes found at the fund">
     {card.events.map(e=><li key={e.type+e.source.document_date+(e.source.effective_date??"")}>{e.text} Source: {e.source.name}, {e.origin==="OWNER_ATTESTED"?`dated ${e.source.document_date}. It took effect on ${e.source.effective_date}. You recorded it on ${e.detected_on}.`:`document dated ${e.source.document_date} (the one before was dated ${e.source.previous_document_date}). We noticed it on ${e.detected_on}. Before: ${e.before}. Now: ${e.after}.`}{e.raises_watch===false?" Shown for reference. It does not change the tag or the next step.":""}</li>)}
    </ul>
    {card.root_cause.caveat&&<p className="muted tiny">{card.root_cause.caveat}</p>}
   </>:<p className="muted tiny">{card.root_cause.text}</p>}
   <p className="muted tiny">{card.confidence.outcome}</p>
   {card.comparison_note&&<p className="muted tiny">{card.comparison_note}</p>}
  </details>
  <p className="muted tiny">{card.notice}</p>
 </section>;
}
