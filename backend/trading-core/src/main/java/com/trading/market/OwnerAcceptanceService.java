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

  private static Instant instant(Object value){
    if(value instanceof Instant stamp)return stamp;
    try{return value instanceof String text?Instant.parse(text):Instant.EPOCH;}
    catch(java.time.DateTimeException invalid){return Instant.EPOCH;}
  }

  public Map<String,Object> summarize(Map<String,Object> review,Map<String,Object> capital){
    // The capital envelope contains native Instant timestamps. Read those
    // directly via instant(), and only convert the nested plan to JSON.
    JsonNode r=json.valueToTree(review),p=json.valueToTree(capital.get("plan"));
    var checks=new LinkedHashMap<String,String>();
    Instant now=Instant.now();
    int holdings=r.path("holding_count").asInt(-1);
    boolean reviewCurrent=r.path("holding_count").isIntegralNumber()&&holdings>=0
        &&r.path("holdings").isArray()&&r.path("holdings").size()==holdings
        &&"PORTFOLIO-INTEGRATED-1".equals(r.path("allocation_review_version").asText())
        &&"OWNER_LOCAL".equals(r.path("investment_analysis").path("scope").asText())
        &&r.path("investment_analysis").path("holding_count").asInt(-1)==holdings
        &&OwnerCapitalSizing.reviewCurrent(OwnerCapitalSizing.timestamp(r.path("generated_at")),now);
    for(JsonNode row:r.path("holdings"))if(!row.isObject()||
        !row.path("investment_analysis").path("qualified").isBoolean()||
        row.path("investment_analysis").path("qualified").asBoolean())reviewCurrent=false;
    Instant generated=instant(capital.get("generatedAt")),expires=instant(capital.get("expiresAt"));
    boolean planCurrent=reviewCurrent&&Boolean.TRUE.equals(capital.get("active"))
        &&"OWNER-CAPITAL-6".equals(p.path("methodology").asText())
        &&!generated.isAfter(now)&&expires.isAfter(now)&&expires.isAfter(generated)
        &&!expires.isAfter(generated.plusSeconds(180));
    checks.put("owner_review_contract",reviewCurrent?"PASS":"BLOCKED");
    checks.put("recorded_holdings",!reviewCurrent?"BLOCKED":holdings>0?"OBSERVED":"NO_ACTION");
    checks.put("journal_lots",reviewCurrent&&"PROVISIONAL_JOURNAL_RECONCILED".equals(
        r.path("journal_lot_reconciliation").path("status").asText())?"PROVISIONAL":"BLOCKED");
    checks.put("owner_cash_journal",planCurrent&&"OWNER_ANCHOR_PLUS_JOURNAL".equals(
        p.path("cash_reconciliation").path("status").asText())?"PROVISIONAL":"BLOCKED");
    checks.put("gross_broker_executions","DEFERRED_OWNER_AUTHORIZATION");
    checks.put("broker_folio_gross_cost","DEFERRED_OWNER_AUTHORIZATION");
    checks.put("sip_same_cash_comparison",reviewCurrent&&"RECORDED_SIP_ALTERNATIVES".equals(
        r.path("sip_comparison").path("status").asText())?"PROVISIONAL":"BLOCKED");
    checks.put("broker_settled_cash","DEFERRED_OWNER_AUTHORIZATION");
    checks.put("statutory_tax_lots","BLOCKED");
    checks.put("tax_qualified_after_cost_decisions","BLOCKED");
    // These last gates have no verified source in the current implementation.
    // A journal estimate, gross broker execution, or expense scenario cannot pass them.
    return Map.of("methodology","OWNER_LOCAL_ACCEPTANCE_V2","scope","OWNER_LOCAL_RESEARCH_ONLY",
        "operating_mode","MANUAL_HOLDINGS","broker_verification","DEFERRED_OWNER_AUTHORIZATION",
        "engineering_acceptance","NOT_EVALUATED_BY_OWNER_REPORT",
        "generated_at",now.toString(),"status","BLOCKED","checks",checks,
        "notice","Read-only manual-holdings acceptance. Broker verification is deferred by owner choice. Recorded cash and lots remain provisional until independently verified; no executable investment decision is implied. No private values or identifiers are included.");
  }
}
