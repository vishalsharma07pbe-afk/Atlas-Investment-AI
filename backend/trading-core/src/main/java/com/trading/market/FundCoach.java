package com.trading.market;
import java.time.LocalDate;
import java.util.*;

/** Plain-language coach card for one mutual fund holding (Coach spec 5.2, 6, 7).
 *
 * Phase 1 deliberately stays conservative:
 * - Health comes only from standing among similar funds across the 1/2/3/5-year windows.
 * - No "Fading" tag: the spec requires a documented cause, and no event evidence exists yet.
 * - The only moves are "keep going" and "keep going and review soon". Raise, lower, pause,
 *   redirect and switch need a recorded budget, goal or an eligible target fund.
 * - It never says sell. Loss alone is no reason to sell.
 * Research context only, not personalised investment advice. */
final class FundCoach {
  private FundCoach(){}
  static final String NOTICE="Research and education, not personalised investment advice. Past returns do not predict future returns.";

  @SuppressWarnings("unchecked")
  static Map<String,Object> card(Map<String,Object> holding,LocalDate today){
    Object raw=holding.get("fund_similar_comparison");
    List<Map<String,Object>> windows=raw instanceof Map<?,?> m&&m.get("windows") instanceof List<?> l
        ?(List<Map<String,Object>>)l:List.of();
    Map<Integer,String> bands=new TreeMap<>();
    List<Map<String,Object>> periods=new ArrayList<>();
    int compared=0,ahead=0,behind=0,smallestCohort=Integer.MAX_VALUE;
    for(var w:windows){
      Map<String,Object> period=new LinkedHashMap<>();
      period.put("years",w.get("years"));period.put("status",w.get("status"));
      for(String key:List.of("band","fund_percent","peer_median_percent","beats_count","peer_count","cohort_size","no_longer_listed_count","confirmed_closed_or_merged_count","unplaced_no_longer_listed_count","existed_at_start_count"))
        if(w.get(key)!=null)period.put(key,w.get(key));
      periods.add(period);
      if(!"COMPARED".equals(w.get("status")))continue;
      int years=((Number)w.get("years")).intValue();
      String band=String.valueOf(w.get("band"));
      bands.put(years,band);compared++;
      if("AHEAD_OF_SIMILAR".equals(band))ahead++;
      if("BEHIND_SIMILAR".equals(band))behind++;
      smallestCohort=Math.min(smallestCohort,((Number)w.get("cohort_size")).intValue());
    }
    String tag,headline,why,move,moveText;int reviewMonths=6;
    boolean recentSlowdown="BEHIND_SIMILAR".equals(bands.get(1))&&compared>=2&&behind<compared;
    if(compared<2){
      tag="TOO_EARLY";headline="Too early to judge";
      why="We do not have enough comparable history yet to say how this fund is doing.";
      move="KEEP_GOING";moveText="Keep your plan as it is. We will look again at your next review.";
    }else if(behind>=2||recentSlowdown){
      tag="WATCH";headline="Worth watching";
      why=behind>=2
          ?"Behind similar funds over "+behind+" of "+compared+" periods. We have not found a specific reason yet."
          :"The last year has been weaker than similar funds, although longer periods look fine.";
      move="KEEP_AND_REVIEW";reviewMonths=3;
      moveText="No change now. A short weak spell is not a reason to leave. We will check again in 3 months, and only suggest a change if the weakness lasts.";
    }else if(compared>=3&&behind==0&&ahead*2>=compared){
      tag="STRONG";headline="Doing well";
      why="Ahead of or in line with similar funds over every period we can compare.";
      move="KEEP_GOING";moveText="Keep your SIP going. Nothing needs to change.";
    }else{
      tag="STEADY";headline="Steady";
      why="In line with similar funds, with no clear concern.";
      move="KEEP_GOING";moveText="Keep your SIP going. We will look again at your next review.";
    }
    Map<String,Object> factConfidence=new LinkedHashMap<>();
    String level=compared>=3&&smallestCohort>=10?"HIGH":compared>=2?"MEDIUM":"LOW";
    factConfidence.put("level",level);
    factConfidence.put("periods_compared",compared);
    factConfidence.put("smallest_group",compared==0?0:smallestCohort);
    Map<String,Object> card=new LinkedHashMap<>();
    card.put("methodology","COACH-1");
    card.put("health",Map.of("tag",tag,"headline",headline,"why",why));
    card.put("periods",periods);
    card.put("root_cause",Map.of("status","NOT_IDENTIFIED",
        "text","We have not checked fund-house news, manager changes or portfolio changes yet, so we do not name a cause."));
    card.put("next_move",Map.of("move",move,"text",moveText,"review_on",today.plusMonths(reviewMonths).toString(),
        "what_would_change_our_view","Weakness that lasts across two reviews, or a documented problem at the fund."));
    card.put("confidence",Map.of("facts",factConfidence,
        "outcome","Future results are uncertain. Confidence in our own suggestions is not measured yet."));
    if(raw instanceof Map<?,?> comparison&&comparison.get("notice") instanceof String note)card.put("comparison_note",note);
    if(holding.get("fund_growth_line") instanceof Map<?,?>)card.put("growth_line",holding.get("fund_growth_line"));
    card.put("qualified",false);
    card.put("notice",NOTICE);
    return card;
  }
}
