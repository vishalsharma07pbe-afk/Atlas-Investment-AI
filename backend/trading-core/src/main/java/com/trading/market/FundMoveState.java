package com.trading.market;
import com.fasterxml.jackson.databind.JsonNode;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.*;

/** Small public counters kept in the existing review snapshot, next to fund_cash_baseline. No table, no owner amounts.
 * Keys: scheme_code, concern_reviews, last_counted_on, last_seen_on, last_health. Nothing else is ever stored. */
final class FundMoveState {
  private FundMoveState(){}
  static final Set<String> KEYS=Set.of("scheme_code","concern_reviews","last_counted_on","last_seen_on","last_health");
  record Prior(int count,LocalDate lastCounted,LocalDate lastSeen){}

  /** The prior counter, or null when it is missing, malformed, for another scheme or dated in the future (fail closed). */
  static Prior read(JsonNode node,String code,LocalDate today){
    if(node==null||!node.isObject()||!code.equals(node.path("scheme_code").asText(null)))return null;
    if(!node.path("concern_reviews").isInt())return null;
    int count=node.path("concern_reviews").asInt();
    if(count<0||count>FundMoveRules.MAX_COUNTER)return null;
    LocalDate seen=day(node.path("last_seen_on")),counted=day(node.path("last_counted_on"));
    if(seen==null||seen.isAfter(today))return null;
    if(count>0&&(counted==null||counted.isAfter(today)||counted.isAfter(seen)))return null;
    return new Prior(count,counted,seen);
  }
  private static LocalDate day(JsonNode n){
    if(!n.isTextual())return null;
    try{return LocalDate.parse(n.asText());}catch(RuntimeException ex){return null;}
  }

  /** What this review says about the fund. Only a usable comparison may move the counter. */
  enum Review{CONCERN,OK,NO_COMPARISON}

  static Map<String,Object> next(JsonNode priorNode,String code,boolean concern,LocalDate today){
    return next(priorNode,code,concern?Review.CONCERN:Review.OK,today);
  }

  /** CONCERN: Watch or Fading with a usable comparison. OK: Strong or Steady (resets to 0).
   * NO_COMPARISON (Too early, missing or unknown tag, card built without a comparison): the counter is left exactly as it was,
   * including last_seen_on, and nothing is written when there is no valid prior (owner clarification, 11 Dec 2026). */
  static Map<String,Object> next(JsonNode priorNode,String code,Review review,LocalDate today){
    if(review==Review.NO_COMPARISON){
      Prior p=read(priorNode,code,today);
      if(p==null)return null;
      var same=new LinkedHashMap<String,Object>();
      same.put("scheme_code",code);same.put("concern_reviews",p.count());
      same.put("last_counted_on",p.count()>0?p.lastCounted().toString():null);same.put("last_seen_on",p.lastSeen().toString());
      same.put("last_health",p.count()>0?"CONCERN":"OK");
      return same;
    }
    boolean concern=review==Review.CONCERN;
    var out=new LinkedHashMap<String,Object>();
    out.put("scheme_code",code);out.put("last_seen_on",today.toString());
    if(!concern){
      out.put("concern_reviews",0);out.put("last_counted_on",null);out.put("last_health","OK");
      return out;
    }
    out.put("last_health","CONCERN");
    Prior prior=read(priorNode,code,today);
    boolean restart=prior==null||prior.count()==0||ChronoUnit.DAYS.between(prior.lastSeen(),today)>FundMoveRules.COUNTER_STALE_DAYS;
    if(restart){out.put("concern_reviews",1);out.put("last_counted_on",today.toString());return out;}
    long gap=ChronoUnit.DAYS.between(prior.lastCounted(),today);
    if(gap>=FundMoveRules.MIN_REVIEW_GAP_DAYS){
      out.put("concern_reviews",Math.min(prior.count()+1,FundMoveRules.MAX_COUNTER));out.put("last_counted_on",today.toString());
    }else{
      out.put("concern_reviews",prior.count());out.put("last_counted_on",prior.lastCounted().toString());
    }
    return out;
  }
}
