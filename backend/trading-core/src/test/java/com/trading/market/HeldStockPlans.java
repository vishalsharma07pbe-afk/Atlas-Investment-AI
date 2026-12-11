package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.*;
import java.math.BigDecimal;
import java.util.*;

/** Generic, deterministic decision-plan fixtures for Batch 4. No real issuer, price or owner data. */
final class HeldStockPlans {
  private HeldStockPlans() {}
  static final ObjectMapper JSON=new ObjectMapper();

  static final class H {
    long id;String symbol,isin,action="HOLD_MONITOR",thesis="STABLE",reliability="HIGH",timing="LIMITED",sector="NSE_INDEX|Nifty IT",priceStatus="FRESH";
    String priceDate="2026-12-10";boolean materialEvent;BigDecimal mark=new BigDecimal("100.00");
    BigDecimal entryLo,entryHi,targetLo,targetHi,risk;String reduction="NO_REDUCTION_BEING_REVIEWED",averaging="NO_SUPPORTED_ADDITION";
    final Map<String,String[]> refs=new TreeMap<>();                       // domain -> {as_of, sha}
    final List<String[]> events=new ArrayList<>();                         // {kind, date, sha}
    H(long id){
      this.id=id;symbol="STK"+id;isin=String.format("INE%03d%s01017",id,"A").substring(0,12);
      ref("price","2026-12-10",null);ref("technical","2026-12-10",null);
      ref("quarterly","2026-09-30","a".repeat(60)+String.format("%04d",id));
    }
    H action(String v){action=v;return this;}
    H thesis(String v){thesis=v;return this;}
    H material(boolean v){materialEvent=v;return this;}
    H reliability(String v){reliability=v;return this;}
    H timing(String v){timing=v;return this;}
    H sector(String v){sector=v;return this;}
    H mark(String v){mark=new BigDecimal(v);return this;}
    H priceStatus(String v){priceStatus=v;return this;}
    H priceDate(String v){priceDate=v;return this;}
    H ref(String domain,String asOf,String sha){refs.put(domain,new String[]{asOf,sha});return this;}
    H drop(String domain){refs.remove(domain);return this;}
    H event(String kind,String date,String sha){events.add(new String[]{kind,date,sha});return this;}
    H entry(String lo,String hi){entryLo=new BigDecimal(lo);entryHi=new BigDecimal(hi);return this;}
    H target(String lo,String hi){targetLo=new BigDecimal(lo);targetHi=new BigDecimal(hi);return this;}
    H risk(String v){risk=new BigDecimal(v);return this;}
    H reduction(String v){reduction=v;return this;}
    H averaging(String v){averaging=v;return this;}
  }

  static H h(long id){return new H(id);}

  static ObjectNode plan(H... holdings){return plan(List.of(holdings));}
  static ObjectNode plan(List<H> holdings){
    ObjectNode plan=JSON.createObjectNode();
    plan.put("methodology","HELD-STOCK-DECISION-2");plan.put("status","EVALUATED");
    ArrayNode rows=plan.putArray("holdings");
    for(H h:holdings){
      ObjectNode n=rows.addObject();
      n.put("holding_id",h.id);n.put("instrument_id",1000+h.id);n.put("exchange","NSE");n.put("isin",h.isin);n.put("symbol",h.symbol);
      n.put("primary_action",h.action);
      n.putObject("thesis").put("state",h.thesis).put("materialEvent",h.materialEvent).put("reason","FIXTURE");
      ObjectNode confidence=n.putObject("confidence");confidence.put("evidence_reliability",h.reliability).put("entry_timing",h.timing);
      ArrayNode refs=n.putArray("evidence_references");
      for(var e:h.refs.entrySet()){
        ObjectNode r=refs.addObject();
        r.put("id",e.getKey()).put("status","price".equals(e.getKey())?h.priceStatus:"FRESH");
        if(e.getValue()[0]!=null)r.put("as_of",e.getValue()[0]);
        if(e.getValue()[1]!=null)r.put("source_sha256",e.getValue()[1]);
        r.put("retrieved_at","2026-12-10T10:00:00Z");
      }
      ObjectNode sector=refs.addObject();sector.put("id","sector_comparison").put("source",h.sector).put("status","FRESH");
      n.putObject("position").put("verified_mark_inr",h.mark).put("quantity",10).put("recorded_average_inr",90);
      ObjectNode price=n.putObject("price_plan");price.put("price_date",h.priceDate);
      if(h.entryLo!=null){price.putObject("entry").put("lower_inr",h.entryLo).put("upper_inr",h.entryHi);}
      if(h.targetLo!=null){price.putObject("target").put("lower_inr",h.targetLo).put("upper_inr",h.targetHi);}
      if(h.risk!=null)price.put("risk_review_inr",h.risk);
      n.putObject("reduction_review").put("status",h.reduction);
      n.putObject("averaging").put("status",h.averaging);
      ArrayNode candidates=n.putArray("candidates");
      candidates.addObject().put("action","REDUCE_EXPOSURE").put("status","WITHHELD");
      candidates.addObject().put("action","AVERAGE_GRADUALLY").put("status","WITHHELD");
      ObjectNode checkpoint=n.putObject("checkpoint");checkpoint.put("next_event","NEXT_COMPARABLE_RESULTS_OR_MATERIAL_DISCLOSURE");
      checkpoint.putArray("recovery_criteria").addObject().put("purpose","REASSESS_THESIS");
      ArrayNode events=n.putObject("coaching").putArray("dated_company_events");
      for(String[] e:h.events)events.addObject().put("kind",e[0]).put("event_date",e[1]).put("source_sha256",e[2]).put("evidence","announcements");
    }
    plan.putObject("portfolio").put("complete_mark_coverage",true);
    return plan;
  }

  /** Same plan, retrieval times moved, and every mark flipped by 1% around 100 (so it never drifts into a zone). Nothing material changed. */
  static ObjectNode routine(ObjectNode plan){
    ObjectNode copy=plan.deepCopy();
    for(var h:copy.path("holdings")){
      ((ObjectNode)h.path("position")).put("verified_mark_inr",h.path("position").path("verified_mark_inr").decimalValue().compareTo(new BigDecimal("100"))>=0?new BigDecimal("99"):new BigDecimal("101"));
      for(var r:h.path("evidence_references"))if(r.has("retrieved_at"))((ObjectNode)r).put("retrieved_at","2026-12-11T09:00:00Z");
    }
    return copy;
  }
}
