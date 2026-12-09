package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

/** One owner-local view of existing hold, rebalancing and SIP comparisons. */
final class PortfolioManualChoices {
  private PortfolioManualChoices(){}
  static final String VERSION="MANUAL-PORTFOLIO-CHOICES-3";

  /** Check provisional alternatives against recorded spendable cash only.
   * Never assume hypothetical or unsettled sale proceeds are available. */
  static JsonNode withBudget(JsonNode raw,CapitalMandate mandate,
      PortfolioCashReconciliation.Result cash,LocalDate today) {
    if(!(raw instanceof ObjectNode original)||
        !"OWNER_LOCAL_RESEARCH_ONLY".equals(raw.path("scope").asText())||
        !raw.path("choices").isArray())return raw;
    ObjectNode result=original.deepCopy();
    boolean usable=cash.usable()&&mandate.valid(today);
    // Retain a negative reserve headroom so zero-purchase or zero-SIP
    // scenarios cannot falsely claim affordability with an unfunded reserve.
    BigDecimal budget=usable?BigDecimal.valueOf(cash.availableCash()).subtract(BigDecimal.valueOf(mandate.reserve())):null;
    // Compare each independent rebalance with the same next-installment
    // obligations; never add mutually exclusive rebalances together.
    ObjectNode sip=result.putObject("nextInstallmentBudget");
    BigDecimal installmentTotal=BigDecimal.ZERO;
    int count=0;
    boolean complete=Set.of("RECORDED_SIP_ALTERNATIVES","NO_ACTIVE_RECORDED_SIPS")
        .contains(result.path("sipCoverageStatus").asText());
    Set<Long> seen=new HashSet<>();
    for(JsonNode choice:result.path("choices"))if("SIP_CONTINUE_OR_PAUSE".equals(choice.path("kind").asText())){
      count++;
      BigDecimal payment=money(choice.path("monthlyInstallment"));
      try{
        LocalDate due=LocalDate.parse(choice.path("nextInstallment").asText());
        long code=choice.path("schemeCode").asLong(-1);
        if(code<=0||!seen.add(code)||payment==null||payment.signum()<=0||
            due.isBefore(today)||due.isAfter(today.plusDays(45))||
            "SCHEDULE_CONFIRMATION_REQUIRED".equals(choice.path("status").asText()))complete=false;
        else installmentTotal=installmentTotal.add(payment);
      }catch(java.time.DateTimeException ex){complete=false;}
    }
    if(count!=result.path("sipExpectedCount").asInt(-1)||count>15||
        "NO_ACTIVE_RECORDED_SIPS".equals(result.path("sipCoverageStatus").asText())&&count!=0||
        "RECORDED_SIP_ALTERNATIVES".equals(result.path("sipCoverageStatus").asText())&&count==0)complete=false;
    sip.put("scope","ONE_NEXT_RECORDED_INSTALLMENT_PER_ACTIVE_PLAN");
    sip.put("planCount",count);
    sip.put("status",!complete?"SIP_SCHEDULE_EVIDENCE_REQUIRED":!usable?"CASH_EVIDENCE_REQUIRED":
        installmentTotal.compareTo(budget)<=0?"RECORDED_CASH_COVERS_NEXT_INSTALLMENTS":"RECORDED_CASH_SHORTFALL");
    if(complete)sip.put("installmentTotal",installmentTotal);
    if(complete&&usable){
      sip.put("recordedCashAfterReserve",budget.max(BigDecimal.ZERO));
      sip.put("reserveShortfall",budget.negate().max(BigDecimal.ZERO));
      sip.put("cashAfterInstallments",budget.subtract(installmentTotal));
    }
    for(JsonNode choice:result.path("choices"))if(choice instanceof ObjectNode row){
      row.remove(List.of("fundingStatus","recordedCashBudget","conditionalCashRequired","conditionalCashHeadroom",
          "combinedFundingStatus","cashAfterNextInstallmentsAndRebalance","conditionalAfterSettlementCashRequired",
          "conditionalCashRequiredBeforeSaleSettlement","conditionalCashAfterNextInstallmentsWithoutSaleProceeds",
          "conditionalCashAfterNextInstallmentsAfterFullSettlement"));
      if(!"REBALANCE_HYPOTHETICAL".equals(row.path("kind").asText()))continue;
      String state="CASH_EVIDENCE_REQUIRED";
      if(usable){
        row.put("recordedCashBudget",budget.max(BigDecimal.ZERO));
        BigDecimal sale=money(row.path("saleNotional")),purchase=money(row.path("purchaseNotional"));
        if(sale==null||purchase==null)state="CONDITIONAL_COST_EVIDENCE_REQUIRED";
        else if(sale.signum()>0){
          state="SALE_SETTLEMENT_REQUIRED";
          // A net cash scenario is shown only as conditional on full future
          // settlement. It is never used as spendable cash or sizing authority.
          // Source comparisons preserve target notionals and support purchases >= sales.
          // Pre-fund all modeled charges (including provisional exit load and tax)
          // without relying on any of the hypothetical sale credit.
          BigDecimal net=purchase.subtract(sale);
          BigDecimal required=net.signum()<0?null:conditionalCost(row,net);
          if(required!=null){
            BigDecimal beforeSettlement=required.add(sale);
            row.put("conditionalAfterSettlementCashRequired",required);
            row.put("conditionalCashRequiredBeforeSaleSettlement",beforeSettlement);
            if(complete){
              BigDecimal afterCommitments=budget.subtract(installmentTotal);
              row.put("conditionalCashAfterNextInstallmentsWithoutSaleProceeds",afterCommitments.subtract(beforeSettlement));
              row.put("conditionalCashAfterNextInstallmentsAfterFullSettlement",afterCommitments.subtract(required));
            }else row.put("combinedFundingStatus","SIP_SCHEDULE_EVIDENCE_REQUIRED");
          }
        }
        else{
          BigDecimal required=conditionalCost(row,purchase);
          if(required!=null){
            BigDecimal headroom=budget.subtract(required);
            row.put("conditionalCashRequired",required);
            row.put("conditionalCashHeadroom",headroom);
            state=headroom.signum()>=0?"RECORDED_CASH_COVERS_CONDITIONAL_COST":"RECORDED_CASH_SHORTFALL";
            if(complete){
              BigDecimal combined=headroom.subtract(installmentTotal);
              row.put("cashAfterNextInstallmentsAndRebalance",combined);
              row.put("combinedFundingStatus",combined.signum()>=0?
                  "RECORDED_CASH_COVERS_BOTH":"RECORDED_CASH_SHORTFALL");
            }else row.put("combinedFundingStatus","SIP_SCHEDULE_EVIDENCE_REQUIRED");
          }else state="CONDITIONAL_COST_EVIDENCE_REQUIRED";
        }
      }
      row.put("fundingStatus",state);
    }
    return result;
  }

  private static BigDecimal conditionalCost(JsonNode row,BigDecimal minimum){
    JsonNode estimates=row.path("costSensitivity");
    if(!"CONDITIONAL_COMPONENTS_AVAILABLE".equals(row.path("status").asText())||
        !estimates.isArray()||estimates.isEmpty()||estimates.size()>20)return null;
    BigDecimal required=BigDecimal.ZERO;
    for(JsonNode estimate:estimates){
      BigDecimal a=money(estimate.path("conditionalCashIfThresholdUsed"));
      BigDecimal b=money(estimate.path("conditionalCashIfThresholdUnused"));
      if(a==null||b==null||a.compareTo(minimum)<0||b.compareTo(minimum)<0)return null;
      required=required.max(a).max(b);
    }
    return required;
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
    String sipCoverage="SIP_REVIEW_UNAVAILABLE";
    int sipExpected=-1;
    if(review.get("sip_comparison") instanceof Map<?,?> source){
      sipCoverage=String.valueOf(source.get("status"));
      if(source.get("items") instanceof List<?> items)sipExpected=items.size();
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
        Object next=plan.get("next_installment");
        row.put("nextInstallment",next instanceof LocalDate date?date.toString():next);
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
      "sipCoverageStatus",sipCoverage,"sipExpectedCount",sipExpected,
      "notice","Comparisons reuse recorded manual holdings and existing hypothetical cost, journal and official NAV evidence. They are not ranked investment instructions. Recorded cash, provisional lots, conditional tax and historical SIP replay do not establish settled funds, statutory basis or prospective performance. Next-installment cash comparisons cover one recorded installment per active plan, not a full future spending forecast. Each alternative is independent. Keep the existing qualification and expiry gates before any personalized action.");
  }
}
