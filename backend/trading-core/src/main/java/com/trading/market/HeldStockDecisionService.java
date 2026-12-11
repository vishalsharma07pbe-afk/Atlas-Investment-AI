package com.trading.market;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import static com.trading.market.HeldStockDecisionPlan.fields;

/** Existing private portfolio worker publishes revisions; owner HTTP reads local state. */
@Service
public class HeldStockDecisionService {
  private static final Duration VALIDITY=Duration.ofMinutes(8);
  private final JdbcTemplate db;
  private final ObjectMapper json;
  private final PortfolioReviewService review;
  private final TransactionTemplate transaction;
  private final boolean marketAuthorized;

  public HeldStockDecisionService(JdbcTemplate db,ObjectMapper json,PortfolioReviewService review,
      PlatformTransactionManager manager,
      @Value("${MARKET_DATA_USAGE_RIGHTS_CONFIRMED:false}") boolean rights,
      @Value("${MARKET_DATA_ENTITLEMENT_CONFIRMED:false}") boolean entitlement,
      @Value("${ATLAS_UPSTOX_PRICE_ADJUSTED_NSE_CONFIRMED:false}") boolean adjustedNse){
    this.db=db;this.json=json;this.review=review;this.transaction=new TransactionTemplate(manager);
    this.marketAuthorized=rights&&entitlement&&adjustedNse;
  }

  record Inputs(String revision,CapitalMandate mandate,Timestamp mandateUpdatedAt) {}
  private record Saved(long revision,String method,String inputs,String evidence,Instant generated,Instant checked,JsonNode plan) {}

  public Map<String,Object> current(UUID owner){
    Instant now=Instant.now();
    Saved latest=readLatest(owner);
    var previous=history(owner);
    Inputs current=inputs(owner,now);
    if(latest==null||!valid(latest,current,now))
      return pending(owner,previous,latest==null?"AWAITING_SCHEDULED_RESEARCH":"OWNER_INPUTS_CHANGED_OR_PLAN_EXPIRED");
    return fields("methodology",HeldStockDecisionPlan.VERSION,"scope",HeldStockDecisionPlan.SCOPE,"status","CURRENT",
      "revision",latest.revision,"generated_at",latest.generated,"last_checked_at",latest.checked,
      "expires_at",expires(latest,now),"portfolio",latest.plan.path("portfolio"),"holdings",latest.plan.path("holdings"),
      "previous_revisions",previous.stream().filter(r->!r.get("revision").equals(latest.revision)).toList(),"research_only",true);
  }

  public Map<String,Object> previous(UUID owner,long revision){
    var rows=db.queryForList("""
      SELECT id,methodology,owner_inputs,evidence_fingerprint,generated_at,checked_at,plan::text AS plan
      FROM held_stock_decision_revisions WHERE user_id=? AND id=?
      """,owner,revision);
    if(rows.isEmpty())return fields("scope",HeldStockDecisionPlan.SCOPE,"status","REVISION_UNAVAILABLE");
    Saved saved=saved(rows.getFirst());
    return fields("scope",HeldStockDecisionPlan.SCOPE,"status","HISTORICAL_RESEARCH_ONLY","revision",saved.revision,
      "methodology",saved.method,"generated_at",saved.generated,"plan",saved.plan);
  }

  public Map<String,Object> hypothetical(UUID owner,long holdingId,long shares,BigDecimal entry,BigDecimal adverse){
    if(holdingId<=0||shares<0||shares>1000000||!validPrice(entry,false)||
       adverse!=null&&(!validPrice(adverse,true)||adverse.compareTo(entry)>0))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid hypothetical share quantity or price.");
    var holding=db.queryForList("""
      SELECT quantity,average_cost FROM personal_holdings
      WHERE user_id=? AND id=? AND asset_type='EQUITY' AND quantity>0
      """,owner,holdingId);
    if(holding.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Holding unavailable.");
    BigDecimal quantity=(BigDecimal)holding.getFirst().get("quantity"),average=(BigDecimal)holding.getFirst().get("average_cost");
    if(average==null||average.signum()<=0)return fields("scope",HeldStockDecisionPlan.SCOPE,"status","RECORDED_COST_REQUIRED");
    JsonNode current=json.valueToTree(current(owner));
    JsonNode portfolio=current.path("portfolio");
    BigDecimal mark=null,equity=portfolio.path("complete_mark_coverage").asBoolean()?
      HeldStockDecisionEvidence.positive(portfolio.path("equity_value_inr")):null;
    for(JsonNode row:current.path("holdings"))if(row.path("holding_id").asLong()==holdingId)
      mark=HeldStockDecisionEvidence.positive(row.path("position").path("verified_mark_inr"));
    BigDecimal cost=quantity.multiply(average);
    return fields("scope",HeldStockDecisionPlan.SCOPE,"methodology",HeldStockDecisionPlan.VERSION,
      "status","OWNER_DEFINED_HYPOTHETICAL","funding_status","NO_CAPITAL_RESERVED",
      "no_addition_baseline",HeldStockDecisionPlan.arithmetic(quantity,cost,mark,BigDecimal.ZERO,BigDecimal.ZERO,adverse,equity),
      "scenario",HeldStockDecisionPlan.arithmetic(quantity,cost,mark,BigDecimal.valueOf(shares),entry,adverse,equity),
      "cost_basis","ESTIMATED_COST_BUFFER_EXCLUDES_OWNER_TAX_AND_EXECUTION_VARIATION");
  }

  private static boolean validPrice(BigDecimal price,boolean zeroAllowed){
    return price!=null&&price.signum()>=(zeroAllowed?0:1)&&price.scale()<=6&&price.compareTo(new BigDecimal("100000000"))<=0;
  }

  void refreshDue(){
    var due=db.queryForList("""
      SELECT u.id
      FROM atlas_users u
      LEFT JOIN LATERAL (SELECT checked_at FROM held_stock_decision_revisions r
        WHERE r.user_id=u.id ORDER BY r.id DESC LIMIT 1) latest ON true
      WHERE EXISTS(SELECT 1 FROM personal_holdings h WHERE h.user_id=u.id
        AND h.asset_type='EQUITY' AND h.quantity>0)
        AND (latest.checked_at IS NULL OR latest.checked_at<now()-interval '4 minutes')
      ORDER BY latest.checked_at NULLS FIRST,u.id LIMIT 5
      """,UUID.class);
    for(UUID owner:due)try{refresh(owner);}
    catch(org.springframework.dao.DataAccessException|IllegalStateException ignored){
      // Independent owners and acquisition lanes continue after a transient private read failure.
    }
  }

  void refresh(UUID owner){
    Instant started=Instant.now();
    Inputs before=inputs(owner,started);
    var foundation=review.heldStocks(owner);
    if(!(foundation.get("holdings") instanceof List<?> holdings)||holdings.isEmpty())return;
    var ownerRows=new ArrayList<Map<String,Object>>();
    for(Object value:holdings)if(value instanceof Map<?,?> source){
      var row=new HashMap<String,Object>();
      for(var entry:source.entrySet())if(entry.getKey() instanceof String key)row.put(key,entry.getValue());
      row.put("asset_type","EQUITY");
      ownerRows.add(row);
    }
    var relative=marketAuthorized?PortfolioHoldingRelativeStrength.collect(db,ownerRows,
      started.atZone(MarketCalendarService.IST).toLocalDate()):Map.<String,Object>of();
    var plan=HeldStockDecisionPlan.evaluate(foundation,relative,constraints(owner,before,started),json,started);
    String payload=encode(plan),fingerprint=digest(material(json.valueToTree(plan)).toString());
    Instant checked=Instant.now();
    if(!sameDay(started,checked)||checked.isAfter(started.plus(VALIDITY)))return;
    transaction.executeWithoutResult(status->{
      db.queryForObject("SELECT id FROM atlas_users WHERE id=? FOR UPDATE",UUID.class,owner);
      if(!before.revision.equals(inputs(owner,checked).revision))return;
      Saved latest=readLatest(owner);
      if(latest!=null&&latest.checked.isAfter(started))return;
      if(latest!=null&&latest.inputs.equals(before.revision)&&sameDay(latest.generated,checked)&&
         HeldStockDecisionPlan.VERSION.equals(latest.method)&&latest.evidence.equals(fingerprint)){
        db.update("UPDATE held_stock_decision_revisions SET checked_at=? WHERE user_id=? AND id=?",
          Timestamp.from(checked),owner,latest.revision);
      }else{
        db.update("""
          INSERT INTO held_stock_decision_revisions(user_id,methodology,owner_inputs,evidence_fingerprint,generated_at,checked_at,plan)
          VALUES(?,?,?,?,?,?,?::jsonb)
          """,owner,HeldStockDecisionPlan.VERSION,before.revision,fingerprint,Timestamp.from(started),Timestamp.from(checked),payload);
      }
    });
  }

  private HeldStockDecisionPlan.Constraints constraints(UUID owner,Inputs in,Instant now){
    CapitalMandate mandate=in.mandate;
    if(mandate==null)return HeldStockDecisionPlan.Constraints.unknown();
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    var cash=PortfolioCashReconciliation.collect(db,owner,mandate,today,in.mandateUpdatedAt);
    if(!cash.usable())return new HeldStockDecisionPlan.Constraints(mandate,null,null,cash.status());
    // Reserve other known owner commitments through the existing local calculation.
    // The existing capital plan is not a source of market candidates for this batch.
    var existing=review.current(owner);
    JsonNode choices=PortfolioManualChoices.withBudget(json.valueToTree(existing.get("manual_choices")),mandate,cash,today);
    Long obligations=OwnerCapitalService.nextInstallmentReserve(choices.path("nextInstallmentBudget"));
    if(obligations==null)return new HeldStockDecisionPlan.Constraints(mandate,null,null,"OWNER_COMMITMENTS_UNVERIFIED");
    long usable=Math.max(0,cash.availableCash()-mandate.reserve()-obligations);
    BigDecimal budget=BigDecimal.valueOf(usable);
    BigDecimal riskRate=BigDecimal.valueOf(Math.min(mandate.maxStopRiskBps(),75)).movePointLeft(4);
    return new HeldStockDecisionPlan.Constraints(mandate,budget,budget.multiply(riskRate),
      usable==0?"NO_SPENDABLE_CASH":"OWNER_CASH_AFTER_RESERVE_AND_COMMITMENTS");
  }

  private Inputs inputs(UUID owner,Instant now){
    String holdings=db.queryForObject("""
      SELECT md5(coalesce(string_agg(jsonb_build_array(p.id,p.symbol,p.quantity,p.average_cost,
        i.id,i.isin,i.exchange,i.tick_size)::text,',' ORDER BY p.id),''))
      FROM personal_holdings p
      """+PortfolioEquityIdentity.JOIN+"""
      WHERE p.user_id=? AND p.asset_type='EQUITY' AND p.quantity>0
      """,String.class,owner);
    var mandateRows=db.queryForList("""
      SELECT revision,active,mandate::text AS mandate,updated_at
      FROM portfolio_research_mandates WHERE user_id=?
      """,owner);
    if(mandateRows.isEmpty())return new Inputs(digest(holdings+"|NONE|"+marketAuthorized),null,null);
    var row=mandateRows.getFirst();
    String base=holdings+"|"+row.get("revision")+"|"+row.get("active")+"|"+marketAuthorized;
    if(!Boolean.TRUE.equals(row.get("active")))return new Inputs(digest(base),null,null);
    try{
      CapitalMandate mandate=json.readValue((String)row.get("mandate"),CapitalMandate.class);
      if(mandate==null||!mandate.valid(now.atZone(MarketCalendarService.IST).toLocalDate()))
        return new Inputs(digest(base+"|INVALID"),null,null);
      String cash=PortfolioCashReconciliation.revision(db,owner,mandate.cashDate());
      // Match the same schedules used when reserving commitments at publication.
      String commitments=PortfolioSipComparison.revision(db,owner);
      return new Inputs(digest(base+"|"+cash+"|"+commitments),mandate,(Timestamp)row.get("updated_at"));
    }catch(JsonProcessingException|IllegalArgumentException ex){return new Inputs(digest(base+"|INVALID"),null,null);}
  }

  private List<Map<String,Object>> history(UUID owner){
    return db.queryForList("""
      SELECT id,methodology,generated_at,plan->'portfolio'->'action_counts' AS actions
      FROM held_stock_decision_revisions WHERE user_id=? ORDER BY id DESC LIMIT 8
      """,owner).stream().map(r->fields("revision",r.get("id"),"methodology",r.get("methodology"),
        "generated_at",r.get("generated_at"),"action_counts",decode(Objects.toString(r.get("actions"),"{}")))).toList();
  }

  private Map<String,Object> pending(UUID owner,List<Map<String,Object>> history,String reason){
    var holdings=db.queryForList("""
      SELECT id AS holding_id,symbol FROM personal_holdings
      WHERE user_id=? AND asset_type='EQUITY' AND quantity>0 ORDER BY id
      """,owner);
    var waiting=holdings.stream().map(r->fields("holding_id",r.get("holding_id"),"symbol",r.get("symbol"),
      "primary_action","INSUFFICIENT_EVIDENCE","reason",reason)).toList();
    return fields("methodology",HeldStockDecisionPlan.VERSION,"scope",HeldStockDecisionPlan.SCOPE,
      "status",holdings.isEmpty()?"NO_EQUITY_HOLDINGS":"AWAITING_CURRENT_PLAN","reason",reason,
      "holdings",waiting,"previous_revisions",history,"research_only",true);
  }

  private Saved readLatest(UUID owner){
    var rows=db.queryForList("""
      SELECT id,methodology,owner_inputs,evidence_fingerprint,generated_at,checked_at,plan::text AS plan
      FROM held_stock_decision_revisions WHERE user_id=? ORDER BY id DESC LIMIT 1
      """,owner);
    return rows.isEmpty()?null:saved(rows.getFirst());
  }

  private Saved saved(Map<String,Object> row){
    return new Saved(((Number)row.get("id")).longValue(),(String)row.get("methodology"),
      (String)row.get("owner_inputs"),(String)row.get("evidence_fingerprint"),((Timestamp)row.get("generated_at")).toInstant(),
      ((Timestamp)row.get("checked_at")).toInstant(),decode((String)row.get("plan")));
  }

  private static boolean valid(Saved saved,Inputs input,Instant now){
    return HeldStockDecisionPlan.VERSION.equals(saved.method)&&saved.inputs.equals(input.revision)&&
      !saved.checked.isAfter(now)&&expires(saved,now).isAfter(now)&&sameDay(saved.checked,now)&&saved.plan.isObject();
  }
  private static Instant expires(Saved saved,Instant now){
    Instant midnight=now.atZone(MarketCalendarService.IST).toLocalDate().plusDays(1)
      .atStartOfDay(MarketCalendarService.IST).toInstant();
    Instant expiry=saved.checked.plus(VALIDITY);
    return expiry.isBefore(midnight)?expiry:midnight;
  }
  private static boolean sameDay(Instant left,Instant right){
    return left.atZone(MarketCalendarService.IST).toLocalDate().equals(right.atZone(MarketCalendarService.IST).toLocalDate());
  }
  private static JsonNode material(JsonNode node){
    if(node instanceof ObjectNode object)object.remove(List.of("retrieved_at","reviewed_at"));
    for(JsonNode child:node)material(child);
    return node;
  }
  private static String digest(String value){
    try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));}
    catch(NoSuchAlgorithmException ex){throw new IllegalStateException(ex);}
  }
  private String encode(Object data){
    try{return json.writeValueAsString(data);}
    catch(JsonProcessingException ex){throw new IllegalStateException("Private decision serialization failed");}
  }
  private JsonNode decode(String data){
    try{return json.readTree(data);}
    catch(JsonProcessingException ex){throw new IllegalStateException("Private decision record unavailable");}
  }
}
