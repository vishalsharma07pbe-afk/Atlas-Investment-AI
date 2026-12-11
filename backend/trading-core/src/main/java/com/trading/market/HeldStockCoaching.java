package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.LocalDate;
import java.util.*;
import static com.trading.market.HeldStockDecisionEvidence.*;
import static com.trading.market.HeldStockDecisionPlan.fields;

/** Dated observations and review conditions are independent of a complete thesis. */
final class HeldStockCoaching {
  private HeldStockCoaching(){}

  static Map<String,Object> present(JsonNode domains,Thesis thesis,Timing timing,LocalDate today){
    var observations=new ArrayList<Map<String,Object>>();
    for(String kind:List.of("annual","quarterly")){
      JsonNode field=domains.path(kind);
      boolean annual=kind.equals("annual");
      if(!current(field)||!within(field.path("as_of"),today,annual?550:150))continue;
      JsonNode data=field.path("data");
      boolean filed=fresh(field)&&digest(data.path("source_sha256"));
      JsonNode amounts=data.path(annual?"year_to_date":"quarter");
      for(String key:List.of("revenue","net_profit")){
        JsonNode point=metric(data.path("items"),annual?key.toUpperCase(Locale.ROOT):key);
        var value=number(filed?amounts.path(key):point.path("latest_value"));
        // Provider annual series can have different last periods by field.
        LocalDate period=date(annual&&!filed?point.path("latest_period"):field.path("as_of"));
        if(value==null||period==null||period.isAfter(today)||period.isBefore(today.minusDays(annual?550:150)))continue;
        JsonNode issuerComp=metric(data.path("issuer_comparisons").path("items"),key);
        var comparison=number(filed?issuerComp.path("year_over_year_growth_percent"):
          (annual?point.path("change_percent"):point.path("year_over_year_growth_percent")));
        observations.add(fields("metric",key.toUpperCase(Locale.ROOT),"value_inr_crore",value,
          "period",period.toString(),"frequency",annual?"ANNUAL":"QUARTER","evidence",kind,
          "comparison_periods",comparison==null?"NOT_AVAILABLE":"SAME_PERIOD_PRIOR_YEAR",
          "year_over_year_change_pct",comparison,"basis",filed?"ISSUER_REPORTED_CONSOLIDATED":"PROVIDER_REPORTED_CONSOLIDATED",
          "comparison_source_hashes",comparison==null||!filed?null:data.path("issuer_comparisons").path("source_hashes")));
      }
    }
    var events=companyEvents(domains,today);
    var review=new ArrayList<String>();
    if("INSUFFICIENT_EVIDENCE".equals(thesis.state()))
      review.add(switch(thesis.reason()){
        case "CONFLICTING_ISSUER_EVIDENCE"->"Reassess when the conflicting dated issuer records are reconciled.";
        case "QUARTER_MUST_FOLLOW_ANNUAL_PERIOD"->"Reassess after a quarterly filing for a period after the annual statement.";
        case "COMPARABLE_GROWTH_EVIDENCE_REQUIRED"->"Compare the same quarter last year using matching consolidated revenue and profit measures.";
        default->"Obtain the missing dated annual or quarterly consolidated results and compare matching measures.";
      });
    else review.add("Review the next comparable consolidated statement for a change in revenue or profit.");
    if(timing!=null&&timing.support()!=null)review.add("Recheck technical risk if a validated daily close breaks the observed support.");
    if(timing!=null&&timing.resistance()!=null)review.add("Review a close above observed resistance together with volume and the business evidence.");
    if(!events.isEmpty())review.add("Review the dated company record and any subsequent filing or correction.");
    return fields("status",observations.isEmpty()?"MONITORING_ONLY":"DATED_FINANCIAL_OBSERVATIONS",
      "observations",observations,"dated_company_events",events,
      "what_would_change_our_view",review,"do_nothing","Keep the recorded holding unchanged while reviewing the evidence checkpoints.");
  }

  private static List<Map<String,Object>> companyEvents(JsonNode domains,LocalDate today){
    var events=new ArrayList<Map<String,Object>>();
    for(String kind:List.of("annual","quarterly")){
      var field=domains.path(kind);
      var data=field.path("data");
      var stamp=data.path("board_approval_date");
      if(fresh(field)&&digest(data.path("source_sha256"))&&within(stamp,today,180))
        events.add(fields("kind","ISSUER_RESULTS_BOARD_APPROVAL","event_date",date(stamp).toString(),"date_basis","REPORTED_BOARD_APPROVAL",
          "filing_period",field.path("as_of"),"evidence",kind,"source",field.path("source"),"source_sha256",data.path("source_sha256")));
    }
    JsonNode announcements=domains.path("announcements");
    if(current(announcements))
      for(JsonNode event:announcements.path("data").path("leads").path("events")){
        if(events.size()>=6)break;
        var stamp=event.path("published_at");
        if(!digest(event.path("source_sha256"))||!event.path("source_url").isTextual()||!within(stamp,today,30))continue;
        events.add(fields("kind","EXCHANGE_ANNOUNCEMENT_PUBLICATION","event_date",date(stamp).toString(),"date_basis","EXCHANGE_PUBLICATION",
          "evidence","announcements","source",event.path("source_url"),"source_sha256",event.path("source_sha256")));
      }
    events.sort(Comparator.<Map<String,Object>,String>comparing(e->(String)e.get("event_date")).reversed());
    return events;
  }
}
