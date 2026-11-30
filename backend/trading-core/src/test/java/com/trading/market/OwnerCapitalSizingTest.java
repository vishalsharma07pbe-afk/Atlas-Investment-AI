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
    assertEquals(0,OwnerCapitalSizing.compute(mandate("LOW",Set.of()),review,report,NOW).get("planned"));
    assertEquals(0L,OwnerCapitalSizing.compute(mandate("MODERATE",Set.of("F:123456")),review,report,NOW).get("planned"));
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
