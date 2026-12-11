package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

/** Batch 4: separates material investment changes from routine movement.
 *
 * Compares two published decision plans for the same owner. Prices, marks, weights, retrieval and review timestamps
 * and unchanged missing evidence are never changes. A change is a different stance, thesis state, evidence record
 * (period or source hash), dated company event, timing category, exposure or capital status. Pure and deterministic:
 * no database, no network, nothing private is added to the result beyond what the plan already holds. */
final class HeldStockChangeDetector {
  private HeldStockChangeDetector() {}

  static final String DECISION_CHANGE="DECISION_CHANGE",THESIS_CHANGE="THESIS_CHANGE",FINANCIAL_STATEMENTS="FINANCIAL_STATEMENTS",
    COMPANY_ANNOUNCEMENT="COMPANY_ANNOUNCEMENT",GOVERNANCE="GOVERNANCE",VALUATION="VALUATION",CORPORATE_ACTION="CORPORATE_ACTION",
    TECHNICAL="TECHNICAL",PORTFOLIO_EXPOSURE="PORTFOLIO_EXPOSURE",OWNER_CAPITAL="OWNER_CAPITAL",SECTOR_CONTEXT="SECTOR_CONTEXT",
    EVIDENCE_LOST="EVIDENCE_LOST",PRICE_ZONE_CROSSING="PRICE_ZONE_CROSSING";

  /** Company-specific kinds are never merged into a market or sector group. */
  static final Set<String> COMPANY_SPECIFIC=Set.of(DECISION_CHANGE,THESIS_CHANGE,FINANCIAL_STATEMENTS,COMPANY_ANNOUNCEMENT,GOVERNANCE,
    VALUATION,CORPORATE_ACTION,OWNER_CAPITAL);

  private static final Map<String,String> DOMAIN_KIND=Map.ofEntries(
    Map.entry("annual",FINANCIAL_STATEMENTS),Map.entry("quarterly",FINANCIAL_STATEMENTS),Map.entry("business_quality",FINANCIAL_STATEMENTS),
    Map.entry("financial_health",FINANCIAL_STATEMENTS),Map.entry("announcements",COMPANY_ANNOUNCEMENT),
    Map.entry("independent_event_review",COMPANY_ANNOUNCEMENT),Map.entry("news",COMPANY_ANNOUNCEMENT),
    Map.entry("governance",GOVERNANCE),Map.entry("ownership",GOVERNANCE),Map.entry("valuation",VALUATION),
    Map.entry("corporate_actions",CORPORATE_ACTION),Map.entry("sector_peers",SECTOR_CONTEXT));
  /** Price, history, technical and comparison records are refreshed every session. Their dates are routine, not changes. */
  static final Set<String> ROUTINE=Set.of("price","history","technical","market_comparison","sector_comparison");
  private static final Set<String> REDUCING=Set.of("EXIT_REVIEW","REDUCE_EXPOSURE");

  record Change(long holdingId,String identity,String symbol,String kind,String severity,String signature,String sectorKey,
                String what,String why,String next,List<Map<String,Object>> evidence,String fromAction,String toAction) {}

  static List<Change> detect(JsonNode previous,JsonNode current){
    var out=new ArrayList<Change>();
    if(!previous.path("holdings").isArray()||!current.path("holdings").isArray())return out;
    Map<Long,JsonNode> before=new HashMap<>();
    for(JsonNode h:previous.path("holdings"))before.put(h.path("holding_id").asLong(),h);
    for(JsonNode now:current.path("holdings")){
      JsonNode was=before.get(now.path("holding_id").asLong());
      if(was==null)continue;                       // a newly recorded holding has a baseline, not a change
      out.addAll(holding(was,now));
    }
    return out;
  }

  static String identity(JsonNode h){
    String isin=h.path("isin").asText(""),exchange=h.path("exchange").asText("");
    return isin.matches("IN[A-Z0-9]{10}")&&!exchange.isBlank()?exchange+":"+isin:"HOLDING:"+h.path("holding_id").asLong();
  }

  static String sectorKey(JsonNode h){
    for(JsonNode ref:h.path("evidence_references"))
      if("sector_comparison".equals(ref.path("id").asText())&&ref.path("source").isTextual())return ref.path("source").asText();
    return null;
  }

  private static List<Change> holding(JsonNode was,JsonNode now){
    var out=new ArrayList<Change>();
    String id=identity(now),symbol=now.path("symbol").asText(""),sector=sectorKey(now);
    String from=was.path("primary_action").asText(),to=now.path("primary_action").asText();
    String thesisFrom=was.path("thesis").path("state").asText(),thesisTo=now.path("thesis").path("state").asText();
    long holding=now.path("holding_id").asLong();
    String next=nextStep(now);

    boolean actionChanged=!from.equals(to);
    if(actionChanged){
      boolean toInsufficient="INSUFFICIENT_EVIDENCE".equals(to);
      String reliability=now.path("confidence").path("evidence_reliability").asText();
      boolean urgent=REDUCING.contains(to)&&now.path("thesis").path("materialEvent").asBoolean(false)
        &&Set.of("HIGH","MODERATE").contains(reliability);
      String severity=toInsufficient?"INFO":urgent?"URGENT":"MATERIAL";
      String what="The research stance moved from "+label(from)+" to "+label(to)+(thesisFrom.equals(thesisTo)?"":
        ", and the business thesis moved from "+label(thesisFrom)+" to "+label(thesisTo))+".";
      String why=toInsufficient?"The evidence no longer supports a firm stance. This is a status, not advice."
        :"The stance is what the decision engine now supports on current evidence. It is not an instruction to trade.";
      out.add(change(holding,id,symbol,DECISION_CHANGE,severity,sector,what,why,next,
        List.of(),from,to,from+">"+to+"|"+thesisFrom+">"+thesisTo));
    }else if(!thesisFrom.equals(thesisTo)){
      out.add(change(holding,id,symbol,THESIS_CHANGE,"MATERIAL",sector,
        "The business thesis moved from "+label(thesisFrom)+" to "+label(thesisTo)+" on the evidence references listed.",
        "The thesis state feeds every stance. A change here can alter the next review.",next,List.of(),from,to,thesisFrom+">"+thesisTo));
    }

    // Evidence records: a different period or source hash is a change. A different retrieval time is not.
    Map<String,Map<String,Map<String,Object>>> was1=records(was),now1=records(now);
    Map<String,List<String>> byKind=new TreeMap<>();
    for(String domain:union(was1.keySet(),now1.keySet())){
      String kind=DOMAIN_KIND.get(domain);
      if(kind==null||ROUTINE.contains(domain))continue;
      var a=was1.getOrDefault(domain,Map.of()); var b=now1.getOrDefault(domain,Map.of());
      if(a.keySet().equals(b.keySet())&&same(a,b))continue;
      byKind.computeIfAbsent(kind,k->new ArrayList<>()).add(domain);
    }
    for(var entry:byKind.entrySet()){
      String kind=entry.getValue().isEmpty()?"":entry.getKey();
      var refs=new ArrayList<Map<String,Object>>();
      var gained=new ArrayList<String>();var lost=new ArrayList<String>();var changed=new ArrayList<String>();
      var sig=new StringBuilder();
      for(String domain:entry.getValue()){
        var a=was1.getOrDefault(domain,Map.of()); var b=now1.getOrDefault(domain,Map.of());
        for(var e:b.entrySet()){
          var old=a.get(e.getKey());
          if(old!=null&&old.equals(e.getValue()))continue;
          refs.add(ref(domain,e.getValue(),old));sig.append(domain).append(e.getKey()).append(e.getValue()).append(';');
          (old==null?gained:changed).add(domain);
        }
        for(var e:a.entrySet())if(!b.containsKey(e.getKey()))lost.add(domain);
      }
      if(refs.isEmpty()){
        // Only evidence that disappeared. Never actionable; reported once at portfolio level as status.
        out.add(change(holding,id,symbol,EVIDENCE_LOST,"INFO",sector,
          "Evidence for "+String.join(", ",new TreeSet<>(lost))+" is no longer current.",
          "Missing or stale evidence withholds conclusions. It is not a change in the business.",
          "Wait for the existing source jobs to restore it.",List.of(),from,to,"lost:"+String.join(",",new TreeSet<>(lost))));
        continue;
      }
      if(SECTOR_CONTEXT.equals(kind)){continue;}
      String verb=gained.isEmpty()?"updated":changed.isEmpty()?"newly available":"updated or newly available";
      out.add(change(holding,id,symbol,kind,
        severityFor(kind,now),sector,"Evidence for "+String.join(", ",new TreeSet<>(union(gained,changed)))+" is "+verb+
          ". Dated references: "+datedList(refs)+".",why(kind),next,refs,from,to,sig.toString()));
    }

    // Dated company events that were not in the earlier plan.
    var oldEvents=events(was.path("coaching").path("dated_company_events"));
    var added=new ArrayList<Map<String,Object>>();
    for(var e:events(now.path("coaching").path("dated_company_events")).entrySet())
      // A board approval of results is part of the results evidence above, so only exchange publications count here.
      if(!oldEvents.containsKey(e.getKey())&&"EXCHANGE_ANNOUNCEMENT_PUBLICATION".equals(e.getValue().get("kind")))added.add(e.getValue());
    if(!added.isEmpty()&&out.stream().noneMatch(c->c.kind.equals(COMPANY_ANNOUNCEMENT))){
      added.sort(Comparator.comparing(m->String.valueOf(m.get("event_date"))));
      out.add(change(holding,id,symbol,COMPANY_ANNOUNCEMENT,"MATERIAL",sector,
        added.size()+" new dated company record"+(added.size()==1?"":"s")+" ("+added.stream().map(m->label(String.valueOf(m.get("kind")))+" on "+m.get("event_date")).reduce((x,y)->x+"; "+y).orElse("")+").",
        why(COMPANY_ANNOUNCEMENT),next,added,from,to,added.toString()));
    }

    // Timing category (not the level or the day's close).
    String timingFrom=was.path("confidence").path("entry_timing").asText(),timingTo=now.path("confidence").path("entry_timing").asText();
    if(!timingFrom.equals(timingTo)&&!"INSUFFICIENT_EVIDENCE".equals(timingFrom)&&!"INSUFFICIENT_EVIDENCE".equals(timingTo))
      out.add(change(holding,id,symbol,TECHNICAL,"MATERIAL",sector,
        "The price-timing read moved from "+label(timingFrom)+" to "+label(timingTo)+" on validated closes.",
        why(TECHNICAL),next,List.of(),from,to,timingFrom+">"+timingTo));

    // Exposure and owner capital: status words only, never the percentage itself.
    String exposureFrom=was.path("reduction_review").path("status").asText()+"|"+candidateStatus(was,"REDUCE_EXPOSURE");
    String exposureTo=now.path("reduction_review").path("status").asText()+"|"+candidateStatus(now,"REDUCE_EXPOSURE");
    if(!exposureFrom.equals(exposureTo)&&!actionChanged)
      out.add(change(holding,id,symbol,PORTFOLIO_EXPOSURE,"MATERIAL",sector,
        "The exposure review status changed from "+label(exposureFrom.split("\\|")[0])+" to "+label(exposureTo.split("\\|")[0])+".",
        why(PORTFOLIO_EXPOSURE),next,List.of(),from,to,exposureFrom+">"+exposureTo));
    String capitalFrom=was.path("averaging").path("status").asText()+"|"+candidateStatus(was,"AVERAGE_GRADUALLY")+"|"+candidateStatus(was,"CONDITIONAL_ACCUMULATION");
    String capitalTo=now.path("averaging").path("status").asText()+"|"+candidateStatus(now,"AVERAGE_GRADUALLY")+"|"+candidateStatus(now,"CONDITIONAL_ACCUMULATION");
    if(!capitalFrom.equals(capitalTo)&&!actionChanged)
      out.add(change(holding,id,symbol,OWNER_CAPITAL,"MATERIAL",sector,
        "What your recorded cash and commitments allow for this holding changed from "+label(was.path("averaging").path("status").asText())+
          " to "+label(now.path("averaging").path("status").asText())+".",
        why(OWNER_CAPITAL),next,List.of(),from,to,capitalFrom+">"+capitalTo));
    return out;
  }

  private static String candidateStatus(JsonNode h,String action){
    for(JsonNode c:h.path("candidates"))if(action.equals(c.path("action").asText()))return c.path("status").asText();
    return "NONE";
  }
  private static String severityFor(String kind,JsonNode now){
    boolean material=now.path("thesis").path("materialEvent").asBoolean(false);
    String reliability=now.path("confidence").path("evidence_reliability").asText();
    if(GOVERNANCE.equals(kind)&&material&&Set.of("HIGH","MODERATE").contains(reliability))return "URGENT";
    return "MATERIAL";
  }
  private static String why(String kind){
    return switch(kind){
      case FINANCIAL_STATEMENTS->"New or revised results change the numbers behind the thesis, so the stance and checkpoints are re-derived.";
      case COMPANY_ANNOUNCEMENT->"A dated company record may change the business facts. Read the source before drawing a conclusion.";
      case GOVERNANCE->"Ownership and governance records affect how much the company's reporting can be relied on.";
      case VALUATION->"The valuation reference moved, which changes how the price compares with the reviewed value ranges.";
      case CORPORATE_ACTION->"A corporate action can change share counts and price history. Check that your recorded position still matches.";
      case TECHNICAL->"Timing evidence is only a monitoring input. It never decides a stance alone.";
      case PORTFOLIO_EXPOSURE->"The holding's weight in your equity portfolio crossed a review status, which affects concentration.";
      case OWNER_CAPITAL->"The cash you have recorded decides whether any addition could be funded at all.";
      default->"The evidence behind this holding changed.";
    };
  }
  private static String nextStep(JsonNode h){
    String event=h.path("checkpoint").path("next_event").asText();
    String base=switch(event){
      case "NEXT_AUTHORIZED_ISSUER_DOCUMENT_OR_THESIS_REVIEW"->"Review the next issuer document and the thesis checkpoints.";
      case "NEXT_VALIDATED_SESSION_AND_ENTRY_RECHECK"->"Recheck on the next validated session.";
      case "NEXT_COMPARABLE_RESULTS_OR_MATERIAL_DISCLOSURE"->"Review the next comparable results or material disclosure.";
      default->"Open the holding's evidence and checkpoints.";
    };
    JsonNode criteria=h.path("checkpoint").path("recovery_criteria");
    return criteria.isArray()&&!criteria.isEmpty()&&criteria.get(0).path("purpose").isTextual()?
      base+" First check: "+label(criteria.get(0).path("purpose").asText())+".":base;
  }

  /** Domain -> key -> (as_of, source hash). The key lets several records of one domain (independent reviews) be compared as a set. */
  private static Map<String,Map<String,Map<String,Object>>> records(JsonNode h){
    var out=new TreeMap<String,Map<String,Map<String,Object>>>();
    for(JsonNode ref:h.path("evidence_references")){
      String id=ref.path("id").asText();
      String key=ref.path("review_sha256").isTextual()?ref.path("review_sha256").asText():"-";
      var rec=new TreeMap<String,Object>();
      rec.put("as_of",ref.path("as_of").isTextual()?ref.path("as_of").asText():null);
      rec.put("source_sha256",ref.path("source_sha256").isTextual()?ref.path("source_sha256").asText():null);
      rec.put("status",ref.path("status").asText(null));
      out.computeIfAbsent(id,k->new TreeMap<>()).put(key,rec);
    }
    return out;
  }
  private static boolean same(Map<String,Map<String,Object>> a,Map<String,Map<String,Object>> b){
    for(var e:a.entrySet()){var other=b.get(e.getKey());if(other==null)return false;
      Object hash=e.getValue().get("source_sha256");
      if(!Objects.equals(hash,other.get("source_sha256")))return false;
      // A record with no source document identity only carries the day it was looked at; that date rolling forward is a refresh, not news.
      if(hash!=null&&!Objects.equals(e.getValue().get("as_of"),other.get("as_of")))return false;}
    return true;
  }
  private static Map<String,Object> ref(String domain,Map<String,Object> now,Map<String,Object> before){
    var m=new LinkedHashMap<String,Object>();
    m.put("id",domain);m.put("as_of",now.get("as_of"));m.put("source_sha256",now.get("source_sha256"));
    if(before!=null){m.put("previous_as_of",before.get("as_of"));m.put("previous_source_sha256",before.get("source_sha256"));}
    return m;
  }
  private static String datedList(List<Map<String,Object>> refs){
    var parts=new ArrayList<String>();
    for(var r:refs)parts.add(r.get("id")+" "+(r.get("as_of")==null?"(undated)":r.get("as_of")));
    return String.join(", ",parts.size()>6?parts.subList(0,6):parts);
  }
  private static Map<String,Map<String,Object>> events(JsonNode array){
    var out=new TreeMap<String,Map<String,Object>>();
    for(JsonNode e:array){
      var m=new LinkedHashMap<String,Object>();
      for(String k:List.of("kind","event_date","source_sha256","evidence"))m.put(k,e.path(k).isTextual()?e.path(k).asText():null);
      out.put(m.get("kind")+"|"+m.get("event_date")+"|"+m.get("source_sha256"),m);
    }
    return out;
  }
  private static <T> Set<T> union(Collection<T> a,Collection<T> b){var s=new TreeSet<T>(a.stream().filter(Objects::nonNull).toList());s.addAll(b);return s;}

  private static Change change(long holding,String identity,String symbol,String kind,String severity,String sector,String what,String why,
                               String next,List<Map<String,Object>> evidence,String from,String to,String basis){
    return new Change(holding,identity,symbol,kind,severity,sha(kind+"|"+identity+"|"+basis),sector,what,why,next,evidence,from,to);
  }
  static String label(String code){
    return code==null||code.isBlank()?"unknown":code.toLowerCase(Locale.ROOT).replace('_',' ');
  }
  static String sha(String value){
    try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));}
    catch(NoSuchAlgorithmException e){throw new IllegalStateException(e);}
  }
}
