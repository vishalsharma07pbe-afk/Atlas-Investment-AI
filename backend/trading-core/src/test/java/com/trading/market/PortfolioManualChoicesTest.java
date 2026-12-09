package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PortfolioManualChoicesTest {
  private BigDecimal n(String value){return new BigDecimal(value);}

  @Test void manualHoldingsAlwaysRetainAResearchOnlyNoActionBaseline(){
    var result=PortfolioManualChoices.assess(Map.of());
    assertEquals("BASELINE_ONLY",result.get("status"));
    var choices=(List<?>)result.get("choices");
    assertEquals(1,choices.size());
    assertEquals("MAINTAIN_RECORDED_HOLDINGS",((Map<?,?>)choices.getFirst()).get("kind"));
  }

  @Test void manualCashBudgetDoesNotUseHypotheticalSaleProceedsOrUnknownCosts(){
    LocalDate today=LocalDate.of(2026,12,8);
    var mandate=new CapitalMandate("Research","MODERATE",60,10000,2000,20,100,
      Set.of("EQUITY","MUTUAL_FUND"),Set.of(),today,today.plusDays(7),true);
    var cash=new PortfolioCashReconciliation.Result("OWNER-CASH-JOURNAL-2","OWNER_ANCHOR_PLUS_JOURNAL",
      10000,BigDecimal.ZERO,0,today.toString());
    var json=new com.fasterxml.jackson.databind.ObjectMapper();
    var raw=json.createObjectNode();
    raw.put("scope","OWNER_LOCAL_RESEARCH_ONLY");
    var choices=raw.putArray("choices");
    var buy=choices.addObject();
    buy.put("kind","REBALANCE_HYPOTHETICAL");buy.put("status","CONDITIONAL_COMPONENTS_AVAILABLE");
    buy.put("qualification","RESEARCH_ONLY_PROVISIONAL");
    buy.put("saleNotional",0);buy.put("purchaseNotional",7000);
    var cost=buy.putArray("costSensitivity").addObject();
    cost.put("conditionalCashIfThresholdUsed",7200);cost.put("conditionalCashIfThresholdUnused",7200);
    var sell=buy.deepCopy();sell.put("saleNotional",2000);choices.add(sell);
    var unknown=buy.deepCopy();unknown.put("status","PARTIAL_COMPONENTS");choices.add(unknown);
    var tooMuch=buy.deepCopy();
    ((com.fasterxml.jackson.databind.node.ObjectNode)tooMuch.path("costSensitivity").get(0))
      .put("conditionalCashIfThresholdUsed",9000);
    choices.add(tooMuch);
    var out=PortfolioManualChoices.withBudget(raw,mandate,cash,today).path("choices");
    assertEquals("RECORDED_CASH_COVERS_CONDITIONAL_COST",out.get(0).path("fundingStatus").asText());
    assertEquals(800,out.get(0).path("conditionalCashHeadroom").asInt());
    assertEquals("SALE_SETTLEMENT_REQUIRED",out.get(1).path("fundingStatus").asText());
    assertFalse(out.get(1).has("conditionalCashRequired"));
    assertEquals(7200,out.get(1).path("conditionalAfterSettlementCashRequired").asInt());
    assertEquals(9200,out.get(1).path("conditionalCashRequiredBeforeSaleSettlement").asInt());
    assertFalse(out.get(1).has("conditionalCashAfterNextInstallmentsWithoutSaleProceeds"));
    assertEquals("CONDITIONAL_COST_EVIDENCE_REQUIRED",out.get(2).path("fundingStatus").asText());
    assertEquals("RECORDED_CASH_SHORTFALL",out.get(3).path("fundingStatus").asText());
    assertEquals("RESEARCH_ONLY_PROVISIONAL",out.get(0).path("qualification").asText());
    assertFalse(buy.has("fundingStatus"));
    var blocked=new PortfolioCashReconciliation.Result("OWNER-CASH-JOURNAL-2","CASH_ANCHOR_INVALID",
      0,BigDecimal.ZERO,0,today.toString());
    assertEquals("CASH_EVIDENCE_REQUIRED",PortfolioManualChoices.withBudget(raw,mandate,blocked,today)
      .path("choices").get(0).path("fundingStatus").asText());
  }

  @Test void jointBudgetRespectsReserveAndAllNextInstallmentsWithoutCountingSales(){
    LocalDate today=LocalDate.of(2026,12,8);
    var mandate=new CapitalMandate("Research","MODERATE",60,10000,2000,20,100,
      Set.of("EQUITY","MUTUAL_FUND"),Set.of(),today,today.plusDays(7),true);
    var cash=new PortfolioCashReconciliation.Result("OWNER-CASH-JOURNAL-2","OWNER_ANCHOR_PLUS_JOURNAL",
      10000,BigDecimal.ZERO,0,today.toString());
    var json=new com.fasterxml.jackson.databind.ObjectMapper();
    var raw=json.createObjectNode();
    raw.put("scope","OWNER_LOCAL_RESEARCH_ONLY");
    raw.put("sipCoverageStatus","RECORDED_SIP_ALTERNATIVES");raw.put("sipExpectedCount",2);
    var choices=raw.putArray("choices");
    for(int i=0;i<2;i++){
      var sip=choices.addObject();sip.put("kind","SIP_CONTINUE_OR_PAUSE");
      sip.put("schemeCode",123456+i);sip.put("monthlyInstallment",1500);
      sip.put("nextInstallment",today.plusDays(i+1).toString());
    }
    var buy=choices.addObject();buy.put("kind","REBALANCE_HYPOTHETICAL");
    buy.put("saleNotional",0);buy.put("purchaseNotional",4900);
    buy.put("status","CONDITIONAL_COMPONENTS_AVAILABLE");
    var costs=buy.putArray("costSensitivity").addObject();
    costs.put("conditionalCashIfThresholdUsed",5100);costs.put("conditionalCashIfThresholdUnused",5000);
    var out=PortfolioManualChoices.withBudget(raw,mandate,cash,today);
    assertEquals(3000,out.path("nextInstallmentBudget").path("installmentTotal").asInt());
    assertEquals(5000,out.path("nextInstallmentBudget").path("cashAfterInstallments").asInt());
    assertEquals("RECORDED_CASH_SHORTFALL",out.path("choices").get(2).path("combinedFundingStatus").asText());
    assertEquals(-100,out.path("choices").get(2).path("cashAfterNextInstallmentsAndRebalance").asInt());
    ((com.fasterxml.jackson.databind.node.ObjectNode)choices.get(1)).put("nextInstallment",today.minusDays(1).toString());
    out=PortfolioManualChoices.withBudget(raw,mandate,cash,today);
    assertEquals("SIP_SCHEDULE_EVIDENCE_REQUIRED",out.path("nextInstallmentBudget").path("status").asText());
    assertFalse(out.path("choices").get(2).has("cashAfterNextInstallmentsAndRebalance"));
  }

  @Test void saleAlternativeSeparatesSettlementFromAvailableCashAndInstallments(){
    LocalDate today=LocalDate.of(2026,12,8);
    var mandate=new CapitalMandate("Research","MODERATE",60,10000,2000,20,100,
      Set.of("EQUITY"),Set.of(),today,today.plusDays(7),true);
    var cash=new PortfolioCashReconciliation.Result("OWNER-CASH-JOURNAL-2","OWNER_ANCHOR_PLUS_JOURNAL",
      10000,BigDecimal.ZERO,0,today.toString());
    var json=new com.fasterxml.jackson.databind.ObjectMapper();
    var raw=json.createObjectNode().put("scope","OWNER_LOCAL_RESEARCH_ONLY")
      .put("sipCoverageStatus","RECORDED_SIP_ALTERNATIVES").put("sipExpectedCount",1);
    var choices=raw.putArray("choices");
    choices.addObject().put("kind","SIP_CONTINUE_OR_PAUSE").put("schemeCode",123456)
      .put("monthlyInstallment",2000).put("nextInstallment",today.toString());
    var sale=choices.addObject().put("kind","REBALANCE_HYPOTHETICAL")
      .put("status","CONDITIONAL_COMPONENTS_AVAILABLE").put("saleNotional",3000).put("purchaseNotional",7000);
    sale.putArray("costSensitivity").addObject().put("conditionalCashIfThresholdUsed",4500)
      .put("conditionalCashIfThresholdUnused",4200);
    var row=PortfolioManualChoices.withBudget(raw,mandate,cash,today).path("choices").get(1);
    assertEquals("SALE_SETTLEMENT_REQUIRED",row.path("fundingStatus").asText());
    assertEquals(7500,row.path("conditionalCashRequiredBeforeSaleSettlement").asInt());
    assertEquals(-1500,row.path("conditionalCashAfterNextInstallmentsWithoutSaleProceeds").asInt());
    assertEquals(1500,row.path("conditionalCashAfterNextInstallmentsAfterFullSettlement").asInt());
    assertFalse(row.has("conditionalCashRequired"));
    sale.put("status","PARTIAL_COMPONENTS");
    row=PortfolioManualChoices.withBudget(raw,mandate,cash,today).path("choices").get(1);
    assertFalse(row.has("conditionalCashRequiredBeforeSaleSettlement"));
    assertFalse(row.has("conditionalCashAfterNextInstallmentsAfterFullSettlement"));
  }

  @Test void noInstallmentsCannotHideAnUnfundedReserve(){
    LocalDate today=LocalDate.of(2026,12,8);
    var mandate=new CapitalMandate("Research","MODERATE",60,10000,2000,20,100,
        Set.of("EQUITY"),Set.of(),today,today.plusDays(7),true);
    var cash=new PortfolioCashReconciliation.Result("OWNER-CASH-JOURNAL-2","OWNER_ANCHOR_PLUS_JOURNAL",
        1000,BigDecimal.ZERO,0,today.toString());
    var json=new com.fasterxml.jackson.databind.ObjectMapper();
    var raw=json.valueToTree(PortfolioManualChoices.assess(Map.of("sip_comparison",
        Map.of("status","NO_ACTIVE_RECORDED_SIPS","items",List.of()))));
    var budget=PortfolioManualChoices.withBudget(raw,mandate,cash,today).path("nextInstallmentBudget");
    assertEquals("RECORDED_CASH_SHORTFALL",budget.path("status").asText());
    assertEquals(1000,budget.path("reserveShortfall").asInt());
    assertEquals(-1000,budget.path("cashAfterInstallments").asInt());
  }

  @Test void combinesProvisionalSaleCostsAndSameCashSipWithoutPromotingEither(){
    var estimate=new PortfolioRebalancingFunding.Estimate(10,n("100"),n("125"),null,null,null);
    var comparison=new PortfolioRebalancingFunding.Comparison("MIXED_ALLOCATION","EQUAL_WEIGHTS",
      "PARTIAL_COMPONENTS",n("10000"),n("10000"),n("25"),null,null,null,
      List.of(estimate),List.of("Fund tax classification unavailable"));
    var sip=new LinkedHashMap<String,Object>();
    sip.put("scheme_code",123456L);sip.put("monthly_installment",n("1000"));
    sip.put("next_installment",LocalDate.of(2026,12,20));
    sip.put("status","MATCHED_OFFICIAL_NAV_REPLAY");
    sip.put("redirect_scheme_code",234567L);
    sip.put("historical_replay",new PortfolioSipComparison.Replay("2025-12-20","2026-12-07",
      n("12000"),n("12100"),n("12000"),n("0.60")));
    var report=Map.<String,Object>of(
      "rebalancing_funding",Map.of("status","FUNDING_COMPARISONS_AVAILABLE","comparisons",List.of(comparison,comparison)),
      "sip_comparison",Map.of("status","RECORDED_SIP_ALTERNATIVES","items",List.of(sip,sip)));
    var result=PortfolioManualChoices.assess(report);
    assertEquals("CONDITIONAL_COMPARISONS_AVAILABLE",result.get("status"));
    var choices=((List<?>)result.get("choices")).stream().map(Map.class::cast).toList();
    assertEquals(3,choices.size());
    assertEquals("PARTIAL_COMPONENTS",choices.get(1).get("status"));
    assertNull(choices.get(1).get("conditionalTaxIfThresholdUsed"));
    assertEquals("RESEARCH_ONLY_PROVISIONAL",choices.get(1).get("qualification"));
    assertEquals("SIP_CONTINUE_OR_PAUSE",choices.get(2).get("kind"));
    assertEquals(234567L,choices.get(2).get("alternativeSchemeCode"));
    assertEquals("2026-12-20",choices.get(2).get("nextInstallment"));
    assertEquals("RESEARCH_ONLY_PROVISIONAL",choices.get(2).get("qualification"));
  }
}
