package com.trading.market;

import java.math.*;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Local, deterministic holding-level review. Never sends holdings to an AI or provider. */
@Service
public class PortfolioReviewService {
  private final JdbcTemplate jdbc;
  private final com.fasterxml.jackson.databind.ObjectMapper json;
  private final PortfolioThesisService thesis;
  @org.springframework.beans.factory.annotation.Value("${MARKET_DATA_USAGE_RIGHTS_CONFIRMED:false}") boolean marketRights;
  @org.springframework.beans.factory.annotation.Value("${MARKET_DATA_ENTITLEMENT_CONFIRMED:false}") boolean marketEntitlement;
  public PortfolioReviewService(JdbcTemplate jdbc,com.fasterxml.jackson.databind.ObjectMapper json,PortfolioThesisService thesis){
    this.jdbc=jdbc;this.json=json;this.thesis=thesis;
  }

  public Map<String,Object> heldStocks(UUID owner){
    Instant now=Instant.now();
    var holdings=jdbc.queryForList("""
      SELECT p.id,p.symbol AS recorded_symbol,p.quantity,p.average_cost,p.last_price AS recorded_mark,
        p.price_as_of AS recorded_mark_at,i.id AS instrument_id,i.exchange,i.isin,i.symbol,i.security_name,i.tick_size,i.identity_basis,
        q.ltp AS provider_mark,q.quoted_at AS provider_mark_at,q.received_at AS provider_mark_received_at
      FROM personal_holdings p
      """+PortfolioEquityIdentity.JOIN+"""
      LEFT JOIN upstox_market_quotes q ON ? AND q.instrument_key=i.exchange||'_EQ|'||i.isin
        AND q.source_code='UPSTOX' AND q.ltp>0 AND q.quoted_at BETWEEN now()-interval '15 minutes' AND now()
        AND q.received_at BETWEEN q.quoted_at AND now()
        AND EXISTS (SELECT 1 FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
          WHERE e.code=i.exchange AND ms.session_date=(now() AT TIME ZONE 'Asia/Kolkata')::date
            AND ms.session_type='REGULAR' AND ms.is_trading_day AND q.quoted_at>=ms.open_time AND now()<ms.close_time)
      WHERE p.user_id=? AND p.asset_type='EQUITY' AND p.quantity>0 ORDER BY p.id
      """,marketRights&&marketEntitlement,owner);
    var report=new LinkedHashMap<>(HeldStockResearch.assess(holdings,thesis.heldEvidence(holdings),now));
    if(!holdings.isEmpty()){
      var journalHoldings=holdings.stream().map(h->{
        Map<String,Object> row=new LinkedHashMap<>(h);
        row.put("symbol",h.get("recorded_symbol"));row.put("asset_type","EQUITY");
        if(h.get("average_cost") instanceof BigDecimal cost)row.put("invested",((BigDecimal)h.get("quantity")).multiply(cost));
        return row;
      }).toList();
      try{
        var journal=PortfolioJournalLots.collectEquity(jdbc,owner,journalHoldings,now.atZone(MarketCalendarService.IST).toLocalDate());
        report.put("holding_period_evidence",Map.of("status",journal.get("status"),"holdings",journal.get("holdings")));
      }catch(org.springframework.dao.DataAccessException ignored){
        report.put("holding_period_evidence",Map.of("status","JOURNAL_UNAVAILABLE","holdings",List.of()));
      }
    }
    return report;
  }

  private String revision(UUID owner){
    return jdbc.queryForObject("""
      SELECT md5(coalesce(string_agg(id::text||':'||updated_at::text,',' ORDER BY id),''))
      FROM personal_holdings WHERE user_id=?
      """,String.class,owner);
  }

  // Journal records are insert/delete only. Keep this revision separate from
  // the holdings hash used by the existing risk notification pipeline.
  private String journalRevision(UUID owner){
    return jdbc.queryForObject("""
      SELECT md5(coalesce(string_agg(jsonb_build_array(id,transaction_date,transaction_type,
        asset_type,symbol,quantity,unit_price,cash_amount,source_reference)::text,',' ORDER BY id),''))
      FROM (SELECT id,transaction_date,transaction_type,asset_type,symbol,quantity,unit_price,cash_amount,source_reference
        FROM portfolio_transactions WHERE user_id=?
        AND transaction_type IN ('BUY','SELL','DIVIDEND','FEE') ORDER BY id LIMIT 5001) journal
      """,String.class,owner);
  }

  public Map<String,Object> current(UUID owner){
    String revision=revision(owner);
    var cached=jdbc.queryForList("""
      SELECT result::text FROM portfolio_review_snapshots WHERE user_id=?
        AND holdings_revision=? AND generated_at>=now()-interval '5 minutes'
        AND result->>'journal_revision'=? AND result->>'sip_revision'=?
      """,String.class,owner,revision,journalRevision(owner),PortfolioSipComparison.revision(jdbc,owner));
    if(!cached.isEmpty()){
      try{
        Map<String,Object> saved=json.readValue(cached.get(0),new com.fasterxml.jackson.core.type.TypeReference<Map<String,Object>>(){});
        if("PORTFOLIO-INTEGRATED-1".equals(saved.get("allocation_review_version")))
          return PortfolioInvestmentAnalyst.attach(saved,json,LocalDate.now(MarketCalendarService.IST));
      }
      catch(com.fasterxml.jackson.core.JsonProcessingException ignored){/* Rebuild corrupted cache. */}
    }
    return refresh(owner);
  }

  public Map<String,Object> refresh(UUID owner){
    String revision=revision(owner);
    String journalRevision=journalRevision(owner);
    String sipRevision=PortfolioSipComparison.revision(jdbc,owner);
    Instant now=Instant.now();
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    // Read only this owner's holdings; market history is shared public evidence.
    // Ambiguous symbol matches are rejected unless all listings share an ISIN.
    var rows=jdbc.queryForList("""
      SELECT p.id,p.symbol,p.asset_type,p.quantity,p.last_price,p.quantity*p.average_cost AS invested,
        p.quantity*p.last_price AS market_value,p.price_as_of,
        (p.last_price IS NOT NULL AND p.last_price>=0 AND p.price_as_of IS NOT NULL
          AND p.price_as_of<=now()
          AND (now() AT TIME ZONE 'Asia/Kolkata')::date-(p.price_as_of AT TIME ZONE 'Asia/Kolkata')::date
            <= CASE WHEN p.asset_type='MUTUAL_FUND' THEN 7 ELSE 5 END) AS recorded_valuation_recent,
        i.exchange,i.id AS instrument_id,i.isin,s.scheme_code AS exact_scheme_code,s.category AS scheme_category,
        security.positive_security_observations,
        CASE WHEN p.asset_type='EQUITY' THEN eq.n ELSE mf.n END AS history_count,
        CASE WHEN p.asset_type='EQUITY' THEN eq.latest_date ELSE mf.latest_date END AS evidence_date,
        CASE WHEN p.asset_type='EQUITY' THEN eq.latest ELSE mf.latest END AS latest,
        CASE WHEN p.asset_type='EQUITY' THEN eq.prior ELSE mf.prior END AS prior,
        CASE WHEN p.asset_type='EQUITY' THEN eq.peak ELSE mf.peak END AS peak,
        eq.average AS average_close,eq.distinct_dates,eq.adjustments,eq.raw_count,
        mf.distinct_sources,mf.latest_source,mf.max_gap_days
      FROM personal_holdings p
      LEFT JOIN mutual_fund_schemes s ON p.asset_type='MUTUAL_FUND' AND p.symbol=s.scheme_code::text
      LEFT JOIN LATERAL (
        SELECT candidate.id,candidate.exchange,candidate.isin FROM (
          SELECT x.id,e.code AS exchange,x.isin,
                 count(*) OVER() AS matches,count(x.isin) OVER() AS known_isins,
                 min(x.isin) OVER() AS min_isin,max(x.isin) OVER() AS max_isin
          FROM instruments x JOIN exchanges e ON e.id=x.exchange_id
          WHERE p.asset_type='EQUITY' AND upper(x.symbol)=upper(p.symbol)
            AND x.active AND x.listing_status='ACTIVE' AND x.series='EQ'
            AND x.instrument_type IN ('EQ','EQUITY','STOCK') AND e.code IN ('NSE','BSE')
        ) candidate
        WHERE matches=1 OR (matches=known_isins AND min_isin=max_isin)
        ORDER BY CASE WHEN candidate.exchange='NSE' THEN 0 ELSE 1 END,candidate.id LIMIT 1
      ) i ON true
      LEFT JOIN LATERAL (
        SELECT string_agg(DISTINCT evidence,'; ' ORDER BY evidence) AS positive_security_observations
        FROM (
          SELECT d.exchange||' '||d.security_state||' (observed '||
            ((d.security_evidence_at AT TIME ZONE 'Asia/Kolkata')::date)::text||')' AS evidence
          FROM discovery_security_context d
          WHERE p.asset_type='EQUITY' AND d.isin=i.isin
            AND i.isin ~ '^INE[A-Z0-9]{8}[0-9]$'
            AND d.exchange IN ('NSE','BSE')
            AND d.security_state IN ('SUSPENDED_REPORTED','PCA','SME','RELIST','IPO')
            AND d.security_evidence_at<=now()
        ) observed
      ) security ON true
      LEFT JOIN LATERAL (
        SELECT count(*) n,count(DISTINCT trade_date) distinct_dates,
          count(DISTINCT adjustment_status) adjustments,
          count(*) FILTER(WHERE adjustment_status='RAW_UNADJUSTED') raw_count,
          max(trade_date) latest_date,max(close) FILTER(WHERE rn=1) latest,
          max(close) FILTER(WHERE rn=21) prior,max(close) peak,avg(close) average
        FROM (
          SELECT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date AS trade_date,c.close,c.adjustment_status,
            row_number() OVER(ORDER BY c.candle_time DESC) rn
          FROM market_candles c
          WHERE c.instrument_id=i.id AND c.timeframe='1d' AND c.is_complete
            AND c.quality_status IN ('VALIDATED_MANUAL','PROVIDER_VALIDATED')
            AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date < ?::date
          ORDER BY c.candle_time DESC LIMIT 50
        ) history
      ) eq ON true
      LEFT JOIN LATERAL (
        SELECT count(*) n,count(DISTINCT source_code) distinct_sources,
          max(nav_date) latest_date,max(nav) FILTER(WHERE rn=1) latest,
          max(source_code) FILTER(WHERE rn=1) latest_source,
          max(nav_date-prior_date) FILTER(WHERE rn<50) max_gap_days,
          max(nav) FILTER(WHERE rn=21) prior,max(nav) peak
        FROM (
          SELECT n.nav_date,n.nav,n.source_code,row_number() OVER(ORDER BY n.nav_date DESC) rn,
            lead(n.nav_date) OVER(ORDER BY n.nav_date DESC) prior_date
          FROM mutual_fund_nav n
          WHERE n.scheme_code=s.scheme_code AND n.nav>0
            AND n.source_code IN ('AMFI','MFAPI')
            AND n.nav_date<=(SELECT max(a.nav_date) FROM mutual_fund_nav a
              WHERE a.scheme_code=s.scheme_code AND a.source_code='AMFI'
                AND a.nav>0 AND a.nav_date<=?::date)
          ORDER BY n.nav_date DESC LIMIT 50
        ) history
      ) mf ON true
      WHERE p.user_id=? ORDER BY p.id
      """,today,today,owner);
    Map<String,Object> relative=Map.of();
    try{relative=PortfolioHoldingRelativeStrength.collect(jdbc,rows,today);}
    catch(org.springframework.dao.DataAccessException|IllegalArgumentException ex){/* Optional local evidence. */}
    List<Map<String,Object>> enrichedRows=new ArrayList<>();
    for(var row:rows){
      var copy=new LinkedHashMap<>(row);
      if("EQUITY".equals(row.get("asset_type"))){
        String key=row.get("exchange")+":"+row.get("isin")+":"+row.get("instrument_id");
        copy.put("holding_relative_strength",relative.get(key));
      }
      enrichedRows.add(copy);
    }
    Map<String,Object> report=assess(enrichedRows,today,now);
    report.put("journal_revision",journalRevision);
    try{report.put("journal_lot_reconciliation",PortfolioJournalLots.collect(jdbc,owner,rows,today));}
    catch(org.springframework.dao.DataAccessException ex){
      report.put("journal_lot_reconciliation",Map.of("status","UNAVAILABLE_LOCAL_JOURNAL","holdings",List.of(),
        "reconciled_count",0,"notice","Local transaction journal could not be read. No tax-lot estimate."));
    }
    try{report.put("benchmark_risk_estimate",PortfolioBenchmarkEvidence.assessOwner(jdbc,owner,today));}
    catch(org.springframework.dao.DataAccessException ex){
      report.put("benchmark_risk_estimate",Map.of("status","UNAVAILABLE_LOCAL_EVIDENCE","attentionStatus","INSUFFICIENT_EVIDENCE"));
    }
    try{report.put("equity_correlation",PortfolioEquityCorrelation.collect(jdbc,rows,today));}
    catch(org.springframework.dao.DataAccessException ignored){report.put("equity_correlation",Map.of("status","UNAVAILABLE","notice","Local adjusted history could not be read."));}
    // Enrichment reads existing caches only. The scheduled review now produces
    // the same detailed digest that the authenticated dashboard consumes.
    var prior=json.createObjectNode();
    var priorRows=jdbc.queryForList("SELECT result::text FROM portfolio_review_snapshots WHERE user_id=?",String.class,owner);
    com.fasterxml.jackson.databind.JsonNode previous=prior;
    if(!priorRows.isEmpty())try{
      previous=json.readTree(priorRows.getFirst());
      if(previous==null)previous=prior;
    }catch(com.fasterxml.jackson.core.JsonProcessingException ignored){/* Invalid cache has no baseline. */}
    report=PortfolioThesisChanges.attach(thesis.enrich(report),previous,json,now);
    report=PortfolioFundThesisChanges.attach(report,previous,json,now);
    report=FundEvents.attach(report,previous,json,now,thesis::ownerFundEvents);
    report=PortfolioOwnershipChanges.attach(report,previous,json,now);
    report=PortfolioReassessment.finalizeReview(report,json,today);
    report.put("portfolio_level_risk",PortfolioLevelRisk.assess(report,json,today));
    report=PortfolioInvestmentAnalyst.attach(report,json,today);
    report.put("sale_research",PortfolioSaleResearch.assess(rows,report,json,today));
    report.put("fund_exit_load_research",PortfolioFundExitLoad.assess(report,json,now));
    report.put("rebalancing_funding",PortfolioRebalancingFunding.assess(report));
    report.put("sip_comparison",PortfolioSipComparison.collect(jdbc,owner,today,report,json));
    report=FundMoves.attach(report,previous,json,now);
    report.put("manual_choices",PortfolioManualChoices.assess(report));
    report.put("sip_revision",sipRevision);
    report.put("allocation_review_version","PORTFOLIO-INTEGRATED-1");
    report.put("thesis_monitor_version","ANNUAL_DIRECTION_V1");
    try{
      jdbc.update("""
        INSERT INTO portfolio_review_snapshots(user_id,holdings_revision,generated_at,result)
        VALUES (?,?,?,?::jsonb) ON CONFLICT(user_id) DO UPDATE SET
        holdings_revision=EXCLUDED.holdings_revision,generated_at=EXCLUDED.generated_at,result=EXCLUDED.result
        WHERE portfolio_review_snapshots.generated_at<=EXCLUDED.generated_at
        """,owner,revision,java.sql.Timestamp.from(now),json.writeValueAsString(report));
    }catch(com.fasterxml.jackson.core.JsonProcessingException ex){
      throw new IllegalStateException("Portfolio review serialization failed",ex);
    }
    return report;
  }

  public void refreshDue(){
    // At most five owners per pass; no cross-user data is returned by the API.
    for(UUID owner:jdbc.queryForList("""
      SELECT u.id FROM atlas_users u LEFT JOIN portfolio_review_snapshots s ON s.user_id=u.id
      WHERE (EXISTS(SELECT 1 FROM personal_holdings h WHERE h.user_id=u.id)
        OR EXISTS(SELECT 1 FROM mutual_fund_sip_plans p WHERE p.user_id=u.id AND p.active))
        AND (s.generated_at IS NULL OR s.generated_at<now()-interval '5 minutes')
      ORDER BY s.generated_at ASC NULLS FIRST,u.id LIMIT 5
      """,UUID.class)){
      try{refresh(owner);}catch(org.springframework.dao.DataAccessException|IllegalStateException ex){
        // Isolate failed owners; next pass retries. Never log holdings or credentials.
      }
    }
  }

  static Map<String,Object> assess(List<Map<String,Object>> rows,LocalDate today,Instant now){
    BigDecimal total=rows.stream().map(r->decimal(r,"market_value")).filter(Objects::nonNull)
      .reduce(BigDecimal.ZERO,BigDecimal::add);
    List<Map<String,Object>> assessments=new ArrayList<>();
    int attention=0,gaps=0;
    for(var r:rows){
      boolean equity="EQUITY".equals(r.get("asset_type"));
      List<String> findings=new ArrayList<>(),missing=new ArrayList<>();
      BigDecimal value=decimal(r,"market_value"),cost=decimal(r,"invested");
      Double weight=percentage(value,total),returnPct=cost!=null&&value!=null?percentage(value.subtract(cost),cost):null;
      if(value==null)missing.add("No recorded valuation.");
      else {
        missing.add("Recorded valuation is not independently verified as a live price.");
        if(weight!=null&&weight>25)findings.add("Position exceeds 25% of recorded priced holdings; review concentration.");
        if(returnPct!=null&&returnPct<=-10)findings.add("Recorded value is at least 10% below cost; reassess the investment thesis rather than assume recovery.");
      }
      long count=number(r,"history_count");
      LocalDate observed=date(r.get("evidence_date"));
      long age=observed==null?Long.MAX_VALUE:java.time.temporal.ChronoUnit.DAYS.between(observed,today);
      long maximumAge=equity?5:7;
      boolean valid=count>=21&&age>=0&&age<=maximumAge;
      if(equity){
        if(r.get("instrument_id")==null){missing.add("Stock mapping missing or ambiguous.");valid=false;}
        if(number(r,"distinct_dates")!=count||number(r,"adjustments")!=1){missing.add("Daily history has duplicate dates or mixed adjustment status.");valid=false;}
        if(number(r,"raw_count")>0)missing.add("Raw prices may be distorted by corporate actions.");
        if(r.get("positive_security_observations") instanceof String positive&&!positive.isBlank()){
          findings.add("Reported listing cautions for this company: "+positive+
            ". Verify the relevant exchange; retained suspension evidence may be old and another venue is not automatically restricted.");
        }
        missing.add("Complete current NSE/BSE restriction clearance is not established by available listing classifications.");
        missing.add("Current fundamentals, valuation, institutional activity and news have not been verified in this review.");
      }else{
        if(r.get("exact_scheme_code")==null){missing.add("Exact AMFI scheme mapping is missing.");valid=false;}
        if(!"AMFI".equals(r.get("latest_source"))){missing.add("Current official AMFI NAV anchor is missing.");valid=false;}
        if(number(r,"distinct_sources")<1||number(r,"distinct_sources")>2
            ||!(r.get("max_gap_days") instanceof Number gap)||gap.longValue()>14||gap.longValue()<1){
          missing.add("NAV history has missing or unsupported observations.");valid=false;
        }
        if(number(r,"distinct_sources")==2)missing.add("Earlier NAV history includes MFAPI observations; historical changes are descriptive, not independently verified.");
        missing.add("Fund holdings, benchmark, fees and official risk classification have not been verified in this review.");
      }
      if(count<21)missing.add("At least 21 dated observations are needed for historical change.");
      if(age<0||age>maximumAge)missing.add("Historical observations are missing, stale or future-dated.");
      BigDecimal latest=decimal(r,"latest"),prior=decimal(r,"prior"),peak=decimal(r,"peak");
      Double momentum=valid&&latest!=null&&prior!=null?percentage(latest.subtract(prior),prior):null;
      Double drawdown=valid&&latest!=null&&peak!=null?percentage(latest.subtract(peak),peak):null;
      if(momentum!=null&&momentum<=-5)findings.add("Latest observed value fell at least 5% over 20 observations.");
      if(drawdown!=null&&drawdown<=-10)findings.add("Latest observed value is at least 10% below its recent observed peak.");
      BigDecimal avg=decimal(r,"average_close");
      if(equity&&valid&&count>=50&&latest!=null&&avg!=null&&latest.compareTo(avg)<0)
        findings.add("Latest daily close is below its 50-observation average.");
      String status=!findings.isEmpty()?"REVIEW_REQUIRED":valid?"MONITOR":"EVIDENCE_GAP";
      if(!findings.isEmpty())attention++;
      if(!valid||value==null)gaps++;
      Map<String,Object> item=new LinkedHashMap<>();
      item.put("id",r.get("id"));item.put("symbol",r.get("symbol"));item.put("asset_type",r.get("asset_type"));
      item.put("exchange",r.get("exchange"));item.put("isin",r.get("isin"));item.put("status",status);item.put("weight_percent",weight);
      item.put("recorded_valuation_recent",Boolean.TRUE.equals(r.get("recorded_valuation_recent")));
      item.put("recorded_market_value",value);item.put("exact_scheme_code",r.get("exact_scheme_code"));item.put("scheme_category",r.get("scheme_category"));item.put("recorded_return_percent",returnPct);item.put("evidence_date",observed==null?null:observed.toString());
      if(equity&&r.get("holding_relative_strength")!=null)item.put("holding_relative_strength",r.get("holding_relative_strength"));
      item.put("history_count",count);
      if(!equity)item.put("fund_recent_history_status",valid?(number(r,"distinct_sources")==2?"AMFI_ANCHORED_MIXED_SOURCE":"AMFI_ANCHORED"):"INSUFFICIENT_EVIDENCE");
      item.put("change_20_observations_percent",momentum);
      item.put("recent_peak_change_percent",drawdown);item.put("findings",findings);item.put("missing_evidence",missing);
      assessments.add(item);
    }
    assessments.sort(Comparator.comparingInt(r->"REVIEW_REQUIRED".equals(r.get("status"))?0:"EVIDENCE_GAP".equals(r.get("status"))?1:2));
    Map<String,Object> out=new LinkedHashMap<>();
    out.put("generated_at",now.toString());out.put("holding_count",rows.size());
    out.put("attention_count",attention);out.put("data_gap_count",gaps);out.put("holdings",assessments);
    out.put("methodology","PORTFOLIO_REVIEW_V1");out.put("notice","Local recorded valuations and dated historical observations only. No buy/sell verdict, live price assurance, or complete investment thesis.");
    return out;
  }

  private static BigDecimal decimal(Map<String,Object> row,String key){
    Object value=row.get(key);return value instanceof BigDecimal d?d:null;
  }
  private static long number(Map<String,Object> row,String key){
    return row.get(key) instanceof Number n?n.longValue():0;
  }
  private static LocalDate date(Object value){
    return value instanceof java.sql.Date d?d.toLocalDate():value instanceof LocalDate d?d:null;
  }
  private static Double percentage(BigDecimal numerator,BigDecimal denominator){
    if(numerator==null||denominator==null||denominator.signum()<=0)return null;
    return numerator.multiply(BigDecimal.valueOf(100)).divide(denominator,2,RoundingMode.HALF_UP).doubleValue();
  }
}
