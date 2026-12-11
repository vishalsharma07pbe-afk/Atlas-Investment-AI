package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.time.*;
import java.util.*;
import java.util.function.Supplier;

/** Fund-house events found automatically in documents the repository already collects (Task 4, part 1).
 *
 * Source: changes between consecutive dated scheme-document and AMFI disclosure values, as found by
 * {@link PortfolioFundThesisChanges}. Types: manager, exit load, benchmark, Riskometer.
 * Rules: an event needs a named source, a source date and a detected-on date, or it does not exist.
 * An event raises a Watch and a review. It never gives a verdict, a Fading tag or a move away.
 * Wording is a fixed template per type and restates only what the source says. Nothing is written by AI and
 * no portfolio data (amounts, quantities, owner) is in an event.
 * Owner-attested events (STRATEGY_CHANGE, LARGE_OUTFLOWS, REGULATOR_ORDER, FEE_CHANGE) come from the validated
 * fund-events file via the intelligence service and follow the same rules; their wording is a fixed template over
 * the entry's own fields, and their title appears only as quoted data.
 * Not built here: unusually high cash (needs an owner-approved threshold). */
final class FundEvents {
  private FundEvents(){}
  /** Owner decision, 11 Dec 2026: an event stays visible for 12 months... */
  static final int KEEP_DAYS=365;
  /** ...but raises or holds a Watch only while it is this many days old or less, measured from the detected-on date
   * (automatic events) or the effective date (owner-attested events). Older events are history: shown, no tag change. */
  static final int WATCH_DAYS=180;
  /** Types that raise a Watch. EXIT_LOAD_CHANGE is a fact only: shown with its source and date, no change to tag or move. */
  static final Set<String> WATCH_TYPES=Set.of("MANAGER_CHANGE","BENCHMARK_CHANGE","RISKOMETER_CHANGE","CASH_HOLDING_HIGH",
      "STRATEGY_CHANGE","LARGE_OUTFLOWS","REGULATOR_ORDER","FEE_CHANGE");
  static final int MAX_EVENTS=8;
  private static final String SOURCE="TIGZIG_AMFI_DERIVED";
  private static final List<String> RISKS=List.of("LOW","LOW_TO_MODERATE","MODERATE","MODERATELY_HIGH","HIGH","VERY_HIGH");
  private static final Map<String,String> TYPES=Map.of("MANAGERS","MANAGER_CHANGE","EXIT_LOAD","EXIT_LOAD_CHANGE",
      "BENCHMARK","BENCHMARK_CHANGE","RISKOMETER","RISKOMETER_CHANGE");
  private static final Map<String,String> DOCUMENTS=Map.of(
      "MANAGER_CHANGE","AMFI scheme information document","EXIT_LOAD_CHANGE","AMFI scheme information document",
      "BENCHMARK_CHANGE","AMFI daily scheme disclosure","RISKOMETER_CHANGE","AMFI daily scheme disclosure",
      "CASH_HOLDING_HIGH","Monthly portfolio disclosure of the fund");
  static final String CHECKED_NONE="We checked the fund's latest scheme documents for changes in managers, exit load, benchmark and risk level since our last review and found none. We have not checked fund-house news, strategy changes or portfolio changes, so we do not name a cause.";
  static final String EVENT_CAVEAT=" These are changes reported in the sources listed. We cannot say they explain the fund's results. We have not checked for other changes.";
  static final String FACTS_ONLY="Changes we found at the fund are listed below for reference. They do not change the tag or the next step. We have not checked for other changes.";
  static final String EVENT_MOVE="No change now. A change at the fund is a reason to look again, not a reason to leave. We will check again in 3 months.";

  private static String risk(String v){
    String s=v.toLowerCase(Locale.ROOT).replace('_',' ');return s;
  }
  /** Fixed template per type. Only the Riskometer sentence repeats source values, and only from the fixed list. */
  static String text(String type,String before,String after,String documentDate,String previousDate){
    return switch(type){
      case "CASH_HOLDING_HIGH"->"The fund held "+after+" of its portfolio in cash on "+documentDate+", up from "+before+" on "+previousDate+".";
      case "MANAGER_CHANGE"->"The fund managers named in the fund's scheme document changed.";
      case "EXIT_LOAD_CHANGE"->"The exit load in the fund's scheme document changed.";
      case "BENCHMARK_CHANGE"->"The benchmark named for the fund changed.";
      case "RISKOMETER_CHANGE"->"The fund's Riskometer level changed from "+risk(before)+" to "+risk(after)+".";
      default->null;
    };
  }
  private static LocalDate day(String v){try{return LocalDate.parse(v);}catch(RuntimeException e){return null;}}
  private static String clean(JsonNode n,int max){
    if(!n.isTextual())return null;
    String s=n.asText().strip().replaceAll("\\s+"," ");
    return s.isBlank()||s.length()>max?null:s;
  }
  private static boolean httpsUrl(String v){
    try{URI u=URI.create(v);return "https".equals(u.getScheme())&&u.getHost()!=null&&u.getUserInfo()==null&&v.length()<=300;}
    catch(RuntimeException e){return false;}
  }

  /** One validated event, or null. Rejects unsourced, undated, unchanged, out-of-order and unsupported claims. */
  static Map<String,Object> event(String type,String before,String after,String sourceUrl,String previousDate,String documentDate,String detectedOn,LocalDate today){
    if(type==null||!DOCUMENTS.containsKey(type)||before==null||after==null||before.equalsIgnoreCase(after))return null;
    if(sourceUrl==null||!httpsUrl(sourceUrl))return null;
    LocalDate prev=day(previousDate),doc=day(documentDate),seen=day(detectedOn);
    if(prev==null||doc==null||seen==null||!prev.isBefore(doc)||doc.isAfter(today)||seen.isAfter(today))return null;
    if(seen.isBefore(today.minusDays(KEEP_DAYS)))return null;
    if("RISKOMETER_CHANGE".equals(type)&&(!RISKS.contains(before)||!RISKS.contains(after)))return null;
    var source=new LinkedHashMap<String,Object>();
    source.put("name",DOCUMENTS.get(type)+" (as reported by a secondary AMFI-derived dataset, not independently verified)");
    source.put("url",sourceUrl);source.put("document_date",doc.toString());source.put("previous_document_date",prev.toString());
    var out=new LinkedHashMap<String,Object>();
    out.put("type",type);out.put("text",text(type,before,after,doc.toString(),prev.toString()));out.put("before",before);out.put("after",after);
    out.put("source",source);out.put("detected_on",seen.toString());out.put("origin","AUTOMATIC");
    return out;
  }

  private static final Map<String,String> OWNER_PHRASES=Map.of("STRATEGY_CHANGE","strategy change","LARGE_OUTFLOWS","report of large outflows",
      "REGULATOR_ORDER","regulator order","FEE_CHANGE","fee change");
  private static final java.util.regex.Pattern HOUSE=java.util.regex.Pattern.compile("[A-Za-z0-9&.,'()\\- ]{2,120}");
  static final int OWNER_EVENT_DAYS=365;
  static String houseKey(String v){return v==null?"":v.strip().replaceAll("\\s+"," ").toLowerCase(Locale.ROOT);}
  /** Fixed template over the entry's own fields only. The title is never part of the wording. */
  static String ownerText(String type,String effective,String house){
    String phrase=OWNER_PHRASES.get(type);
    if(phrase==null)return null;
    return house==null?"A "+phrase+" for this fund was reported (date: "+effective+")."
        :"A "+phrase+" at the fund house, "+house+", was reported (date: "+effective+").";
  }
  /** One validated owner-attested event, or null. */
  static Map<String,Object> ownerEvent(JsonNode e,String house,String attestedOn,LocalDate today){
    String type=clean(e.path("event_type"),40);
    LocalDate effective=day(clean(e.path("effective_date"),10)),published=day(clean(e.path("source_date"),10)),attested=day(attestedOn);
    String url=clean(e.path("source_url"),300),title=clean(e.path("source_title"),300);
    if(type==null||!OWNER_PHRASES.containsKey(type)||effective==null||published==null||attested==null||url==null||title==null||!httpsUrl(url))return null;
    if(effective.isAfter(today)||published.isAfter(today)||attested.isAfter(today)||effective.isBefore(today.minusDays(OWNER_EVENT_DAYS)))return null;
    if(house!=null&&!HOUSE.matcher(house).matches())return null;
    var source=new LinkedHashMap<String,Object>();
    source.put("name",title);source.put("url",url);source.put("document_date",published.toString());source.put("effective_date",effective.toString());
    var out=new LinkedHashMap<String,Object>();
    out.put("type",type);out.put("text",ownerText(type,effective.toString(),house));out.put("source",source);
    out.put("detected_on",attested.toString());out.put("origin","OWNER_ATTESTED");
    return out;
  }
  private static List<Map<String,Object>> ownerEvents(JsonNode file,String code,String amc,LocalDate today){
    List<Map<String,Object>> out=new ArrayList<>();
    if(file==null||!"VALID".equals(file.path("status").asText())||!file.path("entries").isArray())return out;
    String attestedOn=file.path("attested_on").asText();
    for(var e:file.path("entries")){
      boolean byCode=e.path("scheme_code").isIntegralNumber()&&code.equals(e.path("scheme_code").asText());
      boolean byHouse=e.path("fund_house").isTextual()&&!amc.isBlank()&&houseKey(e.path("fund_house").asText()).equals(amc);
      if(!byCode&&!byHouse)continue;
      var v=ownerEvent(e,byHouse&&!byCode?e.path("fund_house").asText():null,attestedOn,today);
      if(v!=null)out.add(v);
    }
    return out;
  }
  private static String key(Map<String,Object> e){
    if("OWNER_ATTESTED".equals(e.get("origin")))return "OWNER|"+e.get("type")+"|"+((Map<?,?>)e.get("source")).get("effective_date")+"|"+((Map<?,?>)e.get("source")).get("document_date")+"|"+e.get("text");
    return e.get("type")+"|"+((Map<?,?>)e.get("source")).get("document_date")+"|"+String.valueOf(e.get("after")).toLowerCase(Locale.ROOT);
  }
  private static String holdingKey(JsonNode h){
    String code=h.path("exact_scheme_code").asText();
    return "MUTUAL_FUND".equals(h.path("asset_type").asText())&&h.path("id").isIntegralNumber()&&code.matches("[1-9][0-9]{5,8}")?h.path("id").asText()+":"+code:null;
  }
  private static Map<String,Object> fromJson(JsonNode e,LocalDate today,String url){
    if(!e.isObject()||!e.path("source").isObject())return null;
    return event(clean(e.path("type"),40),clean(e.path("before"),2000),clean(e.path("after"),2000),
        clean(e.path("source").path("url"),300)!=null?clean(e.path("source").path("url"),300):url,
        clean(e.path("source").path("previous_document_date"),10),clean(e.path("source").path("document_date"),10),
        clean(e.path("detected_on"),10),today);
  }

  @SuppressWarnings("unchecked")
  static Map<String,Object> attach(Map<String,Object> report,JsonNode previous,ObjectMapper json,Instant now){
    return attach(report,previous,json,now,null);
  }
  /** `owner` supplies the validated owner-attested file; it is asked for once, and only if a fund is held. */
  @SuppressWarnings("unchecked")
  static Map<String,Object> attach(Map<String,Object> report,JsonNode previous,ObjectMapper json,Instant now,Supplier<JsonNode> owner){
    if(!(report.get("holdings") instanceof List<?> raw))return report;
    JsonNode ownerFile=null;boolean ownerAsked=false;
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    Map<String,JsonNode> old=new HashMap<>();
    for(var h:previous.path("holdings")){String k=holdingKey(h);if(k!=null)old.put(k,h);}
    List<Map<String,Object>> holdings=new ArrayList<>();int total=0;
    for(Object item:raw){
      if(!(item instanceof Map<?,?> map)||!"MUTUAL_FUND".equals(map.get("asset_type"))){if(item instanceof Map<?,?> m)holdings.add((Map<String,Object>)m);continue;}
      var h=new LinkedHashMap<String,Object>((Map<String,Object>)map);
      JsonNode cur=json.valueToTree(h);
      String k=holdingKey(cur),identity=cur.path("fund_monitor_identity").asText("");
      JsonNode prior=k==null?json.createObjectNode():old.getOrDefault(k,json.createObjectNode());
      boolean sameFund=!identity.isBlank()&&identity.equals(prior.path("fund_monitor_identity").asText());
      boolean compared=sameFund&&prior.path("fund_monitor_baseline").isArray()&&prior.path("fund_monitor_baseline").size()>0
          &&!"NO_CURRENT_DATED_DISCLOSURES".equals(cur.path("fund_monitor_status").asText());
      var disclosure=cur.path("fund_thesis_evidence").path("disclosure");
      String url=SOURCE.equals(disclosure.path("source").asText())?clean(disclosure.path("source_url"),300):null;
      Map<String,Map<String,Object>> events=new LinkedHashMap<>();
      if(sameFund)for(var e:prior.path("fund_events")){var v=fromJson(e,today,url);if(v!=null)events.putIfAbsent(key(v),v);}
      for(var c:cur.path("fund_thesis_changes")){
        String type=TYPES.get(c.path("metric").asText());
        String seen=null;
        try{seen=Instant.parse(c.path("observedAt").asText()).atZone(MarketCalendarService.IST).toLocalDate().toString();}catch(RuntimeException ignored){}
        var v=event(type,clean(c.path("previousValue"),2000),clean(c.path("currentValue"),2000),url,
            clean(c.path("previousDate"),10),clean(c.path("currentDate"),10),seen,today);
        if(v!=null)events.putIfAbsent(key(v),v);
      }
      var cash=FundCashRule.assess(cur,sameFund?FundCashRule.baseline(prior.path("fund_cash_baseline")):List.of(),today);
      if(FundCashRule.applies(cur.path("scheme_category").asText(null)))h.put("fund_cash_baseline",cash.baseline());
      if(cash.triggered()){
        var v=event("CASH_HOLDING_HIGH",FundCashRule.pct(cash.before().percent()),FundCashRule.pct(cash.now().percent()),
            clean(cur.path("fund_thesis_evidence").path("portfolio").path("source_url"),300),
            cash.before().date().toString(),cash.now().date().toString(),today.toString(),today);
        if(v!=null)events.putIfAbsent(key(v),v);   // a carried event keeps its first detected-on date
      }
      if(owner!=null){
        if(!ownerAsked){ownerAsked=true;try{ownerFile=owner.get();}catch(RuntimeException ignored){/* No file means no owner events. */}}
        String amc=houseKey(cur.path("fund_history_evidence").path("amc_name").asText(""));
        for(var v:ownerEvents(ownerFile,cur.path("exact_scheme_code").asText(),amc,today))events.putIfAbsent(key(v),v);
      }
      List<Map<String,Object>> list=new ArrayList<>(events.values());
      list.sort(Comparator.comparing((Map<String,Object> e)->(String)e.get("detected_on")).reversed().thenComparing(e->(String)e.get("type")));
      if(list.size()>MAX_EVENTS)list=new ArrayList<>(list.subList(0,MAX_EVENTS));
      list=classify(list,today);
      total+=list.size();
      h.put("fund_events",list);
      h.put("fund_events_status",list.isEmpty()?(compared?"NO_RECENT_DOCUMENT_CHANGE":"NOT_CHECKED")
          :list.stream().anyMatch(e->Boolean.TRUE.equals(e.get("raises_watch")))?"EVENTS":"FACTS_ONLY");
      if(h.get("coach_card") instanceof Map<?,?> card)h.put("coach_card",adjust((Map<String,Object>)card,list,compared,today));
      holdings.add(h);
    }
    var result=new LinkedHashMap<>(report);result.put("holdings",holdings);result.put("fund_event_count",total);
    return result;
  }

  /** Marks each event with `raises_watch`: its type may raise a Watch and it is at most WATCH_DAYS old.
   * Age runs from the effective date of an owner-attested event and from the detected-on date of an automatic one.
   * An older event stays listed as history. Idempotent. */
  @SuppressWarnings("unchecked")
  static List<Map<String,Object>> classify(List<Map<String,Object>> events,LocalDate today){
    List<Map<String,Object>> out=new ArrayList<>();
    for(var e:events){
      var c=new LinkedHashMap<>(e);
      boolean owner="OWNER_ATTESTED".equals(e.get("origin"));
      LocalDate ref=day(String.valueOf(owner?((Map<String,Object>)e.get("source")).get("effective_date"):e.get("detected_on")));
      boolean fresh=ref!=null&&!ref.isAfter(today)&&java.time.temporal.ChronoUnit.DAYS.between(ref,today)<=WATCH_DAYS;
      c.put("raises_watch",fresh&&WATCH_TYPES.contains(String.valueOf(e.get("type"))));
      out.add(c);
    }
    return out;
  }

  /** Watch and a review at most. Never Fading, never a move away. Fixed wording only.
   * Only events with `raises_watch` change the tag or the next step; the rest are listed as facts or history. */
  @SuppressWarnings("unchecked")
  static Map<String,Object> adjust(Map<String,Object> card,List<Map<String,Object>> all,boolean compared,LocalDate today){
    var out=new LinkedHashMap<>(card);
    if(all.isEmpty()){
      if(compared)out.put("root_cause",Map.of("status","NOT_IDENTIFIED","text",CHECKED_NONE));
      return out;
    }
    List<Map<String,Object>> events=classify(all,today);
    out.put("events",events);
    List<Map<String,Object>> raising=new ArrayList<>();
    for(var e:events)if(Boolean.TRUE.equals(e.get("raises_watch")))raising.add(e);
    if(raising.isEmpty()){
      out.put("root_cause",Map.of("status","FACTS_ONLY","text",FACTS_ONLY,"caveat",FACTS_ONLY));
      return out;
    }
    var health=(Map<String,Object>)card.get("health");
    boolean alreadyWatch=health!=null&&"WATCH".equals(health.get("tag"));
    String why=alreadyWatch&&health.get("why") instanceof String w?w:raising.get(0).get("text")+" Look again at your next review.";
    out.put("health",Map.of("tag","WATCH","headline","Worth watching","why",why));
    var move=new LinkedHashMap<String,Object>((Map<String,Object>)card.getOrDefault("next_move",Map.of()));
    move.put("move","KEEP_AND_REVIEW");move.put("text",EVENT_MOVE);move.put("review_on",today.plusMonths(3).toString());
    out.put("next_move",move);
    StringBuilder sb=new StringBuilder();
    for(var e:raising)sb.append(e.get("text")).append(' ');
    out.put("root_cause",Map.of("status","SOURCED_EVENTS","text",sb.toString().trim()+EVENT_CAVEAT,"caveat",EVENT_CAVEAT.strip()));
    return out;
  }
}
