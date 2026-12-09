package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.*;
import java.util.*;

/** Owner-local integration of existing evidence. Review priority is not trade priority. */
final class PortfolioDecisionReview {
  private PortfolioDecisionReview(){}
  static final String VERSION="PORTFOLIO-DECISION-REVIEW-1";
  private static final Set<String> CALM=Set.of("HOLD_MONITOR","COMPARE_FOR_ACCUMULATION");
  private static final Map<String,Integer> HOLDING_PRIORITY=Map.of(
      "REVIEW_REDUCTION",10,"PAUSE_ADDITIONS",12,"REASSESS_THESIS",14,
      "REBALANCE_REVIEW",16,"HOLD_PENDING_EVIDENCE",18,
      "COMPARE_FOR_ACCUMULATION",70,"HOLD_MONITOR",80);
  private record Task(int priority,String kind,String label,String state){}
  private record Holding(double value,String action){}
  static Map<String,Object> assess(JsonNode review,JsonNode manual,JsonNode sizing,
      CapitalMandate mandate,PortfolioCashReconciliation.Result cash,Instant now){
    var out=new LinkedHashMap<String,Object>();
    out.put("methodology",VERSION);out.put("scope","OWNER_LOCAL_RESEARCH_ONLY");
    out.put("notice","Review priority is an evidence and liquidity checklist, not a ranked buy/sell recommendation. Each alternative is independent. No order, forecast, verified tax liability or use of unsettled proceeds.");
    out.put("queue",List.of());
    out.put("rebalancing",Map.of("status","CURRENT_OWNER_EVIDENCE_REQUIRED"));
    if(!OwnerCapitalSizing.reviewCurrent(OwnerCapitalSizing.timestamp(review.path("generated_at")),now)
        ||!"PORTFOLIO-INTEGRATED-1".equals(review.path("allocation_review_version").asText())
        ||!"OWNER_LOCAL".equals(review.path("investment_analysis").path("scope").asText())){
      out.put("status","CURRENT_OWNER_EVIDENCE_REQUIRED");return out;
    }
    List<Task> queue=new ArrayList<>();
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    if(!cash.usable()||!mandate.valid(today))
      queue.add(new Task(0,"CAPITAL","Verify cash and current research mandate","CASH_OR_MANDATE_EVIDENCE_REQUIRED"));
    var sip=manual.path("nextInstallmentBudget");
    String sipState=sip.path("status").asText("SIP_SCHEDULE_EVIDENCE_REQUIRED");
    if(!"RECORDED_CASH_COVERS_NEXT_INSTALLMENTS".equals(sipState))
      queue.add(new Task(1,"SIP","Review reserve and recorded SIP commitments",sipState));
    else if(sip.path("planCount").asInt(0)>0)
      queue.add(new Task(40,"SIP","Review next recorded SIP installments",sipState));
    var holdings=review.path("holdings");
    boolean complete=holdings.isArray()&&holdings.size()==review.path("holding_count").asInt(-1)
        &&holdings.size()<=200&&(holdings.isEmpty()||review.path("investment_analysis").path("recent_weight_coverage").asBoolean(false));
    Map<String,Holding> positions=new TreeMap<>();
    if(holdings.isArray()&&holdings.size()<=200)for(JsonNode h:holdings){
      String key=identity(h);
      double value=num(h,"recorded_market_value");
      String action=h.path("investment_analysis").path("action").asText("HOLD_PENDING_EVIDENCE");
      if(!HOLDING_PRIORITY.containsKey(action))action="HOLD_PENDING_EVIDENCE";
      if(key==null||!Double.isFinite(value)||value<0||value>1e14||!h.path("recorded_valuation_recent").asBoolean(false)){
        complete=false;continue;
      }
      if(value>0){
        Holding prior=positions.get(key);
        if(prior!=null){
          // Do not derive rebalancing decisions from ambiguous duplicate lots.
          complete=false;
          if(HOLDING_PRIORITY.get(prior.action())<HOLDING_PRIORITY.get(action))action=prior.action();
          value+=prior.value();
        }
        positions.put(key,new Holding(value,action));
      }
    }
    if(!complete)queue.add(new Task(2,"HOLDINGS","Reconcile exact holdings and current values","OWNER_EVIDENCE_INCOMPLETE"));
    for(var entry:positions.entrySet()){
      String action=entry.getValue().action();
      queue.add(new Task(HOLDING_PRIORITY.get(action),"HOLDING","Review holding "+entry.getKey(),action));
    }
    var attention=review.path("portfolio_level_risk").path("attention");
    if(attention.isArray()&&!attention.isEmpty())
      queue.add(new Task(8,"RISK","Review portfolio concentration, benchmark and look-through findings","RISK_ATTENTION"));
    var rebalance=complete?rebalance(review,manual,mandate,cash,today,positions):
        Map.<String,Object>of("status","OWNER_EVIDENCE_INCOMPLETE");
    out.put("rebalancing",rebalance);
    if(positions.size()>1)
      queue.add(new Task(30,"REBALANCE","Review whole-portfolio rebalance",String.valueOf(rebalance.get("status"))));
    String sizingState=sizing.path("status").asText("PUBLIC_POLICY_UNAVAILABLE");
    queue.add(new Task(60,"CAPITAL","Review new-capital research or retain cash",sizingState));
    queue.sort(Comparator.comparingInt(Task::priority).thenComparing(Task::kind).thenComparing(Task::label));
    var result=new ArrayList<Map<String,Object>>();
    int rank=0;
    for(Task task:queue)result.add(Map.of("rank",++rank,"kind",task.kind(),"label",task.label(),"state",task.state()));
    out.put("queue",List.copyOf(result));out.put("status","REVIEW_AVAILABLE");
    return out;
  }
  private static Map<String,Object> rebalance(JsonNode review,JsonNode manual,CapitalMandate mandate,
      PortfolioCashReconciliation.Result cash,LocalDate today,Map<String,Holding> positions){
    var out=new LinkedHashMap<String,Object>();
    out.put("status","HISTORICAL_EVIDENCE_REQUIRED");
    if(positions.size()<2||positions.size()>12)return out;
    boolean funds=positions.keySet().stream().anyMatch(k->k.startsWith("F:"));
    String scope=funds?"MIXED_ALLOCATION":"DIRECT_EQUITY_ALLOCATION";
    var report=review.path("equity_correlation").path(funds?"cross_asset_allocation":"historical_allocation");
    var validation=report.path("chronological_validation");
    double total=positions.values().stream().mapToDouble(Holding::value).sum();
    if(!"HISTORICAL_COMPARISON_AVAILABLE".equals(report.path("status").asText())||
        !"CONDITIONAL_HOLDOUT_AVAILABLE".equals(validation.path("status").asText())||
        !Double.isFinite(total)||total<=0||
        !(Math.abs(num(report,funds?"recorded_value":"direct_equity_value")-total)<=.01))return out;
    String selected=validation.path("selected_kind").asText();
    if(!Set.of("CURRENT_WEIGHTS","HALFWAY_TO_EQUAL","EQUAL_WEIGHTS",PortfolioAllocationValidation.OPTIMIZED).contains(selected))return out;
    JsonNode target=unique(report.path("alternatives"),"kind",selected);
    JsonNode baseline=unique(validation.path("metrics"),"kind","CURRENT_WEIGHTS");
    JsonNode metric=unique(validation.path("metrics"),"kind",selected);
    if(target==null||baseline==null||metric==null)return out;
    double vol=num(metric,"holdoutVolatilityPercent"),baseVol=num(baseline,"holdoutVolatilityPercent");
    double gross=num(metric,"holdoutGrossReturnPercent"),baseGross=num(baseline,"holdoutGrossReturnPercent");
    if(!(vol>=0&&baseVol>=0&&gross> -100&&baseGross> -100))return out;
    out.put("scope",scope);out.put("selectedKind",selected);
    out.put("holdoutVolatilityPercent",vol);out.put("baselineHoldoutVolatilityPercent",baseVol);
    out.put("holdoutGrossReturnPercent",gross);out.put("baselineHoldoutGrossReturnPercent",baseGross);
    if("CURRENT_WEIGHTS".equals(selected)){out.put("status","BASELINE_SELECTED");return out;}
    var blockers=new LinkedHashSet<String>();
    if(!mandate.valid(today)||!cash.usable())blockers.add("Current mandate and cash evidence required.");
    if(vol>=baseVol-1e-9)blockers.add("Earlier-sample selection did not reduce later-sample variability.");
    Set<String> seen=new HashSet<>();
    double weightTotal=0,turnover=0;
    boolean equityIncrease=false;
    for(JsonNode w:target.path("weights")){
      String raw=w.path(funds?"identity":"isin").asText();
      String key=raw.startsWith("AMFI:")?"F:"+raw.substring(5):"S:"+raw;
      Holding position=positions.get(key);
      double weight=num(w,"weightPercent");
      if(position==null||!seen.add(key)||!(weight>=0&&weight<=100)){
        blockers.add("Target weights do not reconcile with exact recorded holdings.");continue;
      }
      double current=100*position.value()/total;
      weightTotal+=weight;turnover+=Math.abs(weight-current)/2;
      if(weight>current+1e-6){
        if(!mandate.valid(today)||!mandate.assets().contains(key.startsWith("F:")?"MUTUAL_FUND":"EQUITY")||
            mandate.exclusions().contains(key)||weight>mandate.maxPositionPercent()+1e-6||!CALM.contains(position.action()))
          blockers.add("Target increases an exposure restricted by the mandate or current holding review.");
        if(key.startsWith("S:"))equityIncrease=true;
      }
    }
    if(seen.size()!=positions.size()||Math.abs(weightTotal-100)>1e-6||!Double.isFinite(turnover))
      blockers.add("Target weights do not reconcile with exact recorded holdings.");
    if(funds&&equityIncrease)
      blockers.add("Reconcile complete underlying fund exposure before increasing direct equity.");
    if(turnover>25.000001)blockers.add("Target exceeds the illustrative 25% one-way turnover bound.");
    JsonNode choice=null;
    for(JsonNode row:manual.path("choices"))if("REBALANCE_HYPOTHETICAL".equals(row.path("kind").asText())&&
        scope.equals(row.path("scope").asText())&&selected.equals(row.path("scenario").asText())){
      if(choice!=null){choice=null;break;}choice=row;
    }
    double cost=choice==null?Double.NaN:num(choice,"conditionalAfterSettlementCashRequired");
    double purchase=choice==null?Double.NaN:num(choice,"purchaseNotional"),sale=choice==null?Double.NaN:num(choice,"saleNotional");
    if(choice==null||!"CONDITIONAL_COMPONENTS_AVAILABLE".equals(choice.path("status").asText())||
        !(cost>=0&&cost<total&&sale>0&&Math.abs(purchase-sale)<=.01&&Math.abs(sale-total*turnover/100)<=.02)){
      blockers.add("Complete matched provisional sale, exit-load and tax-cost evidence required.");
    }else{
      double after=100*((1+gross/100)*(1-cost/total)-1);
      out.put("holdoutAfterConditionalCostsPercent",after);
      if(after<baseGross-1e-9)blockers.add("Current conditional costs erase the later-sample return comparison.");
      double headroom=num(choice,"conditionalCashAfterNextInstallmentsWithoutSaleProceeds");
      if(!Double.isFinite(headroom)||headroom<0)
        blockers.add("Current cash cannot be shown to pre-fund the scenario and next SIP installments.");
    }
    // Even if provisional cost and historical evidence support comparison,
    // no disposal is qualified by the local journal or a hypothetical settlement.
    blockers.add("Actual settlement and statutory tax lots are unverified.");
    out.put("blockers",List.copyOf(blockers));
    out.put("status","CONDITIONAL_EVIDENCE_REQUIRED");
    return out;
  }
  private static JsonNode unique(JsonNode rows,String field,String value){
    JsonNode result=null;
    if(!rows.isArray()||rows.size()>20)return null;
    for(JsonNode row:rows)if(value.equals(row.path(field).asText())){
      if(result!=null)return null;result=row;
    }
    return result;
  }
  private static String identity(JsonNode h){
    String type=h.path("asset_type").asText(),isin=h.path("isin").asText(),scheme=h.path("exact_scheme_code").asText();
    if("EQUITY".equals(type)&&isin.matches("INE[A-Z0-9]{9}"))return "S:"+isin;
    if("MUTUAL_FUND".equals(type)&&scheme.matches("[1-9][0-9]{5,8}")&&scheme.equals(h.path("symbol").asText()))return "F:"+scheme;
    return null;
  }
  private static double num(JsonNode row,String field){
    var n=row.path(field);
    return n.isNumber()&&Double.isFinite(n.asDouble())?n.asDouble():Double.NaN;
  }
}
