package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

/** One owner-local view of existing hold, rebalancing and SIP comparisons. */
final class PortfolioManualChoices {
  private PortfolioManualChoices(){}
  static final String VERSION="MANUAL-PORTFOLIO-CHOICES-1";

  /** Check provisional alternatives against recorded spendable cash only.
   * Never assume hypothetical or unsettled sale proceeds are available. */
  static JsonNode withBudget(JsonNode raw,CapitalMandate mandate,
      PortfolioCashReconciliation.Result cash,LocalDate today) {
    if(!(raw instanceof ObjectNode original)||
        !"OWNER_LOCAL_RESEARCH_ONLY".equals(raw.path("scope").asText())||
        !raw.path("choices").isArray())return raw;
    ObjectNode result=original.deepCopy();
    boolean usable=cash.usable()&&mandate.valid(today);
    BigDecimal budget=usable?BigDecimal.valueOf(Math.max(0,cash.availableCash()-mandate.reserve())):null;
    for(JsonNode choice:result.path("choices"))if(choice instanceof ObjectNode row){
      row.remove(List.of("fundingStatus","recordedCashBudget","conditionalCashRequired","conditionalCashHeadroom"));
      if(!"REBALANCE_HYPOTHETICAL".equals(row.path("kind").asText()))continue;
      String state="CASH_EVIDENCE_REQUIRED";
      if(usable){
        row.put("recordedCashBudget",budget);
        BigDecimal sale=money(row.path("saleNotional")),purchase=money(row.path("purchaseNotional"));
        if(sale==null||purchase==null)state="CONDITIONAL_COST_EVIDENCE_REQUIRED";
        else if(sale.signum()>0)state="SALE_SETTLEMENT_REQUIRED";
        else{
          JsonNode estimates=row.path("costSensitivity");
          BigDecimal required=BigDecimal.ZERO;
          boolean complete="CONDITIONAL_COMPONENTS_AVAILABLE".equals(row.path("status").asText())&&
              estimates.isArray()&&!estimates.isEmpty()&&estimates.size()<=20;
          for(JsonNode estimate:estimates){
            BigDecimal a=money(estimate.path("conditionalCashIfThresholdUsed"));
            BigDecimal b=money(estimate.path("conditionalCashIfThresholdUnused"));
            if(a==null||b==null||a.compareTo(purchase)<0||b.compareTo(purchase)<0){complete=false;break;}
            required=required.max(a).max(b);
          }
          if(complete){
            BigDecimal headroom=budget.subtract(required);
            row.put("conditionalCashRequired",required);
            row.put("conditionalCashHeadroom",headroom);
            state=headroom.signum()>=0?"RECORDED_CASH_COVERS_CONDITIONAL_COST":"RECORDED_CASH_SHORTFALL";
          }else state="CONDITIONAL_COST_EVIDENCE_REQUIRED";
        }
      }
      row.put("fundingStatus",state);
    }
    return result;
  }

  private static BigDecimal money(JsonNode value){
    if(!value.isNumber()||!Double.isFinite(value.asDouble()))return null;
    BigDecimal amount=value.decimalValue();
    return amount.signum()>=0&&amount.compareTo(new BigDecimal("100000000000000"))<=0?amount:null;
  }

  static Map<String,Object> assess(Map<String,Object> review) {
    List<Map<String,Object>> choices=new ArrayList<>();
    choices.add(Map.of("kind","MAINTAIN_RECORDED_HOLDINGS","status","BASELINE",
      "qualification","RESEARCH_ONLY","additionalCash",BigDecimal.ZERO));
    if(review.get("rebalancing_funding") instanceof Map<?,?> funding&&
        "FUNDING_COMPARISONS_AVAILABLE".equals(funding.get("status"))&&
        funding.get("comparisons") instanceof List<?> comparisons){
      Set<List<String>> seen=new HashSet<>();
      for(Object item:comparisons)if(item instanceof PortfolioRebalancingFunding.Comparison c&&
          Set.of("PARTIAL_COMPONENTS","CONDITIONAL_COMPONENTS_AVAILABLE").contains(c.status())&&
          c.purchaseNotional()!=null&&c.purchaseNotional().signum()>=0&&
          c.saleNotional()!=null&&c.saleNotional().signum()>=0&&
          seen.add(List.of(c.scope(),c.kind()))){
        var row=new LinkedHashMap<String,Object>();
        row.put("kind","REBALANCE_HYPOTHETICAL");row.put("scope",c.scope());row.put("scenario",c.kind());
        row.put("status",c.status());row.put("qualification","RESEARCH_ONLY_PROVISIONAL");
        row.put("purchaseNotional",c.purchaseNotional());row.put("saleNotional",c.saleNotional());
        row.put("additionalCashBeforeCost",c.additionalCashBeforeCost());
        row.put("conditionalExitLoad",c.conditionalExitLoad());
        row.put("conditionalTaxIfThresholdUnused",c.conditionalTaxIfThresholdUnused());
        row.put("conditionalTaxIfThresholdUsed",c.conditionalTaxIfThresholdUsed());
        row.put("costSensitivity",c.estimates());row.put("evidenceGaps",c.evidenceGaps());
        choices.add(row);
      }
    }
    if(review.get("sip_comparison") instanceof Map<?,?> sip&&
        "RECORDED_SIP_ALTERNATIVES".equals(sip.get("status"))&&sip.get("items") instanceof List<?> items){
      Set<Object> seen=new HashSet<>();
      for(Object item:items)if(item instanceof Map<?,?> plan&&
          plan.get("scheme_code") instanceof Number code&&seen.add(code.longValue())&&
          plan.get("monthly_installment") instanceof BigDecimal payment&&payment.signum()>0){
        String state=String.valueOf(plan.get("status"));
        var row=new LinkedHashMap<String,Object>();
        row.put("kind","SIP_CONTINUE_OR_PAUSE");row.put("scope","RECORDED_SIP");
        row.put("schemeCode",code.longValue());row.put("monthlyInstallment",payment);
        row.put("nextInstallment",plan.get("next_installment"));
        row.put("status",state);row.put("qualification","RESEARCH_ONLY_PROVISIONAL");
        row.put("historicalReplay",plan.get("historical_replay"));
        if("MATCHED_OFFICIAL_NAV_REPLAY".equals(state)&&
            plan.get("redirect_scheme_code") instanceof Number alternative){
          row.put("alternativeSchemeCode",alternative.longValue());
        }
        choices.add(row);
      }
    }
    return Map.of("methodology",VERSION,"status",choices.size()==1?"BASELINE_ONLY":"CONDITIONAL_COMPARISONS_AVAILABLE",
      "scope","OWNER_LOCAL_RESEARCH_ONLY","choices",List.copyOf(choices),
      "notice","Comparisons reuse recorded manual holdings and existing hypothetical cost, journal and official NAV evidence. They are not ranked investment instructions. Recorded cash, provisional lots, conditional tax and historical SIP replay do not establish settled funds, statutory basis or prospective performance. Keep the existing qualification and expiry gates before any personalized action.");
  }
}
