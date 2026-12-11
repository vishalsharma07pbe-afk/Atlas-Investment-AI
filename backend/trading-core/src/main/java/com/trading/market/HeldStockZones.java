package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Duration;
import java.time.Instant;
import java.util.*;

/** Batch 4: price-zone crossing detection with hysteresis and cooldown.
 *
 * A crossing is an observation that a validated price entered a zone the plan already published. It only asks for
 * revalidation. It never produces a buy or sell instruction, and it needs current price evidence to count. */
final class HeldStockZones {
  private HeldStockZones() {}
  static final BigDecimal HYSTERESIS=new BigDecimal("0.005");     // price must clear a zone edge by 0.5% to leave it
  static final Duration COOLDOWN=Duration.ofHours(24);            // a zone cannot signal again within a day of signalling

  enum Zone {ENTRY,TARGET,RISK}
  enum Side {INSIDE,OUTSIDE}
  record State(Side side,Instant cooldownUntil) {}
  /** `crossing` is true only when the price newly entered the zone and the cooldown allowed it to signal. */
  record Step(State next,boolean crossing,boolean exited,boolean suppressedByCooldown) {}
  record Bounds(BigDecimal lower,BigDecimal upper) {}

  /** Where a zone sits in the plan, or null when the plan withholds it. */
  static Bounds bounds(JsonNode pricePlan,Zone zone){
    switch(zone){
      case ENTRY:{
        JsonNode e=pricePlan.path("entry");
        BigDecimal lo=num(e.path("lower_inr")),hi=num(e.path("upper_inr"));
        return lo==null||hi==null||lo.compareTo(hi)>0?null:new Bounds(lo,hi);
      }
      case TARGET:{
        JsonNode t=pricePlan.path("target");
        BigDecimal lo=num(t.path("lower_inr")),hi=num(t.path("upper_inr"));
        return lo==null||hi==null||lo.compareTo(hi)>0?null:new Bounds(lo,hi);
      }
      default:{
        BigDecimal level=num(pricePlan.path("risk_review_inr"));
        return level==null?null:new Bounds(level,level);
      }
    }
  }

  /** Advance one zone. `previous` is null on the first observation, which records a side and never signals. */
  static Step step(Zone zone,Bounds b,State previous,BigDecimal price,Instant now){
    boolean inside=within(zone,b,price,BigDecimal.ZERO);
    if(previous==null)return new Step(new State(inside?Side.INSIDE:Side.OUTSIDE,null),false,false,false);
    if(previous.side()==Side.OUTSIDE){
      if(!inside)return new Step(previous,false,false,false);
      if(previous.cooldownUntil()!=null&&now.isBefore(previous.cooldownUntil()))
        return new Step(new State(Side.INSIDE,previous.cooldownUntil()),false,false,true);
      return new Step(new State(Side.INSIDE,now.plus(COOLDOWN)),true,false,false);
    }
    // Inside: leave only after clearing the edge by the hysteresis margin, so a price hovering at the edge does not flip.
    boolean clear=!within(zone,b,price,HYSTERESIS);
    return clear?new Step(new State(Side.OUTSIDE,previous.cooldownUntil()),false,true,false):new Step(previous,false,false,false);
  }

  /** `margin` widens the zone for the leaving test. */
  private static boolean within(Zone zone,Bounds b,BigDecimal price,BigDecimal margin){
    BigDecimal lo=b.lower().multiply(BigDecimal.ONE.subtract(margin)),hi=b.upper().multiply(BigDecimal.ONE.add(margin));
    return switch(zone){
      case ENTRY->price.compareTo(lo)>=0&&price.compareTo(hi)<=0;
      case TARGET->price.compareTo(lo)>=0;                                // at or above the lower edge of the target band
      case RISK->price.compareTo(b.upper().multiply(BigDecimal.ONE.add(margin)))<=0;   // at or below the review level
    };
  }

  private static BigDecimal num(JsonNode n){
    if(n==null||!n.isNumber()&&!n.isTextual())return null;
    try{BigDecimal v=new BigDecimal(n.asText());return v.signum()>0?v.setScale(6,RoundingMode.HALF_UP):null;}
    catch(NumberFormatException e){return null;}
  }
}
