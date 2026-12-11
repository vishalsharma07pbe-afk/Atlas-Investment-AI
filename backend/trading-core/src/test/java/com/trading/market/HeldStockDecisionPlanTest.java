package com.trading.market;

import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.Test;

class HeldStockDecisionPlanTest {
  private final ObjectMapper json=new ObjectMapper();
  private final LocalDate TODAY=LocalDate.of(2026,12,11);
  private final Instant NOW=Instant.parse("2026-12-11T08:00:00Z");
  private final String HASH="a".repeat(64);

  private ObjectNode holding(long id,String isin,int mark,int shares,boolean falling,boolean reviewed){
    ObjectNode row=json.createObjectNode().put("id",id).put("instrument_id",id+100).put("exchange","NSE")
      .put("isin",isin).put("recorded_symbol","FIXTURE").put("quantity",shares).put("average_cost",100)
      .put("invested_inr",100*shares).put("market_value_inr",mark*shares).put("tick_size",new BigDecimal("0.05"));
    row.putObject("research_delivery").put("status","DELIVERED");
    row.putObject("price_evidence").put("status","FRESH").put("basis","OFFICIAL_NSE_FINAL_CLOSE").put("as_of","2026-12-10")
      .putObject("data").put("amount_inr",mark);
    ObjectNode domains=row.putObject("research").putObject("domains");
    ObjectNode annual=domains.putObject("annual").put("status","FRESH").put("as_of","2026-03-31")
      .putObject("data").put("source_sha256",HASH);
    annual.putObject("year_to_date").put("net_profit",150);
    var annualTrends=annual.putObject("provider_comparisons").putArray("items");
    for(String name:List.of("NET_PROFIT","REVENUE"))
      annualTrends.addObject().put("metric",name).put("latest_period","2026-03").put("previous_value",100)
        .put("latest_value",150).put("change_percent",50);
    ObjectNode quarter=domains.putObject("quarterly").put("status","FRESH").put("as_of","2026-09-30")
      .putObject("data").put("source_sha256",HASH);
    quarter.putObject("quarter").put("net_profit",35);
    var quarterTrend=quarter.putObject("provider_comparisons").putArray("items");
    for(String name:List.of("net_profit","revenue"))
      quarterTrend.addObject().put("metric",name).put("latest_value",35).put("year_over_year_growth_percent",10);
    var tech=domains.putObject("technical").put("status","FRESH").put("as_of","2026-12-10").putObject("data");
    tech.putObject("indicators").put("atr_14",4).put("sma_20",falling?mark+5:mark-2)
      .put("sma_50",falling?mark+10:mark-5).put("momentum_20d",falling?-0.12:0.05)
      .put("momentum_1d",0.01).put("relative_volume_20",1.2);
    var pivots=tech.putObject("price_levels");
    pivots.putArray("support").add(mark-1);
    pivots.putArray("resistance").add(mark+20);
    domains.putObject("history").put("status","FRESH").put("as_of","2026-12-10").putObject("data").putArray("bars")
      .addObject().put("trade_date","2026-12-10").put("close",mark).put("volume",1000);
    domains.putObject("corporate_actions").put("status","PARTIAL").putObject("data").putArray("recorded_capital_actions");
    if(reviewed){
      var report=domains.putObject("valuation").put("status","PARTIAL").putObject("data").putObject("reviewed_scenarios")
        .put("status","RECONCILED_CONDITIONAL_SCENARIOS").put("qualified",false)
        .put("price_date","2026-12-10").put("signed_issuer_review_sha256",HASH);
      report.putObject("assumption_policy").put("sha256",HASH);
      var models=report.putObject("models");
      for(String name:List.of("FCFF","FCFE")){
        var model=models.putObject(name).put("isin",isin).put("status","OPERATOR_SOURCE_BOUND_VALUATION_SCENARIO")
          .put("qualified",false).put("model",name).put("price_date","2026-12-10");
        model.putArray("source_hashes").add(HASH).add("b".repeat(64)).add("c".repeat(64));
        var cases=model.putArray("scenarios");
        for(var p:List.of(Map.entry("BEAR",75),Map.entry("BASE",120),Map.entry("BULL",145)))
          cases.addObject().put("case",p.getKey()).put("conditional_value_per_share",p.getValue())
            .put("growth_percent",5).put("discount_percent",10).put("terminal_growth_percent",3);
      }
    }
    return row;
  }

  private HeldStockDecisionPlan.Constraints limits(int spendable,int risk,int maxWeight){
    var mandate=new CapitalMandate("Synthetic long-term policy","MODERATE",120,spendable,0,maxWeight,75,
      Set.of("EQUITY"),Set.of(),TODAY,TODAY.plusMonths(1),true);
    return new HeldStockDecisionPlan.Constraints(mandate,BigDecimal.valueOf(spendable),BigDecimal.valueOf(risk),"OWNER_CASH_AVAILABLE");
  }

  private JsonNode evaluate(HeldStockDecisionPlan.Constraints limits,ObjectNode... rows){
    int value=Arrays.stream(rows).mapToInt(row->row.path("market_value_inr").asInt()).sum();
    return json.valueToTree(HeldStockDecisionPlan.evaluate(Map.of("holdings",List.of(rows),"summary",
      Map.of("verified_market_value_inr",value,"priced_count",rows.length)),Map.of(),limits,json,NOW));
  }
  private JsonNode plan(JsonNode report,long id){
    for(JsonNode row:report.path("holdings"))if(row.path("holding_id").asLong()==id)return row;
    throw new AssertionError("Missing test position");
  }

  @Test void growingBusinessInCorrectionWaitsWithoutTreatingPriceAsBusinessDeterioration(){
    var row=holding(1,"INE000A01018",90,10,true,true);
    var plan=plan(evaluate(HeldStockDecisionPlan.Constraints.unknown(),row),1);
    assertEquals("WAIT_BETTER_ENTRY",plan.path("primary_action").asText());
    assertEquals("IMPROVING",plan.path("thesis").path("state").asText());
    assertEquals("TECHNICAL_WEAKNESS",plan.path("root_causes").get(0).path("code").asText());
    assertTrue(plan.path("price_plan").path("entry").isNull());
  }

  @Test void adverseAuditAndWeakeningResultsUseDifferentActions(){
    var audit=holding(1,"INE000A01018",140,10,false,true);
    var article=holding(2,"INE000A01026",80,5,true,false);
    var da=(ObjectNode)audit.path("research").path("domains").path("annual").path("data");
    da.put("audit_opinion","ADVERSE_OPINION");
    var domains=article.path("research").path("domains");
    ((ObjectNode)domains.path("quarterly").path("data").path("quarter")).put("net_profit",-5);
    ((ObjectNode)domains.path("annual").path("data").path("year_to_date")).put("net_profit",-6);
    var report=evaluate(HeldStockDecisionPlan.Constraints.unknown(),audit,article);
    assertEquals("EXIT_REVIEW",plan(report,1).path("primary_action").asText());
    assertEquals("PAUSE_ADDITIONAL_INVESTMENT",plan(report,2).path("primary_action").asText());
    assertEquals("WEAKENING",plan(report,2).path("thesis").path("state").asText());
  }

  @Test void profitableExpensiveHoldingUsesReviewedValuationAndReportsConditionalDownside(){
    var row=holding(1,"INE000A01018",160,10,false,true);
    var plan=plan(evaluate(HeldStockDecisionPlan.Constraints.unknown(),row),1);
    assertEquals("PARTIAL_PROFIT_BOOKING",plan.path("primary_action").asText());
    var bear=plan.path("outlook").path("cases").get(0);
    assertEquals(-250,bear.path("gross_position_pl_inr").asInt());
    assertEquals(850,bear.path("downside_from_mark_inr").asInt());
    row.put("average_cost",170).put("invested_inr",1700);
    assertEquals("REDUCE_EXPOSURE",plan(evaluate(HeldStockDecisionPlan.Constraints.unknown(),row),1).path("primary_action").asText());
  }

  @Test void concentrationAndInadequateCashBlockAdditionsIndependently(){
    var a=holding(1,"INE000A01018",91,10,false,true);
    var large=holding(2,"INE000A01026",100,300,false,false);
    assertEquals("REDUCE_EXPOSURE",plan(evaluate(limits(2000,90,10),a,large),2).path("primary_action").asText());
    var zero=evaluate(limits(0,0,20),a,large);
    assertEquals("PAUSE_ADDITIONAL_INVESTMENT",plan(zero,1).path("primary_action").asText());
    assertEquals(0,zero.path("portfolio").path("allocation_count").asInt());
  }

  @Test void competingHoldingsShareCashRiskAndWholeShares(){
    var a=holding(1,"INE000A01018",91,10,false,true);
    var b=holding(2,"INE000A01026",92,10,false,true);
    var large=holding(3,"INE000A01034",100,300,false,false);
    var report=evaluate(limits(400,50,20),a,b,large);
    assertEquals(1,report.path("portfolio").path("allocation_count").asInt());
    assertEquals("AVERAGE_GRADUALLY",plan(report,1).path("primary_action").asText());
    assertEquals("PAUSE_ADDITIONAL_INVESTMENT",plan(report,2).path("primary_action").asText());
    var stage=plan(report,1).path("averaging").path("stages_cumulative").get(0);
    assertEquals(1,stage.path("whole_shares_added").asInt());
    assertEquals(1000,plan(report,1).path("averaging").path("no_addition_baseline").path("gross_recorded_cost_inr").asInt());
    assertTrue(report.path("portfolio").path("allocated_cash_inr").asDouble()<=400);
    assertTrue(report.path("portfolio").path("allocated_risk_inr").asDouble()<=50);
  }

  @Test void incompleteOrConflictingResearchKeepsSafeFallbacks(){
    var row=holding(1,"INE000A01018",91,10,false,false);
    var domains=(ObjectNode)row.path("research").path("domains");
    domains.remove(List.of("annual","quarterly"));
    var plan=plan(evaluate(HeldStockDecisionPlan.Constraints.unknown(),row),1);
    assertEquals("INSUFFICIENT_EVIDENCE",plan.path("primary_action").asText());
    assertEquals(9,plan.path("candidates").size());
    assertTrue(plan.path("price_plan").path("target").isNull());
    assertEquals("REVIEWED_CURRENT_PER_SHARE_SCENARIOS_REQUIRED",plan.path("outlook").path("status").asText());
    domains.putObject("annual").put("status","WITHHELD");
    assertEquals("PAUSE_ADDITIONAL_INVESTMENT",plan(evaluate(HeldStockDecisionPlan.Constraints.unknown(),row),1).path("primary_action").asText());
  }

  @Test void arithmeticUsesWholeAddedSharesAndKeepsHistoricalCostSeparate(){
    var addition=HeldStockDecisionPlan.arithmetic(new BigDecimal("10"),new BigDecimal("1000"),new BigDecimal("80"),
      new BigDecimal("5"),new BigDecimal("70"),new BigDecimal("55"),new BigDecimal("5000"));
    assertEquals(new BigDecimal("1350"),addition.get("gross_recorded_cost_inr"));
    assertEquals(new BigDecimal("90"),addition.get("new_average_before_cost_inr"));
    assertEquals(new BigDecimal("78.50"),addition.get("incremental_downside_with_cost_buffer_inr"));
    assertEquals(new BigDecimal("-525"),addition.get("gross_pl_at_adverse_price_inr"));
    assertEquals(new BigDecimal("-528.50"),addition.get("pl_at_adverse_after_cost_buffer_inr"));
    assertEquals(new BigDecimal("80"),addition.get("exposure_valuation_mark_inr"));
    assertEquals(new BigDecimal("1200"),addition.get("projected_holding_value_inr"));
    assertEquals(new BigDecimal("5400"),addition.get("projected_equity_value_inr"));
    assertEquals(22.222222,((BigDecimal)addition.get("projected_holding_weight_pct")).doubleValue(),0.00001);
  }

  @Test void annualAndQuarterInSamePeriodGiveDatedFactsAndMonitoringOnly(){
    var row=holding(1,"INE000A01018",90,10,true,false);
    var domains=row.path("research").path("domains");
    ((ObjectNode)domains.path("quarterly")).put("as_of","2026-09-30");
    var annual=(ObjectNode)domains.path("annual");
    annual.put("as_of","2026-09-30").put("source","nse_filing");
    ((ObjectNode)annual.path("data")).put("board_approval_date","2026-11-03");
    var plan=plan(evaluate(HeldStockDecisionPlan.Constraints.unknown(),row),1);
    assertEquals("INSUFFICIENT_EVIDENCE",plan.path("thesis").path("state").asText());
    assertEquals(2,plan.path("coaching").path("observations").size());
    assertEquals("2026-11-03",plan.path("checkpoint").path("dated_company_events").get(0).path("event_date").asText());
    var price=plan.path("price_plan");
    assertEquals("MONITORING_ONLY",price.path("technical_observations").path("kind").asText());
    assertTrue(price.path("entry").isNull());
    assertTrue(price.path("target").isNull());
    assertTrue(price.path("stop_loss_recommendation").isNull());
  }
}
