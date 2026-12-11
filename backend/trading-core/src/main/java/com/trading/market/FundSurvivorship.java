package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

/** Survivorship disclosure for the similar-funds comparison (CO-03).
 * For each window: how many similar funds existed at the window start and how many of those are no longer listed.
 * Closed funds are never ranked (they have no NAV on the shared end date), so {@code closed_funds_included} stays
 * false. Driven only by counts that the intelligence service validated from a VALID owner-attested file; with no
 * valid file the comparison is returned unchanged. */
final class FundSurvivorship {
  private FundSurvivorship(){}
  static final String NOTE="Funds that were listed when the window began and are no longer listed are counted here but not ranked. A fund is called closed or merged only where the owner has confirmed it with a source. The count is a floor: funds that AMFI listed without a plan or option cannot be placed in a group.";

  static String normalize(String category){
    return category.trim().replaceAll("\\s+"," ").replaceAll("\\s*\\(\\s*","(").replaceAll("\\s*\\)",")");
  }

  @SuppressWarnings("unchecked")
  static Map<String,Object> apply(Map<String,Object> comparison,JsonNode closures){
    if(comparison==null||!"AVAILABLE".equals(comparison.get("status"))||closures==null||!"VALID".equals(closures.path("status").asText())
        ||!(comparison.get("cohort_identity") instanceof Map<?,?> id)||!(comparison.get("windows") instanceof List<?> raw))return comparison;
    if(!(id.get("category") instanceof String category)||!(id.get("plan") instanceof String plan)||!(id.get("option") instanceof String option))return comparison;
    String key=normalize(category)+"|"+plan+"|"+option;
    JsonNode counts=closures.path("counts").path(key);
    Set<Integer> covered=new HashSet<>();
    for(JsonNode y:closures.path("windows"))if(y.isInt())covered.add(y.asInt());
    List<Map<String,Object>> windows=new ArrayList<>();
    boolean any=false;
    for(Object o:raw){
      var w=new LinkedHashMap<>((Map<String,Object>)o);
      if(w.get("years") instanceof Number years&&covered.contains(years.intValue())&&w.get("cohort_size") instanceof Number cohort){
        int closed=counts.path(String.valueOf(years.intValue())).asInt(0);
        w.put("no_longer_listed_count",closed);
        w.put("confirmed_closed_or_merged_count",Math.min(closed,closures.path("confirmed").path(key).path(String.valueOf(years.intValue())).asInt(0)));
        w.put("existed_at_start_count",cohort.intValue()+closed);
        int unplaced=closures.path("unplaced").path(normalize(category)).path(String.valueOf(years.intValue())).asInt(0);
        if(unplaced>0)w.put("unplaced_no_longer_listed_count",unplaced);   // plan and option not stated by AMFI
        any=true;
      }
      windows.add(w);
    }
    if(!any)return comparison;
    var out=new LinkedHashMap<>(comparison);
    out.put("windows",windows);
    out.put("survivorship",Map.of("status","FROM_OWNER_ATTESTED_LISTINGS","listing_date",closures.path("current_listing_date").asText(),
        "attested_on",closures.path("attested_on").asText(),"note",NOTE));
    out.put("closed_funds_included",false);
    return out;
  }
}
