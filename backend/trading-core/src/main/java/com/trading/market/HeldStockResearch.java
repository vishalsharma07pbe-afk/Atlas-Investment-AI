package com.trading.market;

import java.math.BigDecimal;
import java.math.MathContext;
import java.time.Instant;
import java.util.*;
import com.fasterxml.jackson.databind.JsonNode;

/** Owner-local projection of manual equity positions and cached issuer evidence. */
final class HeldStockResearch {
  static final List<String> DOMAINS=List.of("price","history","corporate_actions","technical","annual","quarterly",
    "business_quality","financial_health","ownership","governance","sector_peers","valuation","announcements","news");
  private HeldStockResearch() {}

  static Map<String,Object> assess(List<Map<String,Object>> holdings,PortfolioThesisService.HeldEvidence evidence,Instant now){
    var rows=new ArrayList<Map<String,Object>>();
    var coverage=new LinkedHashMap<String,Map<String,Integer>>();
    DOMAINS.forEach(domain->coverage.put(domain,new TreeMap<>()));
    BigDecimal invested=BigDecimal.ZERO,value=BigDecimal.ZERO,pnl=BigDecimal.ZERO,change=BigDecimal.ZERO;
    int identified=0,costed=0,marked=0,paired=0,changed=0;
    for(var holding:holdings){
      var row=new LinkedHashMap<String,Object>(holding);
      boolean exact=row.get("instrument_id")!=null;
      if(exact)identified++;
      String key=exact?PortfolioThesisService.heldKey(row):null;
      JsonNode profile=exact?evidence.profiles().get(key):null;
      row.put("research",profile);
      row.put("research_delivery",profile!=null?Map.of("status","DELIVERED"):exact?
        Map.of("status","UNAVAILABLE","reason",evidence.unavailable().getOrDefault(key,"RESEARCH_PROFILE_MISSING")):
        Map.of("status","IDENTITY_REQUIRED","reason",Objects.toString(row.get("identity_basis"),"EXACT_LISTING_REQUIRED")));
      var price=profile==null?null:profile.path("domains").path("price");
      var listedMark=price!=null&&"FRESH".equals(price.path("status").asText())?positive(price.path("data").path("amount_inr")):null;
      var providerQuote=positive(row.remove("provider_mark"));
      Object providerTime=row.remove("provider_mark_at"),providerReceipt=row.remove("provider_mark_received_at");
      boolean useQuote=providerQuote!=null&&providerTime!=null&&(price==null||!"LIVE_QUOTE".equals(price.path("basis").asText()));
      var states=new LinkedHashMap<String,String>();
      for(String domain:DOMAINS){
        String status=profile==null?(exact?"UNAVAILABLE":"IDENTITY_REQUIRED"):profile.path("domains").path(domain).path("status").asText("MISSING");
        if("price".equals(domain)&&useQuote)status="FRESH";
        states.put(domain,status);
        coverage.get(domain).merge(status,1,Integer::sum);
      }
      row.put("evidence_status",states);
      var quantity=(BigDecimal)holding.get("quantity");
      var average=positive(holding.get("average_cost"));
      var cost=average==null?null:quantity.multiply(average);
      var mark=useQuote?providerQuote:listedMark;
      var prior=useQuote?listedMark:mark==null?null:positive(price.path("data").path("previous_close_inr"));
      if(useQuote){
        var data=new LinkedHashMap<String,Object>();
        data.put("amount_inr",mark);data.put("previous_close_inr",prior);
        row.put("price_evidence",Map.of("status","FRESH","as_of",providerTime,"retrieved_at",providerReceipt,
          "basis","RECENT_PROVIDER_LAST_TRADE","source","UPSTOX","data",data));
      }else row.put("price_evidence",price);
      var market=mark==null?null:quantity.multiply(mark);
      var gain=cost==null||market==null?null:market.subtract(cost);
      var daily=prior==null?null:mark.subtract(prior).multiply(quantity);
      row.put("invested_inr",cost);row.put("market_value_inr",market);row.put("unrealized_pl_inr",gain);
      row.put("unrealized_return_pct",gain==null?null:percent(gain,cost));
      row.put("day_change_inr",daily);
      row.put("day_change_pct",prior==null?null:percent(mark.subtract(prior),prior));
      if(cost!=null){invested=invested.add(cost);costed++;}
      if(market!=null){value=value.add(market);marked++;}
      if(gain!=null){pnl=pnl.add(gain);paired++;}
      if(daily!=null){change=change.add(daily);changed++;}
      rows.add(row);
    }
    for(var row:rows){
      var market=(BigDecimal)row.get("market_value_inr");
      row.put("equity_weight_pct",market==null?null:percent(market,value));
    }
    var summary=new LinkedHashMap<String,Object>();
    summary.put("holding_count",rows.size());summary.put("exact_count",identified);summary.put("costed_count",costed);
    summary.put("priced_count",marked);summary.put("pnl_count",paired);summary.put("day_change_count",changed);
    summary.put("invested_inr",costed==0?null:invested);summary.put("verified_market_value_inr",marked==0?null:value);
    summary.put("covered_unrealized_pl_inr",paired==0?null:pnl);
    summary.put("covered_day_change_inr",changed==0?null:change);
    summary.put("weight_basis","VERIFIED_MARKS_OF_PRICED_EQUITY_HOLDINGS");
    return Map.of("methodology","HELD-STOCK-RESEARCH-1","generated_at",now,"scope","OWNER_LOCAL_HELD_EQUITY_ONLY",
      "summary",summary,"coverage",coverage,"holdings",rows,
      "pnl_basis","GROSS_UNREALIZED_EXCLUDING_DIVIDENDS_FEES_AND_TAX");
  }

  private static BigDecimal positive(Object value){
    BigDecimal decimal=value instanceof BigDecimal n?n:value instanceof JsonNode j&&j.isNumber()?j.decimalValue():null;
    return decimal!=null&&decimal.signum()>0?decimal:null;
  }

  private static BigDecimal percent(BigDecimal value,BigDecimal basis){
    return value.multiply(BigDecimal.valueOf(100)).divide(basis,MathContext.DECIMAL64);
  }
}
