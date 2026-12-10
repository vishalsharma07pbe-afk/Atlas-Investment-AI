package com.trading.market;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.net.URI;
import java.net.http.*;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

@Service
public class OwnerCapitalService {
  private final JdbcTemplate db;
  private final ObjectMapper json;
  private final PortfolioReviewService reviews;
  private final OwnerResearchActions actions;
  private final URI overview;
  private final HttpClient http=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
  private final boolean enabled;

  public OwnerCapitalService(JdbcTemplate db,ObjectMapper json,PortfolioReviewService reviews,OwnerResearchActions actions,
      @Value("${atlas.ai.intelligence-url:http://intelligence:8000}") String intelligence,
      @Value("${ATLAS_PORTFOLIO_REVIEW_ENABLED:false}") boolean enabled) {
    this.db=db;this.json=json;this.reviews=reviews;this.actions=actions;this.enabled=enabled;
    this.overview=URI.create(intelligence+"/api/v1/intelligence/research/overview");
  }
  private String encode(Object obj) {
    try{return json.writeValueAsString(obj);}catch(JsonProcessingException ex){throw new IllegalStateException("Plan input unavailable");}
  }
  private JsonNode decode(String data) {
    try{return json.readTree(data);}catch(JsonProcessingException ex){throw new IllegalStateException("Plan input unavailable");}
  }
  public void save(UUID owner,long expected,CapitalMandate value){
    if(value==null || !value.valid(LocalDate.now(MarketCalendarService.IST)))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Check consent, cash date, limits and mandate expiry.");
    String body=encode(value);
    int changed=expected==0 ? db.update("""
      INSERT INTO portfolio_research_mandates(user_id,active,mandate) VALUES(?,true,?::jsonb)
      ON CONFLICT(user_id) DO NOTHING
      """,owner,body) : db.update("""
      UPDATE portfolio_research_mandates SET mandate=?::jsonb,active=true,revision=revision+1,
      updated_at=now(),last_planned_at=NULL WHERE user_id=? AND revision=?
      """,body,owner,expected);
    if(changed!=1)throw new ResponseStatusException(HttpStatus.CONFLICT,"Mandate changed. Refresh before saving.");
  }
  public void revoke(UUID owner,long expected){
    if(db.update("""
      UPDATE portfolio_research_mandates SET active=false,revision=revision+1,updated_at=now(),last_planned_at=NULL
      WHERE user_id=? AND revision=? AND active
      """,owner,expected)!=1)throw new ResponseStatusException(HttpStatus.CONFLICT,"Mandate changed. Refresh before revoking.");
  }
  private String holdingsRevision(UUID owner){
    return db.queryForObject("""
      SELECT md5(coalesce(string_agg(id::text||':'||updated_at::text,',' ORDER BY id),''))
      FROM personal_holdings WHERE user_id=?
      """,String.class,owner);
  }
  public Map<String,Object> current(UUID owner){
    var rows=db.queryForList("""
      SELECT m.revision,m.active,m.mandate::text,p.id AS plan_id,p.plan::text,p.generated_at,p.expires_at,p.holdings_revision,
        p.inputs->'review'->>'journal_revision' AS journal_revision,
        p.inputs->>'cashRevision' AS cash_revision,p.inputs->>'methodology' AS methodology,
        p.inputs->'review'->>'sip_revision' AS sip_revision,
        (SELECT md5(coalesce(string_agg(jsonb_build_array(id,transaction_date,transaction_type,
           asset_type,symbol,quantity,unit_price,cash_amount,source_reference)::text,',' ORDER BY id),'')) FROM
           (SELECT id,transaction_date,transaction_type,asset_type,symbol,quantity,unit_price,cash_amount,source_reference
            FROM portfolio_transactions WHERE user_id=m.user_id AND transaction_type IN ('BUY','SELL','DIVIDEND','FEE') ORDER BY id LIMIT 5001) j) AS current_journal
      FROM portfolio_research_mandates m LEFT JOIN LATERAL
        (SELECT * FROM portfolio_capital_plans p WHERE p.user_id=m.user_id AND p.mandate_revision=m.revision
         ORDER BY generated_at DESC,id DESC LIMIT 1) p ON true WHERE m.user_id=?
      """,owner);
    if(rows.isEmpty())return Map.of("revision",0,"active",false,"availability","MANDATE_REQUIRED","plan",OwnerCapitalSizing.held("MANDATE_REQUIRED",0));
    var r=rows.getFirst();boolean active=Boolean.TRUE.equals(r.get("active"));
    JsonNode mandate=decode((String)r.get("mandate"));long cash=mandate.path("cash").asLong();
    var reply=new LinkedHashMap<String,Object>();
    reply.put("revision",r.get("revision"));reply.put("active",active);reply.put("mandate",mandate);
    reply.put("acknowledgedActions",actions.recent(owner));
    String status=!active?"MANDATE_REVOKED":!enabled?"SCHEDULER_DISABLED":"AWAITING_CURRENT_PLAN";
    String availability=status;
    Instant now=Instant.now();
    if(active && enabled){
      if(!currentMandate(mandate,now))availability="MANDATE_INVALID_OR_EXPIRED";
      else if(r.get("plan_id")==null)availability="AWAITING_CURRENT_PLAN";
      else if(!OwnerCapitalSizing.VERSION.equals(r.get("methodology")))availability="PLAN_METHOD_CHANGED";
      else if(!(r.get("generated_at") instanceof java.sql.Timestamp generated)
          ||!(r.get("expires_at") instanceof java.sql.Timestamp expires)
          ||!planWindowCurrent(generated.toInstant(),expires.toInstant(),now))availability="PLAN_EXPIRED_OR_INVALID";
      else if(!currentCashRevision(owner,mandate,r.get("cash_revision"))
          ||!(r.get("sip_revision") instanceof String sipRevision)
          ||!sipRevision.equals(PortfolioSipComparison.revision(db,owner))
          ||!Objects.equals(r.get("holdings_revision"),holdingsRevision(owner))
          ||!Objects.equals(r.get("current_journal"),r.get("journal_revision")))availability="OWNER_INPUT_REVISION_CHANGED";
      else{
        reply.put("plan",decode((String)r.get("plan")));reply.put("expiresAt",expires.toInstant());reply.put("generatedAt",generated.toInstant());
        reply.put("planId",r.get("plan_id"));availability="CURRENT_PLAN";
      }
    }
    reply.put("availability",availability);
    if(!"CURRENT_PLAN".equals(availability))reply.put("plan",OwnerCapitalSizing.held(status,cash));
    return reply;
  }

  private boolean currentMandate(JsonNode mandate,Instant now){
    try{
      var value=json.treeToValue(mandate,CapitalMandate.class);
      return value!=null&&value.valid(now.atZone(MarketCalendarService.IST).toLocalDate());
    }catch(JsonProcessingException|IllegalArgumentException ex){return false;}
  }

  static boolean planWindowCurrent(Instant generated,Instant expires,Instant now){
    return generated!=null&&expires!=null&&now!=null&&!generated.isAfter(now)
        &&expires.isAfter(now)&&!expires.isAfter(generated.plusSeconds(180));
  }

  public void acknowledge(UUID owner, long planId, String identity) {
    OwnerResearchActions.validIdentity(identity);
    var plan = current(owner);
    if (!(plan.get("planId") instanceof Number id) || id.longValue() != planId)
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Research plan has changed or expired.");
    actions.acknowledge(owner, planId, identity);
  }

  private boolean currentCashRevision(UUID owner, JsonNode mandate, Object expected) {
    if (!(expected instanceof String revision)) return false;
    try {
      var anchor = LocalDate.parse(mandate.path("cashDate").asText());
      return revision.equals(PortfolioCashReconciliation.revision(db, owner, anchor));
    } catch (DateTimeException ex) {
      return false;
    }
  }

  static Long nextInstallmentReserve(JsonNode budget){
    if(!Set.of("RECORDED_CASH_COVERS_NEXT_INSTALLMENTS","RECORDED_CASH_SHORTFALL").contains(budget.path("status").asText()))return null;
    JsonNode total=budget.path("installmentTotal");
    if(!total.isNumber()||!Double.isFinite(total.asDouble())||total.asDouble()<0||total.asDouble()>100000000000000d)return null;
    return total.decimalValue().setScale(0,java.math.RoundingMode.CEILING).longValueExact();
  }

  private JsonNode publicReport(){
    try{
      var request=HttpRequest.newBuilder(overview).timeout(Duration.ofSeconds(8)).GET().build();
      var response=http.send(request,HttpResponse.BodyHandlers.ofInputStream());
      try(InputStream stream=response.body()){
        if(response.statusCode()!=200)return json.createObjectNode();
        byte[] data=stream.readNBytes(8_000_001);
        if(data.length>8_000_000)return json.createObjectNode();
        return json.readTree(data).path("investment_analyst");
      }
    }catch(InterruptedException ex){Thread.currentThread().interrupt();return json.createObjectNode();}
    catch(java.io.IOException ex){return json.createObjectNode();}
  }
  private static ObjectNode keep(JsonNode object,String...fields){
    ObjectNode result=com.fasterxml.jackson.databind.node.JsonNodeFactory.instance.objectNode();
    for(String field:fields)if(object.has(field))result.set(field,object.get(field));
    return result;
  }
  @Scheduled(initialDelayString="${atlas.portfolio.capital.initial-ms:65000}",fixedDelayString="${atlas.portfolio.capital.poll-ms:60000}")
  public void refreshDue(){
    if(!enabled)return;
    var due=db.queryForList("""
      SELECT user_id,revision,mandate::text,updated_at FROM portfolio_research_mandates
      WHERE active AND (last_planned_at IS NULL OR last_planned_at<clock_timestamp()-interval '2 minutes')
      ORDER BY last_planned_at NULLS FIRST,user_id LIMIT 5
      """);
    if(due.isEmpty())return;
    JsonNode raw=publicReport();
    JsonNode report=keep(raw,"research_date","capital_eligibility","stocks","funds");
    for(var row:due){
      UUID owner=(UUID)row.get("user_id");long revision=((Number)row.get("revision")).longValue();
      var claim = db.queryForList("""
        UPDATE portfolio_research_mandates SET last_planned_at=clock_timestamp()
        WHERE user_id=? AND revision=? AND active
          AND (last_planned_at IS NULL OR last_planned_at<clock_timestamp()-interval '2 minutes')
        RETURNING last_planned_at
        """, java.sql.Timestamp.class, owner, revision);
      if (claim.isEmpty()) continue;
      var claimedAt = claim.getFirst();
      try{
        var mandate=json.readValue((String)row.get("mandate"),CapitalMandate.class);
        String before=holdingsRevision(owner);
        var review=keep(json.valueToTree(reviews.current(owner)),"holdings","holding_count","investment_analysis",
            "portfolio_level_risk","diversification","generated_at","journal_revision","manual_choices","sip_revision",
            "equity_correlation","allocation_review_version");
        Instant now=Instant.now();
        if (mandate.cashDate() == null) continue;
        String cashRevision = PortfolioCashReconciliation.revision(db, owner, mandate.cashDate());
        var cash = PortfolioCashReconciliation.collect(db, owner, mandate,
            now.atZone(MarketCalendarService.IST).toLocalDate(), (java.sql.Timestamp)row.get("updated_at"));
        Instant reviewStamp=OwnerCapitalSizing.timestamp(review.path("generated_at"));
        boolean reviewCurrent=OwnerCapitalSizing.reviewCurrent(reviewStamp,now);
        JsonNode manual=reviewCurrent?PortfolioManualChoices.withBudget(review.path("manual_choices"),mandate,cash,
            now.atZone(MarketCalendarService.IST).toLocalDate()):json.createObjectNode();
        var installment=manual.path("nextInstallmentBudget");
        Map<String,Object> sizing;
        Long commitments=nextInstallmentReserve(installment);
        if(!cash.usable())sizing=OwnerCapitalSizing.held(cash.status(),0);
        else if(!reviewCurrent)sizing=OwnerCapitalSizing.held("OWNER_EVIDENCE_INCOMPLETE",cash.availableCash());
        else if(commitments==null)sizing=OwnerCapitalSizing.held("SIP_SCHEDULE_EVIDENCE_REQUIRED",cash.availableCash());
        else sizing=OwnerCapitalSizing.compute(mandate,review,report,now,cash.availableCash(),commitments);
        var plan = new LinkedHashMap<>(sizing);
        plan.put("cash_reconciliation", cash);
        plan.put("manual_choices",manual);
        plan.put("contribution_funding",PortfolioContributionFunding.assess(
            review.path("diversification").path("monthly_contribution_research"),manual,mandate,cash,
            reviewStamp,now));
        if(commitments!=null)plan.put("nextInstallmentsReserved",commitments);
        plan.put("portfolio_decision_review",PortfolioDecisionReview.assess(review,manual,
            json.valueToTree(sizing),mandate,cash,now));
        Instant expires=now.plusSeconds(180);
        Instant midnight=now.atZone(MarketCalendarService.IST).toLocalDate().plusDays(1)
            .atStartOfDay(MarketCalendarService.IST).toInstant();
        if(midnight.isBefore(expires))expires=midnight;
        // Manual choices and contribution runway depend on the same owner review
        // even when the new-capital allocation is empty.
        if(reviewCurrent){
          Instant reviewExpiry=reviewStamp.plusSeconds(600);
          if(reviewExpiry.isBefore(expires))expires=reviewExpiry;
        }
        if(((Number)plan.get("planned")).longValue()>0){
          Instant gateExpiry=OwnerCapitalSizing.timestamp(report.path("capital_eligibility").path("expires_at"));
          if(gateExpiry.isBefore(expires))expires=gateExpiry;
        }
        var queue = new ArrayList<Map<String,Object>>();
        var allocations = (List<?>) plan.get("allocations");
        for (int rank = 0; rank < allocations.size(); rank++) {
          var allocation = (Map<?,?>) allocations.get(rank);
          queue.add(Map.of("rank",rank+1,"identity",allocation.get("identity"),
              "label",allocation.get("label"),"amount",allocation.get("amount"),
              "status","RESEARCH_REVIEW","alternative","KEEP_CASH_UNALLOCATED",
              "expiresAt",expires.toString()));
        }
        plan.put("research_actions",queue);
        var inputs=Map.of("mandate",mandate,"review",review,"publicReport",report,"methodology",OwnerCapitalSizing.VERSION,"evaluatedAt",now.toString(),
            "cashRevision",cashRevision,"cashReconciliation",cash);
        String encoded=encode(inputs);
        String hash=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(encoded.getBytes(StandardCharsets.UTF_8)));
        if(!Objects.equals(before,holdingsRevision(owner)) ||
            !Objects.equals(cashRevision,PortfolioCashReconciliation.revision(db, owner, mandate.cashDate()))||
            !review.path("sip_revision").isTextual()||
            !Objects.equals(review.path("sip_revision").asText(),PortfolioSipComparison.revision(db,owner))) continue;
        db.update("""
          WITH published AS (
            INSERT INTO portfolio_capital_plans(user_id,mandate_revision,holdings_revision,input_hash,generated_at,expires_at,inputs,plan)
            SELECT user_id,revision,?,?,?,?,?::jsonb,?::jsonb FROM portfolio_research_mandates
            WHERE user_id=? AND revision=? AND active AND last_planned_at=?
              AND last_planned_at > clock_timestamp()-interval '2 minutes'
              AND ? > clock_timestamp()
            ON CONFLICT(user_id,mandate_revision,input_hash) DO NOTHING
            RETURNING user_id,mandate_revision,generated_at
          )
          INSERT INTO user_notification_history(user_id,event_type,title,message,source_code,source_reference,
            occurred_at,dedupe_key,delivery_channel,delivery_status)
          SELECT user_id,'CAPITAL_RESEARCH_PLAN','Capital research plan available',
            'Open the current ATLAS research plan to review conditional allocations.',
            'ATLAS_OWNER_CAPITAL',mandate_revision::text,generated_at,
            'owner-capital:'||mandate_revision||':'||(generated_at AT TIME ZONE 'Asia/Kolkata')::date,
            'IN_APP','DELIVERED'
          FROM published WHERE ? > 0
          ON CONFLICT DO NOTHING
          """,before,hash,java.sql.Timestamp.from(now),java.sql.Timestamp.from(expires),encoded,encode(plan),
            owner,revision,claimedAt,java.sql.Timestamp.from(expires),queue.size());

      }catch(JsonProcessingException|java.security.NoSuchAlgorithmException|RuntimeException ex){
        // Isolate an unavailable owner snapshot; any older capital plan expires independently.
      }
    }
  }
}
