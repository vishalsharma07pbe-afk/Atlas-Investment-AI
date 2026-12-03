package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;

/** Owner-triggered local acceptance. Only fixed labels and statuses leave this service. */
@Service
public class OwnerAcceptanceService {
  private final PortfolioReviewService reviews;
  private final OwnerCapitalService capital;
  private final ObjectMapper json;

  public OwnerAcceptanceService(PortfolioReviewService reviews,OwnerCapitalService capital,
                                ObjectMapper json){
    this.reviews=reviews;this.capital=capital;this.json=json;
  }

  public Map<String,Object> run(UUID owner){
    Map<String,Object> review;
    Map<String,Object> plan;
    try { review=reviews.current(owner); } catch (RuntimeException unavailable) { review=Map.of(); }
    try { plan=capital.current(owner); } catch (RuntimeException unavailable) { plan=Map.of(); }
    return summarize(review,plan);
  }

  public Map<String,Object> summarize(Map<String,Object> review,Map<String,Object> capital){
    JsonNode r=json.valueToTree(review),p=json.valueToTree(capital).path("plan");
    var checks=new LinkedHashMap<String,String>();
    int holdings=r.path("holding_count").asInt(-1);
    checks.put("owner_review_contract",holdings>=0&&r.path("holdings").isArray()
        &&r.path("holdings").size()==holdings?"PASS":"BLOCKED");
    checks.put("recorded_holdings",holdings>0?"OBSERVED":holdings==0?"NO_ACTION":"BLOCKED");
    checks.put("journal_lots","PROVISIONAL_JOURNAL_RECONCILED".equals(
        r.path("journal_lot_reconciliation").path("status").asText())?"PROVISIONAL":"BLOCKED");
    checks.put("owner_cash_journal","OWNER_ANCHOR_PLUS_JOURNAL".equals(
        p.path("cash_reconciliation").path("status").asText())?"PROVISIONAL":"BLOCKED");
    checks.put("gross_broker_executions","DEFERRED_OWNER_AUTHORIZATION");
    checks.put("broker_folio_gross_cost","DEFERRED_OWNER_AUTHORIZATION");
    checks.put("sip_same_cash_comparison","RECORDED_SIP_ALTERNATIVES".equals(
        r.path("sip_comparison").path("status").asText())?"PROVISIONAL":"BLOCKED");
    checks.put("broker_settled_cash","DEFERRED_OWNER_AUTHORIZATION");
    checks.put("statutory_tax_lots","BLOCKED");
    checks.put("tax_qualified_after_cost_decisions","BLOCKED");
    // These last gates have no verified source in the current implementation.
    // A journal estimate, gross broker execution, or expense scenario cannot pass them.
    return Map.of("methodology","OWNER_LOCAL_ACCEPTANCE_V2","scope","OWNER_LOCAL_RESEARCH_ONLY",
        "operating_mode","MANUAL_HOLDINGS","broker_verification","DEFERRED_OWNER_AUTHORIZATION",
        "engineering_acceptance","NOT_EVALUATED_BY_OWNER_REPORT",
        "generated_at",Instant.now().toString(),"status","BLOCKED","checks",checks,
        "notice","Read-only manual-holdings acceptance. Broker verification is deferred by owner choice. Recorded cash and lots remain provisional until independently verified; no executable investment decision is implied. No private values or identifiers are included.");
  }
}
