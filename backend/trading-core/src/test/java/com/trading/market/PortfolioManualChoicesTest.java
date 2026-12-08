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
    assertEquals("RESEARCH_ONLY_PROVISIONAL",choices.get(2).get("qualification"));
  }
}
