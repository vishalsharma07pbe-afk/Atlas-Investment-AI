package com.trading.market;

import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.junit.jupiter.api.Test;

class HeldStockResearchTest {
  @Test void calculatesOwnerEquityTotalsAndPreservesUnresolvedRows()throws Exception{
    var json=new ObjectMapper().findAndRegisterModules();
    Map<String,Object> exact=Map.of("instrument_id",7L,"isin","INE002A01018","exchange","NSE",
      "quantity",new BigDecimal("10"),"average_cost",new BigDecimal("100"));
    Map<String,Object> unresolved=Map.of("identity_basis","ACTIVE_LISTING_NOT_FOUND",
      "quantity",new BigDecimal("5"),"average_cost",new BigDecimal("200"),"recorded_mark",new BigDecimal("1000"));
    var accepted=json.readTree("""
      {"domains":{"price":{"status":"FRESH","data":{"amount_inr":110,"previous_close_inr":108}}}}
      """);
    var evidence=new PortfolioThesisService.HeldEvidence(Map.of("NSE:INE002A01018:7",accepted),Map.of());
    var report=json.valueToTree(HeldStockResearch.assess(List.of(exact,unresolved),evidence,Instant.EPOCH));
    assertEquals(2,report.path("summary").path("holding_count").asInt());
    assertEquals(1,report.path("summary").path("priced_count").asInt());
    assertEquals(2000,report.path("summary").path("invested_inr").asInt());
    assertEquals(1100,report.path("summary").path("verified_market_value_inr").asInt());
    assertEquals(100,report.path("summary").path("covered_unrealized_pl_inr").asInt());
    assertEquals(20,report.path("summary").path("covered_day_change_inr").asInt());
    assertTrue(report.path("holdings").get(1).path("market_value_inr").isNull());
    assertEquals("IDENTITY_REQUIRED",report.path("holdings").get(1).path("evidence_status").path("price").asText());
  }

  @Test void bridgeFailureStaysDistinctFromEvidencePending(){
    var json=new ObjectMapper().findAndRegisterModules();
    var exact=Map.<String,Object>of("instrument_id",7L,"isin","INE002A01018","exchange","NSE",
      "quantity",BigDecimal.ONE,"average_cost",new BigDecimal("100"));
    var evidence=new PortfolioThesisService.HeldEvidence(Map.of(),Map.of("NSE:INE002A01018:7","RESEARCH_REQUEST_REJECTED"));
    var holding=json.valueToTree(HeldStockResearch.assess(List.of(exact),evidence,Instant.EPOCH)).path("holdings").get(0);
    assertEquals("RESEARCH_REQUEST_REJECTED",holding.path("research_delivery").path("reason").asText());
    assertEquals("UNAVAILABLE",holding.path("evidence_status").path("history").asText());
    assertTrue(holding.path("research").isNull());
  }
}
