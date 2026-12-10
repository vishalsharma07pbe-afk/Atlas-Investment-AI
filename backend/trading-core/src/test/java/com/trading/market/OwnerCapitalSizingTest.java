package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.time.*;
import java.util.Set;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class OwnerCapitalSizingTest {
  private static final Instant NOW = Instant.parse("2026-11-30T09:00:00Z");
  private static final LocalDate DAY = LocalDate.of(2026,11,30);
  private final ObjectMapper json = new ObjectMapper();

  private CapitalMandate mandate(String risk, Set<String> exclusions) {
    return new CapitalMandate("Long-term investment",risk,60,100000,20000,25,75,
        Set.of("MUTUAL_FUND"),exclusions,DAY,DAY.plusMonths(3),true);
  }

  private ObjectNode report() throws Exception {
    return (ObjectNode) json.readTree("""
      {"research_date":"2026-11-30","capital_eligibility":{"status":"EVALUATED","methodology":"CAPITAL-ELIGIBILITY-1",
       "issued_at":"2026-11-30T08:59:00Z","expires_at":"2026-11-30T09:04:00Z","eligible":["F:123456"]},
       "funds":[{"category":"LARGE_CAP","items":[{"identifier":"123456","name":"Test fund",
       "nav_date":"2026-11-27","action":"COMPARE_FOR_SIP","relative_risk":"AT_OR_BELOW_PEER_MEDIAN_DOWNSIDE"}]}]}
      """);
  }

  private ObjectNode review() throws Exception {
    return (ObjectNode) json.readTree("""
      {"generated_at":"2026-11-30T08:58:00Z","holding_count":0,"holdings":[],
       "investment_analysis":{"scope":"OWNER_LOCAL"}}
      """);
  }

  @Test void appliesOwnerLimitsToTheSamePublicEvidence() throws Exception {
    var report=report();
    var review=review();
    var plan=OwnerCapitalSizing.compute(mandate("MODERATE",Set.of()),review,report,NOW);
    assertEquals("CONDITIONAL_RESEARCH_BUDGET",plan.get("status"));
    assertEquals(20000L,plan.get("planned"));
    assertEquals(80000L,plan.get("reserved"));
    assertEquals(79940L,plan.get("remainingCashAfterCharges"));
    var scenarios=json.valueToTree(plan).path("afterCostComparisons");
    assertEquals(100000,scenarios.get(0).path("cashAfterCosts").asInt());
    assertEquals(79800,scenarios.get(1).path("cashAtHigherCosts").asInt());
    assertEquals(59940,scenarios.get(1).path("reserveHeadroom").asInt());
    assertEquals(2000,scenarios.get(1).path("combinedShockLoss").asInt());
    assertEquals(97940,scenarios.get(1).path("postShockValueIncludingCash").asInt());
    assertEquals(0,OwnerCapitalSizing.compute(mandate("LOW",Set.of()),review,report,NOW).get("planned"));
    assertEquals(0L,OwnerCapitalSizing.compute(mandate("MODERATE",Set.of("F:123456")),review,report,NOW).get("planned"));
  }

  @Test void nextSipCommitmentsReduceSizingAndStressBudgetWithoutCountingSales() throws Exception {
    var mandate=mandate("MODERATE",Set.of());
    var plan=json.valueToTree(OwnerCapitalSizing.compute(mandate,review(),report(),NOW,100000,20000));
    assertEquals(15000,plan.path("planned").asInt());
    var alternative=plan.path("afterCostComparisons").get(1);
    assertEquals(44955,alternative.path("reserveHeadroom").asInt());
    assertTrue(alternative.path("cashAtHigherCosts").asLong()>=40000);
    assertEquals("SIP_COMMITMENTS_EXCEED_AVAILABLE_CASH",
        OwnerCapitalSizing.compute(mandate,review(),report(),NOW,100000,80001).get("status"));
    var budget=json.createObjectNode().put("status","RECORDED_CASH_COVERS_NEXT_INSTALLMENTS").put("installmentTotal",new java.math.BigDecimal("100.01"));
    assertEquals(101L,OwnerCapitalService.nextInstallmentReserve(budget));
    budget.put("status","SIP_SCHEDULE_EVIDENCE_REQUIRED");
    assertNull(OwnerCapitalService.nextInstallmentReserve(budget));
  }

  @Test void manualHoldingsCanReceiveBrokerIndependentConditionalResearchBudget() throws Exception {
    var review=review();
    review.put("holding_count",1);
    review.withObject("/investment_analysis").put("recent_weight_coverage",true);
    review.set("holdings",json.readTree("""
        [{"asset_type":"EQUITY","isin":"INE002A01018","recorded_market_value":50000,
          "recorded_valuation_recent":true,"investment_analysis":{"action":"HOLD_MONITOR"}}]
        """));
    var result=json.valueToTree(OwnerCapitalSizing.compute(mandate("MODERATE",Set.of()),review,report(),NOW));
    assertEquals("CONDITIONAL_RESEARCH_BUDGET",result.path("status").asText());
    assertTrue(result.path("planned").asLong()>0);
    assertEquals("KEEP_CASH_UNALLOCATED",result.path("afterCostComparisons").get(0).path("kind").asText());
    assertEquals("POLICY_BUDGET",result.path("afterCostComparisons").get(1).path("kind").asText());
    assertEquals("F:123456",result.path("allocations").get(0).path("identity").asText());
  }

  @Test void conservativelyBoundsUnpublishedFundLookThroughForStockSizing() throws Exception {
    var mandate=new CapitalMandate("Long-term research","HIGH",60,100000,20000,25,75,
        Set.of("EQUITY"),Set.of(),DAY,DAY.plusMonths(3),true);
    var report=report();
    report.withObject("/capital_eligibility").putArray("eligible").add("S:INE000A01001");
    report.set("stocks",json.readTree("""
        [{"isin":"INE000A01001","symbol":"Candidate","action":"RESEARCH_FOR_ENTRY","as_of":"2026-11-27",
          "risk":"MEDIUM","close":100,"price_plan":{"reference":100,"stop_scenario":90}}]
        """));
    var review=review();
    review.put("holding_count",1);
    review.withObject("/investment_analysis").put("recent_weight_coverage",true);
    review.set("holdings",json.readTree("""
        [{"asset_type":"MUTUAL_FUND","exact_scheme_code":"123456","symbol":"123456","recorded_market_value":100000,
          "recorded_valuation_recent":true,"investment_analysis":{"action":"HOLD_MONITOR"}}]
        """));
    var look=review.withObject("/diversification/look_through");
    look.put("status","DATED_PARTIAL_EQUITY_EXPOSURE_ESTIMATE").put("portfolio_date","2026-10-31").put("recorded_value",100000);
    look.putArray("exposures").addObject().put("isin","INE002A01018").put("estimatedValue",30000);
    assertEquals(0L,OwnerCapitalSizing.compute(mandate,review,report,NOW).get("planned"));
    look.withArray("/exposures").addObject().put("isin","INE003A01019").put("estimatedValue",70000);
    assertEquals(4000L,OwnerCapitalSizing.compute(mandate,review,report,NOW).get("planned"));
  }

  @Test void comparesStagedPurchasesAtTheSameUnchangedReserve() throws Exception {
    var report=report();
    report.withObject("/capital_eligibility").withArray("/eligible").add("F:234567");
    report.withArray("/funds").add(json.readTree("""
        {"category":"MID_CAP","items":[{"identifier":"234567","name":"Second fund","nav_date":"2026-11-27",
          "action":"COMPARE_FOR_SIP","relative_risk":"AT_OR_BELOW_PEER_MEDIAN_DOWNSIDE"}]}
        """));
    var output=json.valueToTree(OwnerCapitalSizing.compute(mandate("MODERATE",Set.of()),review(),report,NOW));
    var cases=output.path("afterCostComparisons");
    assertEquals(3,cases.size());
    assertEquals(40000,cases.get(1).path("purchaseAmount").asInt());
    var reduced=cases.get(2);
    assertEquals("STAGE_WITH_MORE_CASH",reduced.path("kind").asText());
    assertEquals(23762,reduced.path("purchaseAmount").asInt());
    assertEquals(76166,reduced.path("cashAfterCosts").asInt());
    assertEquals(76000,reduced.path("cashAtHigherCosts").asInt());
    assertEquals(56166,reduced.path("reserveHeadroom").asInt());
  }

  @Test void findsAFeasibleLowerStopRiskAlternativeAtEqualDeployment() throws Exception {
    var mandate=new CapitalMandate("Long-term research","HIGH",60,100000,20000,25,75,
        Set.of("EQUITY"),Set.of(),DAY,DAY.plusMonths(3),true);
    var report=report();
    var eligible=report.withObject("/capital_eligibility").putArray("eligible");
    var stocks=report.putArray("stocks");
    for(int i=1;i<=3;i++){
      String isin="INE00"+i+"A0100"+i;
      eligible.add("S:"+isin);
      var item=stocks.addObject().put("isin",isin).put("symbol","Stock "+i).put("action","RESEARCH_FOR_ENTRY")
          .put("as_of","2026-11-27").put("risk","MEDIUM").put("close",100);
      item.putObject("price_plan").put("reference",100).put("stop_scenario",97+i*.5);
    }
    var output=json.valueToTree(OwnerCapitalSizing.compute(mandate,review(),report,NOW));
    var policy=output.path("afterCostComparisons").get(1);
    var minimized=output.path("afterCostComparisons").get(2);
    assertEquals("LOWER_MODELED_DOWNSIDE",minimized.path("kind").asText());
    assertEquals(16000,minimized.path("purchaseAmount").asInt());
    assertEquals(policy.path("cashAtHigherCosts"),minimized.path("cashAtHigherCosts"));
    assertEquals(360,policy.path("newEquityStopRisk").asInt());
    assertEquals(280,minimized.path("newEquityStopRisk").asInt());
    assertEquals("Stock 3",minimized.path("allocations").get(0).path("label").asText());
  }

  @Test void ownerPlanReadRejectsFutureExpiredAndOverlongWindows(){
    assertTrue(OwnerCapitalService.planWindowCurrent(NOW.minusSeconds(60),NOW.plusSeconds(120),NOW));
    assertFalse(OwnerCapitalService.planWindowCurrent(NOW.plusSeconds(1),NOW.plusSeconds(120),NOW));
    assertFalse(OwnerCapitalService.planWindowCurrent(NOW.minusSeconds(180),NOW,NOW));
    assertFalse(OwnerCapitalService.planWindowCurrent(NOW.minusSeconds(60),NOW.plusSeconds(121),NOW));
  }

  @Test void ownerReviewExpiresAtTenMinutesEvenWithoutANewAllocation(){
    assertTrue(OwnerCapitalSizing.reviewCurrent(NOW.minusSeconds(599),NOW));
    assertFalse(OwnerCapitalSizing.reviewCurrent(NOW.minusSeconds(600),NOW));
    assertFalse(OwnerCapitalSizing.reviewCurrent(NOW.plusSeconds(1),NOW));
    assertFalse(OwnerCapitalSizing.reviewCurrent(Instant.EPOCH,NOW));
  }

  @Test void expiresAndRejectsMissingPolicyOrOwnerEvidence() throws Exception {
    var mandate=mandate("MODERATE",Set.of());
    var report=report();
    var review=review();
    assertEquals("PUBLIC_POLICY_UNAVAILABLE",OwnerCapitalSizing.compute(mandate,review,report,NOW.plusSeconds(240)).get("status"));
    review.put("holding_count",1);
    assertEquals("OWNER_EVIDENCE_INCOMPLETE",OwnerCapitalSizing.compute(mandate,review,report,NOW).get("status"));
    report.remove("capital_eligibility");
    assertEquals("PUBLIC_POLICY_UNAVAILABLE",OwnerCapitalSizing.compute(mandate,review,report,NOW).get("status"));
  }
}
