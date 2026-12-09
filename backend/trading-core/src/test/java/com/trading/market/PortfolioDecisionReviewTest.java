package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PortfolioDecisionReviewTest {
  private static final Instant NOW=Instant.parse("2026-12-09T07:00:00Z");
  private static final LocalDate DAY=LocalDate.of(2026,12,9);
  private final ObjectMapper json=new ObjectMapper();
  private CapitalMandate mandate(){return new CapitalMandate("Research","MODERATE",60,10000,1000,60,75,
      Set.of("EQUITY","MUTUAL_FUND"),Set.of(),DAY,DAY.plusDays(7),true);}
  private PortfolioCashReconciliation.Result cash(){return new PortfolioCashReconciliation.Result(
      "OWNER-CASH-JOURNAL-2","OWNER_ANCHOR_PLUS_JOURNAL",10000,BigDecimal.ZERO,0,DAY.toString());}
  private ObjectNode review() throws Exception{return (ObjectNode)json.readTree("""
    {"generated_at":"2026-12-09T06:58:00Z","allocation_review_version":"PORTFOLIO-INTEGRATED-1",
     "holding_count":2,"investment_analysis":{"scope":"OWNER_LOCAL","recent_weight_coverage":true},
     "holdings":[{"asset_type":"EQUITY","isin":"INE002A01018","recorded_market_value":6000,
        "recorded_valuation_recent":true,"investment_analysis":{"action":"REVIEW_REDUCTION"}},
       {"asset_type":"EQUITY","isin":"INE003A01019","recorded_market_value":4000,
        "recorded_valuation_recent":true,"investment_analysis":{"action":"HOLD_MONITOR"}}],
     "portfolio_level_risk":{"attention":[{"kind":"CONCENTRATION"}]},
     "equity_correlation":{"historical_allocation":{"status":"HISTORICAL_COMPARISON_AVAILABLE","direct_equity_value":10000,
      "alternatives":[{"kind":"EQUAL_WEIGHTS","weights":[{"isin":"INE002A01018","weightPercent":50},
        {"isin":"INE003A01019","weightPercent":50}]}],
      "chronological_validation":{"status":"CONDITIONAL_HOLDOUT_AVAILABLE","selected_kind":"EQUAL_WEIGHTS",
       "metrics":[{"kind":"CURRENT_WEIGHTS","holdoutVolatilityPercent":2,"holdoutGrossReturnPercent":1},
         {"kind":"EQUAL_WEIGHTS","holdoutVolatilityPercent":1,"holdoutGrossReturnPercent":2}]}}}}
    """);}
  private ObjectNode manual() throws Exception{return (ObjectNode)json.readTree("""
    {"nextInstallmentBudget":{"status":"RECORDED_CASH_COVERS_NEXT_INSTALLMENTS","planCount":1},
     "choices":[{"kind":"REBALANCE_HYPOTHETICAL","scope":"DIRECT_EQUITY_ALLOCATION","scenario":"EQUAL_WEIGHTS",
       "status":"CONDITIONAL_COMPONENTS_AVAILABLE","purchaseNotional":1000,"saleNotional":1000,
       "conditionalAfterSettlementCashRequired":100,"conditionalCashAfterNextInstallmentsWithoutSaleProceeds":5000}]}
    """);}
  @Test void integratesReviewPrioritiesAndConditionalCostWithoutQualifyingSales() throws Exception{
    var result=json.valueToTree(PortfolioDecisionReview.assess(review(),manual(),json.createObjectNode(),mandate(),cash(),NOW));
    assertEquals("REVIEW_AVAILABLE",result.path("status").asText());
    assertEquals("RISK",result.path("queue").get(0).path("kind").asText());
    assertEquals("REVIEW_REDUCTION",result.path("queue").get(1).path("state").asText());
    var rebalance=result.path("rebalancing");
    assertEquals("EQUAL_WEIGHTS",rebalance.path("selectedKind").asText());
    assertEquals(.98,rebalance.path("holdoutAfterConditionalCostsPercent").asDouble(),1e-9);
    assertEquals("CONDITIONAL_EVIDENCE_REQUIRED",rebalance.path("status").asText());
    assertTrue(rebalance.path("blockers").toString().contains("erase"));
    assertTrue(rebalance.path("blockers").toString().contains("Actual settlement"));
  }
  @Test void staleAndDuplicateHoldingEvidenceWithholdsWholePortfolioReview() throws Exception{
    var source=review();source.put("generated_at","2026-12-09T06:50:00Z");
    var stale=json.valueToTree(PortfolioDecisionReview.assess(source,manual(),json.createObjectNode(),mandate(),cash(),NOW));
    assertEquals("CURRENT_OWNER_EVIDENCE_REQUIRED",stale.path("status").asText());
    assertTrue(stale.path("queue").isEmpty());
    source=review();((ObjectNode)source.path("holdings").get(1)).put("isin","INE002A01018");
    var duplicate=json.valueToTree(PortfolioDecisionReview.assess(source,manual(),json.createObjectNode(),mandate(),cash(),NOW));
    assertEquals("OWNER_EVIDENCE_INCOMPLETE",duplicate.path("rebalancing").path("status").asText());
  }
  @Test void unknownCostAndAdverseHoldoutCannotBecomeAPositiveDecision() throws Exception{
    var source=review();
    ((ObjectNode)source.path("equity_correlation").path("historical_allocation").path("chronological_validation")
      .path("metrics").get(1)).put("holdoutVolatilityPercent",3);
    var result=json.valueToTree(PortfolioDecisionReview.assess(source,json.createObjectNode(),
        json.createObjectNode(),mandate(),cash(),NOW)).path("rebalancing");
    assertFalse(result.has("holdoutAfterConditionalCostsPercent"));
    assertTrue(result.path("blockers").toString().contains("did not reduce"));
    assertTrue(result.path("blockers").toString().contains("tax-cost evidence required"));
  }
}
