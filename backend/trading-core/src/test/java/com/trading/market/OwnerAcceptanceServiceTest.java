package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class OwnerAcceptanceServiceTest {
  private final OwnerAcceptanceService service=new OwnerAcceptanceService(null,null,new ObjectMapper());

  private Map<String,Object> currentReview(List<Map<String,Object>> holdings){
    var result=new LinkedHashMap<String,Object>();
    result.put("holding_count",holdings.size());result.put("holdings",holdings);
    result.put("generated_at",Instant.now().minusSeconds(10).toString());
    result.put("allocation_review_version","PORTFOLIO-INTEGRATED-1");
    result.put("investment_analysis",Map.of("scope","OWNER_LOCAL","holding_count",holdings.size()));
    return result;
  }

  @Test void reportContainsOnlyFixedRedactedStatusesAndDoesNotPromoteProvisionalEvidence(){
    var review=currentReview(List.of(Map.of("symbol","PRIVATE_SYMBOL","invested",9000000,
        "investment_analysis",Map.of("qualified",false))));
    review.put("journal_lot_reconciliation",Map.of("status","PROVISIONAL_JOURNAL_RECONCILED"));
    review.put("sip_comparison",Map.of("status","RECORDED_SIP_ALTERNATIVES"));
    Instant now=Instant.now();
    var capital=Map.<String,Object>of("mandate",Map.of("cash",10000000),"active",true,
        "generatedAt",now.minusSeconds(10),"expiresAt",now.plusSeconds(100),
        "plan",Map.of("methodology","OWNER-CAPITAL-6","cash_reconciliation",Map.of("status","OWNER_ANCHOR_PLUS_JOURNAL")));
    var report=service.summarize(review,capital);
    var checks=(Map<?,?>)report.get("checks");
    assertThat(checks.get("owner_review_contract")).isEqualTo("PASS");
    assertThat(checks.get("journal_lots")).isEqualTo("PROVISIONAL");
    assertThat(checks.get("owner_cash_journal")).isEqualTo("PROVISIONAL");
    assertThat(checks.get("broker_folio_gross_cost")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("broker_settled_cash")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("statutory_tax_lots")).isEqualTo("BLOCKED");
    assertThat(checks.get("tax_qualified_after_cost_decisions")).isEqualTo("BLOCKED");
    assertThat(report.get("status")).isEqualTo("BLOCKED");
    assertThat(report.get("operating_mode")).isEqualTo("MANUAL_HOLDINGS");
    assertThat(report.toString()).doesNotContain("PRIVATE_SYMBOL","9000000","10000000");
  }

  @Test void healthyEmptyPortfolioDoesNotPretendOwnerEvidenceExists(){
    var report=service.summarize(currentReview(List.of()),Map.of());
    var checks=(Map<?,?>)report.get("checks");
    assertThat(checks.get("recorded_holdings")).isEqualTo("NO_ACTION");
    assertThat(checks.get("statutory_tax_lots")).isEqualTo("BLOCKED");
  }

  @Test void staleMismatchedAndExpiredInputsCannotCountAsOwnerEvidence(){
    var review=currentReview(List.of(Map.of("investment_analysis",Map.of("qualified",false))));
    review.put("journal_lot_reconciliation",Map.of("status","PROVISIONAL_JOURNAL_RECONCILED"));
    review.put("generated_at",Instant.now().minusSeconds(601).toString());
    var stale=(Map<?,?>)service.summarize(review,Map.of()).get("checks");
    assertThat(stale.get("owner_review_contract")).isEqualTo("BLOCKED");
    assertThat(stale.get("recorded_holdings")).isEqualTo("BLOCKED");
    assertThat(stale.get("journal_lots")).isEqualTo("BLOCKED");
    review.put("generated_at",Instant.now().minusSeconds(1).toString());
    var expired=Map.<String,Object>of("active",true,"generatedAt",Instant.now().minusSeconds(200),
        "expiresAt",Instant.now().minusSeconds(1),"plan",Map.of("methodology","OWNER-CAPITAL-6",
            "cash_reconciliation",Map.of("status","OWNER_ANCHOR_PLUS_JOURNAL")));
    assertThat(((Map<?,?>)service.summarize(review,expired).get("checks")).get("owner_cash_journal")).isEqualTo("BLOCKED");
    review.put("holding_count",2);
    assertThat(((Map<?,?>)service.summarize(review,Map.of()).get("checks")).get("recorded_holdings")).isEqualTo("BLOCKED");
  }

  @Test void manualModeDefersAllLiveBrokerChecksWithoutImplyingTaxQualification() {
    var report=service.summarize(Map.of("holding_count",1,"holdings",List.of(Map.of("symbol","PRIVATE"))),Map.of());
    var checks=(Map<?,?>)report.get("checks");
    assertThat(checks.get("gross_broker_executions")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("broker_folio_gross_cost")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("broker_settled_cash")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("statutory_tax_lots")).isEqualTo("BLOCKED");
    assertThat(report.toString()).doesNotContain("PRIVATE");
  }
}
