package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import java.time.DateTimeException;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.*;

/** Interpret the already validated, exact holding research. No provider or model calls. */
final class HeldStockDecisionEvidence {
  static final MathContext MC=MathContext.DECIMAL64;
  static final BigDecimal ZERO=BigDecimal.ZERO;
  private static final BigDecimal HUNDRED=BigDecimal.valueOf(100);
  private static final Set<String> AUDIT_BREAKS=Set.of("ADVERSE_OPINION","DISCLAIMER_OF_OPINION");
  private static final Set<String> THESIS_EVENTS=Set.of("AUDITOR","GOING_CONCERN","REGULATORY");
  private HeldStockDecisionEvidence(){}

  record Thesis(String state,String confidence,String reason,boolean independentlyCorroborated,boolean materialEvent) {}
  record Timing(BigDecimal reference,BigDecimal atr,BigDecimal support,BigDecimal resistance,BigDecimal tick,
                boolean weakness,boolean confirmed,boolean liquid,String asOf,String kind) {}
  record Valuation(JsonNode model,BigDecimal bear,BigDecimal base,BigDecimal bull,boolean modelsAgree) {}
  record Levels(BigDecimal entryLow,BigDecimal entryHigh,BigDecimal riskReview,BigDecimal targetLow,BigDecimal targetHigh) {}

  static BigDecimal number(JsonNode node){
    if(!node.isNumber()||!Double.isFinite(node.asDouble()))return null;
    BigDecimal n=node.decimalValue();
    return n.abs().compareTo(new BigDecimal("1000000000000000"))<=0?n:null;
  }
  static BigDecimal positive(JsonNode node){
    BigDecimal value=number(node);
    return value!=null&&value.signum()>0?value:null;
  }
  static boolean current(JsonNode domain){
    return Set.of("FRESH","PARTIAL").contains(domain.path("status").asText())&&domain.path("data").isObject();
  }
  static boolean fresh(JsonNode domain){return "FRESH".equals(domain.path("status").asText())&&current(domain);}
  static LocalDate date(JsonNode node){
    String value=node.asText();
    try{
      if(value.length()==7)return YearMonth.parse(value).atEndOfMonth();
      return LocalDate.parse(value.length()>10?value.substring(0,10):value);
    }catch(DateTimeException ex){return null;}
  }
  static boolean within(JsonNode asOf,LocalDate today,int days){
    LocalDate period=date(asOf);
    return period!=null&&!period.isAfter(today)&&!period.isBefore(today.minusDays(days));
  }
  static boolean digest(JsonNode value){return value.isTextual()&&value.asText().matches("[a-f0-9]{64}");}
  static JsonNode metric(JsonNode rows,String name){
    for(JsonNode row:rows)if(name.equals(row.path("metric").asText()))return row;
    return com.fasterxml.jackson.databind.node.MissingNode.getInstance();
  }
  private static boolean negative(BigDecimal value){return value!=null&&value.signum()<0;}
  private static boolean positiveValue(BigDecimal value){return value!=null&&value.signum()>0;}
  private static boolean declining(JsonNode metric){
    BigDecimal latest=number(metric.path("latest_value")),prior=number(metric.path("previous_value"));
    return latest!=null&&prior!=null&&latest.compareTo(prior)<0;
  }

  static Thesis thesis(JsonNode domains,LocalDate today){
    JsonNode annual=domains.path("annual"),quarter=domains.path("quarterly");
    boolean officialAnnual=fresh(annual)&&within(annual.path("as_of"),today,550)&&digest(annual.path("data").path("source_sha256"));
    boolean officialQuarter=fresh(quarter)&&within(quarter.path("as_of"),today,150)&&digest(quarter.path("data").path("source_sha256"));
    for(JsonNode event:domains.path("announcements").path("data").path("independent_events")){
      LocalDate expires=date(event.path("expires_on")),reviewed=date(event.path("reviewed_on"));
      if(current(domains.path("announcements"))&&digest(event.path("review_sha256"))&&digest(event.path("source_sha256"))&&
         "ADVERSE".equals(event.path("assessment").asText())&&THESIS_EVENTS.contains(event.path("event_category").asText())&&
         expires!=null&&reviewed!=null&&!reviewed.isAfter(today)&&!expires.isBefore(today))
        return new Thesis("INVALIDATED","HIGH","INDEPENDENT_ADVERSE_THESIS_EVENT",true,true);
    }
    if(officialAnnual&&AUDIT_BREAKS.contains(annual.path("data").path("audit_opinion").asText()))
      return new Thesis("INVALIDATED","HIGH","ISSUER_REPORTED_ADVERSE_OR_DISCLAIMED_AUDIT",true,true);
    if("WITHHELD".equals(annual.path("status").asText())||"WITHHELD".equals(quarter.path("status").asText())||
       "WITHHELD".equals(domains.path("governance").path("status").asText()))
      return new Thesis("INSUFFICIENT_EVIDENCE","LIMITED","CONFLICTING_ISSUER_EVIDENCE",false,true);

    JsonNode annualData=annual.path("data"),quarterData=quarter.path("data");
    var annualTrends=officialAnnual?annualData.path("provider_comparisons"):annualData;
    if("CONFLICTING_HISTORICAL_ANCHORS".equals(quarterData.path("issuer_comparison_status").asText()))
      return new Thesis("INSUFFICIENT_EVIDENCE","LIMITED","CONFLICTING_ISSUER_EVIDENCE",false,true);
    boolean archivedComparisons=officialQuarter&&quarterData.path("issuer_comparisons").isObject();
    var quarterTrends=officialQuarter?(archivedComparisons?
      quarterData.path("issuer_comparisons"):quarterData.path("provider_comparisons")):quarterData;
    var earnings=metric(annualTrends.path("items"),"NET_PROFIT");
    var revenue=metric(annualTrends.path("items"),"REVENUE");
    var quarterEarnings=metric(quarterTrends.path("items"),"net_profit");
    var quarterRevenue=metric(quarterTrends.path("items"),"revenue");
    BigDecimal auditedProfit=number(annualData.path("year_to_date").path("net_profit"));
    BigDecimal filedQuarter=number(quarterData.path("quarter").path("net_profit"));
    BigDecimal annualProfit=officialAnnual&&auditedProfit!=null?auditedProfit:number(earnings.path("latest_value"));
    BigDecimal quarterProfit=officialQuarter&&filedQuarter!=null?filedQuarter:number(quarterEarnings.path("latest_value"));
    BigDecimal recentGrowth=number(quarterEarnings.path("year_over_year_growth_percent"));
    BigDecimal priorGrowth=number(quarterEarnings.path("prior_year_over_year_growth_percent"));
    BigDecimal recentRevenue=number(quarterRevenue.path("year_over_year_growth_percent"));
    boolean annualCurrent=current(annual)&&within(annual.path("as_of"),today,550);
    boolean quarterCurrent=current(quarter)&&within(quarter.path("as_of"),today,150);
    boolean subsequentQuarter=annualCurrent&&quarterCurrent&&date(quarter.path("as_of")).isAfter(date(annual.path("as_of")));
    boolean annualProviderMatched=date(earnings.path("latest_period"))!=null&&
      date(earnings.path("latest_period")).equals(date(annual.path("as_of")))&&
      Objects.equals(date(revenue.path("latest_period")),date(annual.path("as_of")));
    boolean corroborated=officialAnnual&&officialQuarter&&subsequentQuarter;
    String confidence=corroborated?"HIGH":subsequentQuarter?"MODERATE":"LIMITED";
    JsonNode governance=domains.path("governance");
    for(JsonNode signal:governance.path("data").path("findings"))
      if(current(governance)&&Set.of("ISSUER_REPORTED_AUDIT_QUALIFICATION_REVIEW",
        "ISSUER_REPORTED_PROMOTER_ENCUMBRANCE_REVIEW","POSITIVE_PROFIT_NEGATIVE_OPERATING_CASH_FLOW_REVIEW").contains(signal.asText()))
        return new Thesis("WEAKENING","MODERATE","ISSUER_GOVERNANCE_OR_CASH_FLOW_REVIEW",false,true);

    if(subsequentQuarter&&negative(annualProfit)&&negative(quarterProfit))
      return new Thesis("WEAKENING",confidence,"LOSSES_IN_ANNUAL_AND_MORE_RECENT_QUARTER",corroborated,false);
    BigDecimal operatingCash=number(annualData.path("cash_flow_ytd").path("operating_cash_flow_cr"));
    if(corroborated&&negative(operatingCash)&&negative(quarterProfit)&&negative(recentRevenue))
      return new Thesis("WEAKENING","HIGH","FILED_OPERATING_CASH_DEFICIT_AND_QUARTERLY_LOSS",true,false);
    if(subsequentQuarter&&annualProviderMatched&&declining(earnings)&&declining(revenue)&&
       negative(recentGrowth)&&negative(priorGrowth)&&negative(recentRevenue))
      return new Thesis("WEAKENING",confidence,"PERSISTENT_EARNINGS_AND_REVENUE_DETERIORATION",corroborated,false);
    if(annualCurrent&&quarterCurrent&&!subsequentQuarter)
      return new Thesis("INSUFFICIENT_EVIDENCE","LIMITED","QUARTER_MUST_FOLLOW_ANNUAL_PERIOD",false,false);
    if(!subsequentQuarter||!positiveValue(annualProfit)||!positiveValue(quarterProfit))
      return new Thesis("INSUFFICIENT_EVIDENCE","LIMITED","CURRENT_COMPARABLE_ANNUAL_AND_QUARTERLY_EARNINGS_REQUIRED",false,false);
    if(corroborated&&archivedComparisons&&positiveValue(recentGrowth)&&positiveValue(recentRevenue))
      return new Thesis("IMPROVING","HIGH","ISSUER_MATCHED_QUARTER_IMPROVED_AND_FISCAL_PROFIT_POSITIVE",true,false);
    if(annualProviderMatched&&positiveValue(recentGrowth)&&positiveValue(recentRevenue)&&
       positiveValue(number(earnings.path("change_percent")))&&positiveValue(number(revenue.path("change_percent"))))
      return new Thesis("IMPROVING",confidence,"MATCHED_ANNUAL_AND_QUARTERLY_REVENUE_AND_PROFIT_IMPROVED",corroborated,false);
    if(annualProviderMatched&&declining(earnings)&&negative(recentGrowth))
      return new Thesis("WEAKENING",confidence,"ANNUAL_AND_QUARTERLY_PROFIT_WEAKNESS",corroborated,false);
    if(negative(recentGrowth)||negative(recentRevenue))
      return new Thesis("STABLE",confidence,"PROFITABLE_WITH_RECENT_OPERATING_PRESSURE",corroborated,false);
    if(!corroborated&&(recentGrowth==null||recentRevenue==null||!annualProviderMatched))
      return new Thesis("INSUFFICIENT_EVIDENCE","LIMITED","COMPARABLE_GROWTH_EVIDENCE_REQUIRED",false,false);
    return new Thesis("STABLE",confidence,"POSITIVE_ANNUAL_AND_QUARTERLY_EARNINGS",corroborated,false);
  }

  static Timing timing(JsonNode row,JsonNode domains){
    JsonNode history=domains.path("history"),tech=domains.path("technical"),price=row.path("price_evidence");
    JsonNode last=history.path("data").path("bars");
    JsonNode indicators=tech.path("data").path("indicators");
    if(!fresh(history)||!fresh(tech)||!fresh(price)||!last.isArray()||last.isEmpty())return null;
    JsonNode bar=last.get(last.size()-1);
    LocalDate day=date(tech.path("as_of")),anchorDay=date(history.path("as_of")),priceDay=date(price.path("as_of"));
    if(day==null||!day.equals(anchorDay)||!day.equals(date(bar.path("trade_date")))||priceDay==null||priceDay.isBefore(day))return null;
    String priceBasis=price.path("basis").asText();
    boolean intraday=Set.of("LIVE_QUOTE","RECENT_PROVIDER_LAST_TRADE").contains(priceBasis);
    if(!intraday&&!priceDay.equals(day))return null;
    BigDecimal mark=positive(price.path("data").path("amount_inr"));
    BigDecimal rawAnchor=intraday&&priceDay.isAfter(day)?positive(price.path("data").path("previous_close_inr")):mark;
    BigDecimal close=positive(bar.path("close")),tick=positive(row.path("tick_size"));
    BigDecimal atr=positive(indicators.path("atr_14")),ma20=positive(indicators.path("sma_20")),ma50=positive(indicators.path("sma_50"));
    BigDecimal relativeVolume=number(indicators.path("relative_volume_20")),momentum=number(indicators.path("momentum_20d"));
    if(mark==null||close==null||rawAnchor==null||atr==null||ma20==null||ma50==null||momentum==null||relativeVolume==null)return null;
    boolean weak=mark.compareTo(ma50)<0&&ma20.compareTo(ma50)<0&&negative(momentum);
    boolean liquid=positiveValue(number(bar.path("volume")))&&relativeVolume.compareTo(new BigDecimal("0.50"))>=0;
    boolean confirmed=!weak&&mark.compareTo(ma20)>=0&&relativeVolume.compareTo(BigDecimal.ONE)>=0&&
      !negative(number(indicators.path("momentum_1d")))&&number(indicators.path("momentum_1d"))!=null;
    BigDecimal support=null,resistance=null;
    boolean recordedRecentCapitalAction=false;
    for(JsonNode action:domains.path("corporate_actions").path("data").path("recorded_capital_actions")){
      LocalDate actionDay=date(action.path("date"));
      if(actionDay!=null&&!actionDay.isBefore(day.minusDays(30))&&!"DIVIDEND".equals(action.path("action_type").asText()))
        recordedRecentCapitalAction=true;
    }
    if(close.subtract(rawAnchor).abs().compareTo(tick==null?ZERO:tick)<=0&&
       current(domains.path("corporate_actions"))&&!recordedRecentCapitalAction){
      JsonNode levels=tech.path("data").path("price_levels");
      for(JsonNode candidate:levels.path("support")){
        BigDecimal value=positive(candidate);
        if(value!=null&&value.compareTo(mark)<=0&&(support==null||value.compareTo(support)>0))support=value;
      }
      for(JsonNode candidate:levels.path("resistance")){
        BigDecimal value=positive(candidate);
        if(value!=null&&value.compareTo(mark)>0&&(resistance==null||value.compareTo(resistance)<0))resistance=value;
      }
    }
    return new Timing(mark,atr,support,resistance,tick,weak,confirmed,liquid,day.toString(),priceBasis);
  }

  static Valuation valuation(JsonNode row,JsonNode domains,LocalDate today){
    JsonNode domain=domains.path("valuation"),report=domain.path("data").path("reviewed_scenarios");
    if(!current(domain)||!report.path("qualified").isBoolean()||report.path("qualified").asBoolean()||
       !digest(report.path("signed_issuer_review_sha256"))||!digest(report.path("assumption_policy").path("sha256"))||
       !within(report.path("price_date"),today,5)||
       !Objects.equals(date(report.path("price_date")),date(domains.path("history").path("as_of"))))return null;
    JsonNode versions=report.path("models");
    String status=report.path("status").asText();
    if("RECONCILED_FINANCIAL_CONDITIONAL_SCENARIOS".equals(status))
      return model(versions.path("RESIDUAL_INCOME"),row.path("isin"),report,true);
    if(!"RECONCILED_CONDITIONAL_SCENARIOS".equals(status))return null;
    Valuation fcff=model(versions.path("FCFF"),row.path("isin"),report,false);
    Valuation fcfe=model(versions.path("FCFE"),row.path("isin"),report,false);
    if(fcff==null||fcfe==null)return null;
    Valuation conservative=fcff.base.compareTo(fcfe.base)<=0?fcff:fcfe;
    boolean overlap=fcff.bear.max(fcfe.bear).compareTo(fcff.bull.min(fcfe.bull))<=0;
    return new Valuation(conservative.model,fcff.bear.min(fcfe.bear),conservative.base,
      fcff.bull.max(fcfe.bull),overlap);
  }

  private static Valuation model(JsonNode model,JsonNode isin,JsonNode report,boolean financial){
    if(!model.path("isin").equals(isin)||!"OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO".equals(model.path("status").asText())||
       !model.path("qualified").isBoolean()||model.path("qualified").asBoolean()||
       !model.path("price_date").equals(report.path("price_date"))||
       !model.path("source_hashes").isArray()||model.path("source_hashes").size()<3)return null;
    for(JsonNode hash:model.path("source_hashes"))if(!digest(hash))return null;
    JsonNode cases=model.path("scenarios");
    if(!cases.isArray()||cases.size()!=3)return null;
    BigDecimal[] values=new BigDecimal[3];
    for(int i=0;i<3;i++){
      JsonNode c=cases.get(i);
      if(!List.of("BEAR","BASE","BULL").get(i).equals(c.path("case").asText())||
         positive(c.path("discount_percent"))==null||number(c.path("terminal_growth_percent"))==null||
         (financial?number(c.path("roe_percent")):number(c.path("growth_percent")))==null)return null;
      values[i]=number(c.path("conditional_value_per_share"));
      if(values[i]==null||values[i].signum()<0||(i>0&&values[i-1].compareTo(values[i])>0))return null;
    }
    return new Valuation(model,values[0],values[1],values[2],true);
  }

  static Levels levels(Timing timing,Valuation valuation,Thesis thesis){
    if(timing==null||timing.tick==null||!timing.liquid||thesis.materialEvent)return new Levels(null,null,null,null,null);
    BigDecimal risk=timing.support==null?null:tick(timing.support.subtract(timing.atr),timing.tick,RoundingMode.DOWN);
    if(risk!=null&&(risk.signum()<=0||risk.compareTo(timing.reference)>=0))risk=null;
    if(valuation==null||!valuation.modelsAgree||risk==null||
       !Set.of("IMPROVING","STABLE").contains(thesis.state)||!thesis.independentlyCorroborated||
       "PROFITABLE_WITH_RECENT_OPERATING_PRESSURE".equals(thesis.reason))
      return new Levels(null,null,risk,null,null);
    BigDecimal entryLow=null,entryHigh=null,targetLow=null,targetHigh=null;
    if(!timing.weakness&&timing.reference.compareTo(valuation.base)<0){
      BigDecimal swing=timing.atr.divide(BigDecimal.valueOf(2),MC);
      BigDecimal lower=tick(timing.support.subtract(swing),timing.tick,RoundingMode.UP);
      BigDecimal upper=tick(timing.support.add(swing).min(valuation.base.subtract(timing.atr)),timing.tick,RoundingMode.DOWN);
      if(lower.compareTo(risk)>0&&lower.compareTo(upper)<=0){entryLow=lower;entryHigh=upper;}
    }
    if(timing.resistance!=null&&!timing.weakness){
      BigDecimal a=tick(timing.resistance.subtract(timing.atr.divide(BigDecimal.valueOf(2),MC))
          .max(timing.reference.add(timing.tick)),timing.tick,RoundingMode.UP);
      BigDecimal b=tick(timing.resistance.add(timing.atr.divide(BigDecimal.valueOf(2),MC))
          .min(valuation.bull),timing.tick,RoundingMode.DOWN);
      if(a.compareTo(b)<=0&&(entryHigh==null||a.compareTo(entryHigh)>0)){targetLow=a;targetHigh=b;}
    }
    return new Levels(entryLow,entryHigh,risk,targetLow,targetHigh);
  }

  private static BigDecimal tick(BigDecimal price,BigDecimal tick,RoundingMode round){return price.divide(tick,0,round).multiply(tick);}

  static List<Map<String,Object>> causes(Thesis thesis,Timing timing,Valuation valuation,JsonNode market,JsonNode sector){
    var result=new ArrayList<Map<String,Object>>();
    if(thesis.materialEvent&&"INVALIDATED".equals(thesis.state))
      result.add(cause("MATERIAL_ISSUER_EVENT","CONFIRMED_EVIDENCE","An independently reviewed adverse event or an adverse audit opinion requires a thesis review.",
        "INDEPENDENT_ADVERSE_THESIS_EVENT".equals(thesis.reason)?"announcements":"annual"));
    if(thesis.materialEvent&&"WEAKENING".equals(thesis.state))
      result.add(cause("ISSUER_RISK_DISCLOSURE","SUPPORTED_EXPLANATION","A filed governance or cash-flow concern warrants reassessment.",
        "governance"));
    else if("WEAKENING".equals(thesis.state))
      result.add(cause("STRUCTURAL_FUNDAMENTAL_DETERIORATION",thesis.independentlyCorroborated?"SUPPORTED_EXPLANATION":"PLAUSIBLE_HYPOTHESIS",
        "Weakness across reporting periods may be contributing. Review whether operating performance can stabilize.","annual","quarterly"));
    if("PROFITABLE_WITH_RECENT_OPERATING_PRESSURE".equals(thesis.reason))
      result.add(cause("POTENTIALLY_TEMPORARY_BUSINESS_CHALLENGE","PLAUSIBLE_HYPOTHESIS",
        "Recent results show operating pressure while annual and latest quarterly earnings remain positive. Its duration is unknown.","annual","quarterly"));
    alignedCause(market,timing,"MARKET_WEAKNESS","The stock and broad market fell over the same sessions. Market weakness may be contributing.",result);
    JsonNode broad=market.path("windows").path("20"),industry=sector.path("windows").path("20");
    BigDecimal broadReturn=number(broad.path("index_return_percent")),sectorReturn=number(industry.path("index_return_percent"));
    if(broadReturn!=null&&sectorReturn!=null&&sectorReturn.compareTo(broadReturn)<0&&
       broad.path("dates_digest").equals(industry.path("dates_digest")))
      alignedCause(sector,timing,"SECTOR_WEAKNESS","The stock and its mapped sector index fell over the same sessions, and the sector underperformed the broad index.",result);
    if(timing!=null&&valuation!=null&&valuation.modelsAgree&&timing.weakness&&timing.reference.compareTo(valuation.base)>0&&
       Set.of("STABLE","IMPROVING").contains(thesis.state))
      result.add(cause("VALUATION_CORRECTION","PLAUSIBLE_HYPOTHESIS",
         "Price weakness alongside positive earnings and a premium to the reviewed base case is consistent with repricing.","valuation","technical","annual"));
    if(timing!=null&&timing.weakness)
      result.add(cause("TECHNICAL_WEAKNESS","SUPPORTED_EXPLANATION",
        "Price, the moving-average trend and recent momentum point to technical weakness.","technical","history"));
    if(result.isEmpty())result.add(cause("UNKNOWN","UNKNOWN","The available matched evidence does not establish a dominant cause."));
    return List.copyOf(result.subList(0,Math.min(3,result.size())));
  }

  private static void alignedCause(JsonNode comparison,Timing timing,String code,String text,List<Map<String,Object>> out){
    JsonNode row=comparison.path("windows").path("20");
    BigDecimal stock=number(row.path("stock_return_percent")),index=number(row.path("index_return_percent"));
    if(timing!=null&&"MATCHED_PRICE_INDEX_OBSERVATIONS".equals(comparison.path("status").asText())&&
       timing.asOf.equals(row.path("last_date").asText())&&digest(row.path("dates_digest"))&&negative(stock)&&
       index!=null&&index.compareTo(BigDecimal.valueOf(-2))<=0)
      out.add(cause(code,"SUPPORTED_EXPLANATION",text,code.equals("MARKET_WEAKNESS")?"market_comparison":"sector_comparison","history"));
  }

  private static Map<String,Object> cause(String code,String support,String text,String... refs){
    return Map.of("code",code,"support",support,"reason",text,"evidence",List.of(refs));
  }

  static BigDecimal percent(BigDecimal value,BigDecimal denominator){
    return value==null||denominator==null||denominator.signum()<=0?null:value.multiply(HUNDRED).divide(denominator,MC);
  }
}
