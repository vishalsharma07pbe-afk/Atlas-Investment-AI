package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PortfolioContributionFundingTest {
  private final ObjectMapper json=new ObjectMapper();
  private static final Instant NOW=Instant.parse("2026-12-08T09:00:00Z");
  private static final LocalDate DAY=LocalDate.of(2026,12,8);
  private final CapitalMandate mandate=new CapitalMandate("Research","MODERATE",60,10000,2000,25,75,
      Set.of("EQUITY","MUTUAL_FUND"),Set.of(),DAY,DAY.plusDays(7),true);
  private PortfolioCashReconciliation.Result cash(long amount){
    return new PortfolioCashReconciliation.Result("OWNER-CASH-JOURNAL-2","OWNER_ANCHOR_PLUS_JOURNAL",
        amount,BigDecimal.ZERO,0,DAY.toString());
  }
  private com.fasterxml.jackson.databind.node.ObjectNode manual(){
    var raw=json.createObjectNode();
    raw.putObject("nextInstallmentBudget").put("status","RECORDED_CASH_COVERS_NEXT_INSTALLMENTS").put("installmentTotal",1000);
    return raw;
  }
  private com.fasterxml.jackson.databind.node.ObjectNode research(){
    var raw=json.createObjectNode().put("status","MONTHLY_ILLUSTRATIONS_AVAILABLE");
    raw.putArray("plans").addObject().put("kind","NEW_DISTINCT_IDENTITIES").put("months",6)
        .put("hypotheticalNewIdentities",5).put("monthlyContribution",500).put("totalContribution",3000)
        .put("meetsIllustrativeLimits",true);
    return raw;
  }
  @Test void combinesExistingSipAndNoSaleContributionsWithStressedCost(){
    var result=json.valueToTree(PortfolioContributionFunding.assess(research(),manual(),mandate,cash(10000),NOW,NOW));
    assertEquals("CONDITIONAL_CASH_RUNWAY_AVAILABLE",result.path("status").asText());
    var baseline=result.path("scenarios").get(0);
    assertEquals(6,baseline.path("fullyFundedMonths").asInt());
    assertEquals(6000,baseline.path("totalCashRequired").asInt());
    var row=result.path("scenarios").get(4);
    assertEquals(1505,row.path("monthlyCashRequired").asInt());
    assertEquals(9030,row.path("totalCashRequired").asInt());
    assertEquals(1030,row.path("additionalFundingRequired").asInt());
    assertEquals(5,row.path("fullyFundedMonths").asInt());
  }
  @Test void staleEvidenceInvalidPlansAndReserveShortfallsDoNotInventCash(){
    var r=research();
    ((com.fasterxml.jackson.databind.node.ObjectNode)r.path("plans").get(0)).put("totalContribution",1);
    var result=json.valueToTree(PortfolioContributionFunding.assess(r,manual(),mandate,cash(1000),NOW,NOW));
    assertEquals("INVALID_CONTRIBUTION_EVIDENCE",result.path("contributionCoverage").asText());
    assertEquals(4,result.path("scenarios").size());
    assertEquals(1000,result.path("reserveShortfall").asInt());
    assertEquals(7000,result.path("scenarios").get(0).path("additionalFundingRequired").asInt());
    assertEquals(0,result.path("scenarios").get(0).path("fullyFundedMonths").asInt());
    assertEquals("CURRENT_OWNER_EVIDENCE_REQUIRED",
      PortfolioContributionFunding.assess(research(),manual(),mandate,cash(10000),NOW.minusSeconds(601),NOW).get("status"));
    assertEquals("SIP_SCHEDULE_EVIDENCE_REQUIRED",
      PortfolioContributionFunding.assess(research(),json.createObjectNode(),mandate,cash(10000),NOW,NOW).get("status"));
  }
}
