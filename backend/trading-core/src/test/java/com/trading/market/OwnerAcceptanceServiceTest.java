package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class OwnerAcceptanceServiceTest {
  private final OwnerAcceptanceService service=new OwnerAcceptanceService(null,null,new ObjectMapper());

  @Test void reportContainsOnlyFixedRedactedStatusesAndDoesNotPromoteProvisionalEvidence(){
    var review=Map.<String,Object>of("holding_count",1,
        "holdings",List.of(Map.of("symbol","PRIVATE_SYMBOL","invested",9000000)),
        "journal_lot_reconciliation",Map.of("status","PROVISIONAL_JOURNAL_RECONCILED"),
        "sip_comparison",Map.of("status","RECORDED_SIP_ALTERNATIVES"));
    var capital=Map.<String,Object>of("mandate",Map.of("cash",10000000),
        "plan",Map.of("cash_reconciliation",Map.of("status","OWNER_ANCHOR_PLUS_JOURNAL")));
    var report=service.summarize(review,capital);
    var checks=(Map<?,?>)report.get("checks");
    assertThat(checks.get("owner_review_contract")).isEqualTo("PASS");
    assertThat(checks.get("journal_lots")).isEqualTo("PROVISIONAL");
    assertThat(checks.get("broker_folio_gross_cost")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("broker_settled_cash")).isEqualTo("DEFERRED_OWNER_AUTHORIZATION");
    assertThat(checks.get("statutory_tax_lots")).isEqualTo("BLOCKED");
    assertThat(checks.get("tax_qualified_after_cost_decisions")).isEqualTo("BLOCKED");
    assertThat(report.get("status")).isEqualTo("BLOCKED");
    assertThat(report.get("operating_mode")).isEqualTo("MANUAL_HOLDINGS");
    assertThat(report.toString()).doesNotContain("PRIVATE_SYMBOL","9000000","10000000");
  }

  @Test void healthyEmptyPortfolioDoesNotPretendOwnerEvidenceExists(){
    var report=service.summarize(Map.of("holding_count",0,"holdings",List.of()),Map.of());
    var checks=(Map<?,?>)report.get("checks");
    assertThat(checks.get("recorded_holdings")).isEqualTo("NO_ACTION");
    assertThat(checks.get("statutory_tax_lots")).isEqualTo("BLOCKED");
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
