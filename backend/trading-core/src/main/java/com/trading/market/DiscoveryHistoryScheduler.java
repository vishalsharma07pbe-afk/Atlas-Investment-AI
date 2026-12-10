package com.trading.market;

import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

/** Bounded, permission-gated backfill for the shared local research universe.
 * Uses the already configured operator market-data token, never an arbitrary
 * user's vault credential. Existing portfolio refresh remains independent.
 */
@Service
public class DiscoveryHistoryScheduler {
  // Acquisition target, not a qualification rule: 252 daily return intervals need
  // 253 closes. A 15-month window leaves room for exchange holidays and gaps.
  // Keep existing per-pass request budgets and raw/adjusted separation.
  static final int REQUIRED_DAILY_CANDLES=253;
  static final int BACKFILL_MONTHS=15;
  private final JdbcTemplate jdbc;
  private final UpstoxFeedService stocks;
  private final MarketCalendarService calendar;
  @Value("${ATLAS_DISCOVERY_HISTORY_ENABLED:false}") boolean enabled;
  @Value("${MARKET_DATA_USAGE_RIGHTS_CONFIRMED:false}") boolean usageRights;
  @Value("${MARKET_DATA_ENTITLEMENT_CONFIRMED:false}") boolean entitlement;
  @Value("${UPSTOX_ACCESS_TOKEN:}") String accessToken="";
  @Value("${ATLAS_DISCOVERY_QUOTE_SCREEN_ENABLED:false}") boolean quoteScreenEnabled;
  @Value("${atlas.discovery.history.request-gap-ms:1000}") long requestGapMs;
  @Value("${ATLAS_DISCOVERY_HISTORY_BATCHES_PER_CYCLE:2}") int batchesPerCycle=2;
  int recoveryBatches(){return Math.max(1,Math.min(4,batchesPerCycle));}
  public DiscoveryHistoryScheduler(JdbcTemplate jdbc,UpstoxFeedService stocks,MarketCalendarService calendar){
    this.jdbc=jdbc;this.stocks=stocks;this.calendar=calendar;
  }

  @Scheduled(initialDelayString="${atlas.discovery.history.initial-ms:60000}",
             fixedDelayString="${atlas.discovery.history.poll-ms:120000}")
  public void scheduled(){
    if(!enabled||!usageRights||!entitlement||accessToken.isBlank())return;
    LocalDate today=LocalDate.now(MarketCalendarService.IST);
    // Up to ten requests per venue; adaptive allocation reserves six maintenance
    // and four expansion slots when both pools are due, and borrows unused slots.
    // Oldest eligible work in each pool is protected in quote-screen mode.
    // Sequential, paced REST calls; shared operator cooldown remains authoritative.
    // Optional higher throughput uses additional existing fair ten-slot
    // batches, never unpaced parallel provider requests or a different token.
    Map<String,LocalDate> targets=new LinkedHashMap<>();
    for(String exchange:List.of("NSE","BSE")){
      LocalDate end=verifiedPriorSession(exchange,today);
      if(end!=null)targets.put(exchange,end);
    }
    for(int pass=0;pass<recoveryBatches();pass++){
      for(var target:targets.entrySet()){
        if(Thread.currentThread().isInterrupted()||OperatorFeedCooldown.blocked(jdbc))return;
        if(!today.equals(LocalDate.now(MarketCalendarService.IST)))return;
        refreshExchange(target.getKey(),target.getValue());
      }
    }
  }

  // Match the research calendar policy: a newer unknown or special date
  // must not be silently skipped to an older regular session.
  // Keep the prior-day-only policy until same-day publication is validated.
  LocalDate verifiedPriorSession(String exchange,LocalDate today){
    return verifiedPriorSession(calendar,exchange,today);
  }
  static LocalDate verifiedPriorSession(MarketCalendarService calendar,String exchange,LocalDate today){
    for(int i=1;i<=7;i++){
      LocalDate day=today.minusDays(i);
      String phase=(String)calendar.sessionContext(exchange,day.atTime(12,0).atZone(MarketCalendarService.IST).toInstant()).get("phase");
      if("CLOSED".equals(phase))continue;
      if("MARKET_HOURS".equals(phase)||"POST_MARKET".equals(phase)||"PRE_MARKET".equals(phase)||"BEFORE_PRE_MARKET".equals(phase))return day;
      return null;
    }
    return null;
  }

  // The existing lease remains authoritative for legacy rows. New claims have a
  // shorter bounded lease and a fencing token so a late worker cannot overwrite
  // a reclaimed attempt. Expiry permits retry, not exactly-once provider I/O.
  int claimAttempt(long id,LocalDate end,UUID claim){
    return claimAttempt(jdbc,id,end,claim);
  }
  static int claimAttempt(JdbcTemplate jdbc,long id,LocalDate end,UUID claim){
    return jdbc.update("""
      INSERT INTO discovery_history_attempts(instrument_id,attempted_at,next_attempt_at,status,target_session,claim_token)
      VALUES (?,now(),now()+interval '30 minutes','RUNNING',?,?)
      ON CONFLICT(instrument_id) DO UPDATE SET attempted_at=now(),
        next_attempt_at=now()+interval '30 minutes',status='RUNNING',
        target_session=EXCLUDED.target_session,claim_token=EXCLUDED.claim_token,rows_written=0,adjusted_failure_code=NULL
      WHERE (discovery_history_attempts.target_session IS NULL
          OR discovery_history_attempts.target_session<=EXCLUDED.target_session)
        AND (discovery_history_attempts.next_attempt_at<=now()
          OR (discovery_history_attempts.status='SUCCESS' AND
            (discovery_history_attempts.target_session IS NULL
              OR discovery_history_attempts.target_session<EXCLUDED.target_session))
          OR (discovery_history_attempts.status='FAILED'
            AND discovery_history_attempts.target_session<EXCLUDED.target_session
            AND discovery_history_attempts.adjusted_failure_code IN ('RAW_MISSING_TARGET_SESSION','MISSING_TARGET_SESSION')))
      """,id,end,claim);
  }

  boolean targetPresent(long id,LocalDate end){
    return Boolean.TRUE.equals(jdbc.queryForObject("""
      SELECT EXISTS(SELECT 1 FROM market_candles
        WHERE instrument_id=? AND timeframe='1d' AND is_complete
          AND quality_status IN ('VALIDATED_MANUAL','PROVIDER_VALIDATED')
          AND candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
          AND candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata')
      """,Boolean.class,id,end,end));
  }

  int finishAttempt(long id,UUID claim,boolean complete,int written,int retryMinutes){
    return finishAttempt(jdbc,id,claim,complete,written,retryMinutes);
  }
  static int finishAttempt(JdbcTemplate jdbc,long id,UUID claim,boolean complete,int written,int retryMinutes){
    return jdbc.update("""
      UPDATE discovery_history_attempts SET status=?,rows_written=?,
        next_attempt_at=now()+(? * interval '1 minute')
      WHERE instrument_id=? AND status='RUNNING' AND claim_token=?
      """,complete?"SUCCESS":"FAILED",Math.max(0,written),retryMinutes,id,claim);
  }

  private static LocalDate localDate(Object raw){
    return raw instanceof java.sql.Date d?d.toLocalDate():raw instanceof LocalDate d?d:null;
  }

  boolean adjustedEnabled(String exchange){return stocks.adjustedDiscoveryEnabled(exchange);}

  void refreshExchange(String exchange,LocalDate end){
    if(!Set.of("NSE","BSE").contains(exchange))throw new IllegalArgumentException("exchange");
    if(OperatorFeedCooldown.blocked(jdbc))return;
    if(stocks.adjustedDiscoveryEnabled(exchange)){refreshAdjustedExchange(exchange,end);return;}
    // Keep only active cash equities with explicit mappings. Skip adjusted
    // series rather than create a mixed adjustment history. Reuse each
    // instrument's validated dates for the interior-gap comparison.
    var rows=jdbc.queryForList("""
      WITH expected AS MATERIALIZED (
        SELECT s.exchange_id,s.session_date
        FROM market_sessions s JOIN exchanges ex ON ex.id=s.exchange_id
        WHERE ex.code=? AND s.session_date BETWEEN ? AND ?
          AND s.session_type='REGULAR' AND s.is_trading_day
          AND extract(isodow FROM s.session_date) BETWEEN 1 AND 5
          AND s.open_time IS NOT NULL AND s.close_time IS NOT NULL AND s.open_time<s.close_time
          AND (s.open_time AT TIME ZONE 'Asia/Kolkata')::date=s.session_date
          AND (s.close_time AT TIME ZONE 'Asia/Kolkata')::date=s.session_date
          AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=ex.code AND h.holiday_date=s.session_date)
          AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=s.exchange_id
            AND x.session_date=s.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
      ), mapped AS MATERIALIZED (
        SELECT instrument_id,exchange,isin,instrument_key FROM discovery_quote_universe
      ), security AS MATERIALIZED (
        SELECT instrument_id,instrument_key,isin,security_state FROM discovery_security_context
      ), priorities AS MATERIALIZED (
        SELECT instrument_id,instrument_key,isin,priority FROM discovery_candidate_queue
      ), candidates AS (
      SELECT i.id,m.instrument_key,h.candle_count,h.latest_date,g.first_missing_date,a.attempted_at,
        coalesce(candidate.priority,0) AS quote_priority,
        CASE WHEN h.candle_count>=25 AND h.latest_date<? THEN 0 ELSE 1 END AS workload
      FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
      JOIN mapped m ON m.instrument_id=i.id AND m.exchange=e.code AND m.isin=i.isin
      LEFT JOIN discovery_history_attempts a ON a.instrument_id=i.id
      LEFT JOIN security quality ON quality.instrument_id=i.id AND quality.instrument_key=m.instrument_key AND quality.isin=i.isin
      LEFT JOIN priorities candidate ON candidate.instrument_id=i.id AND candidate.instrument_key=m.instrument_key AND candidate.isin=i.isin
      CROSS JOIN LATERAL (
        SELECT count(DISTINCT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date)
                 FILTER (WHERE c.candle_time >= ?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
                   AND c.candle_time < (?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata') candle_count,
               max((c.candle_time AT TIME ZONE 'Asia/Kolkata')::date)
                 FILTER (WHERE c.candle_time < (?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata') latest_date,
               min((c.candle_time AT TIME ZONE 'Asia/Kolkata')::date) first_date,
               array_agg(DISTINCT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date) observed_dates,
               bool_or(c.adjustment_status='ADJUSTED') has_adjusted
        FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d'
          AND c.is_complete AND c.quality_status IN ('VALIDATED_MANUAL','PROVIDER_VALIDATED')
      ) h
      LEFT JOIN LATERAL (
        SELECT min(s.session_date) first_missing_date
        FROM expected s WHERE s.exchange_id=i.exchange_id AND s.session_date>=h.first_date
          AND (i.listed_on IS NULL OR s.session_date>=i.listed_on)
          AND (i.delisted_on IS NULL OR s.session_date<i.delisted_on)
          AND NOT (s.session_date=ANY(h.observed_dates))
      ) g ON true
      WHERE e.code=? AND i.active AND i.listing_status='ACTIVE' AND i.series='EQ'
        AND i.instrument_type IN ('EQ','EQUITY','STOCK')
        AND coalesce(quality.security_state,'UNKNOWN')<>'SUSPENDED_REPORTED'
        AND NOT coalesce(h.has_adjusted,false)
        AND ((h.candle_count<? AND (i.listed_on IS NULL OR h.candle_count<(
              SELECT count(*) FROM expected s WHERE s.exchange_id=i.exchange_id
                AND s.session_date>=i.listed_on AND (i.delisted_on IS NULL OR s.session_date<i.delisted_on))))
            OR h.latest_date IS NULL OR h.latest_date<? OR g.first_missing_date IS NOT NULL)
        AND (a.next_attempt_at IS NULL OR a.next_attempt_at<=now()
          OR (a.status='SUCCESS' AND (a.target_session IS NULL OR a.target_session<?)
            AND (h.latest_date IS NULL OR h.latest_date<?))
          OR (a.status='FAILED' AND a.target_session<(SELECT max(session_date) FROM expected)
            AND a.adjusted_failure_code='RAW_MISSING_TARGET_SESSION'))
      ), oldest AS (
        SELECT *,row_number() OVER (PARTITION BY workload ORDER BY attempted_at ASC NULLS FIRST,candle_count DESC,id) AS oldest_position
        FROM candidates
      ), ranked AS (
        SELECT *,row_number() OVER (PARTITION BY workload ORDER BY
          CASE WHEN oldest_position=1 THEN 10 ELSE quote_priority END DESC,attempted_at ASC NULLS FIRST,
          candle_count DESC,id) AS position
        FROM oldest
      )
      SELECT id,instrument_key,candle_count,latest_date,first_missing_date FROM ranked
      """.replace("CASE WHEN oldest_position=1 THEN 10 ELSE quote_priority END DESC,",quoteScreenEnabled?"CASE WHEN oldest_position=1 THEN 10 ELSE quote_priority END DESC,":"")+(quoteScreenEnabled?"""
      ORDER BY CASE WHEN workload=1 AND position=1 THEN 0
                    WHEN workload=0 AND position<=6 THEN 1
                    WHEN workload=1 AND position<=4 THEN 2 ELSE 3 END,
        workload,position LIMIT 10
      """:"""
      ORDER BY CASE WHEN workload=0 AND position<=8 THEN 0
                    WHEN workload=1 AND position<=2 THEN 1 ELSE 2 END,
        workload,position LIMIT 10
      """),exchange,end.minusMonths(BACKFILL_MONTHS),end,end,end.minusMonths(BACKFILL_MONTHS),end,end,exchange,REQUIRED_DAILY_CANDLES,end,end,end);
    for(var row:rows){
      if(Thread.currentThread().isInterrupted()||OperatorFeedCooldown.blocked(jdbc))return;
      long id=((Number)row.get("id")).longValue();
      long count=((Number)row.get("candle_count")).longValue();
      LocalDate latest=localDate(row.get("latest_date"));
      LocalDate missing=localDate(row.get("first_missing_date"));
      // Claim before network I/O; a restart or duplicate invocation cannot
      // repeatedly fetch the same instrument in a tight loop.
      UUID claim=UUID.randomUUID();
      int claimed=claimAttempt(id,end,claim);
      if(claimed==0)continue;
      try{
        // Pace even incremental requests; cancellation must not launch another provider call.
        if(requestGapMs>0)Thread.sleep(Math.max(1000,requestGapMs));
        if(Thread.currentThread().isInterrupted())throw new InterruptedException("history refresh cancelled");
        if(OperatorFeedCooldown.blocked(jdbc)){
          finishAttempt(id,claim,false,0,15);
          return;
        }
        LocalDate floor=end.minusMonths(BACKFILL_MONTHS);
        // Recover current observations first for established stale histories.
        // A later pass repairs depth and interior gaps, retaining the expansion budget.
        boolean catchUp=count>=25 && latest!=null && !latest.isBefore(floor) && latest.isBefore(end);
        LocalDate from=catchUp?latest.plusDays(1):floor;
        if(!catchUp && count>=REQUIRED_DAILY_CANDLES && latest!=null && !latest.isBefore(floor)){
          from=latest.plusDays(1);
          if(missing!=null&&!missing.isBefore(floor)&&!missing.isAfter(end)&&missing.isBefore(from))from=missing;
          if(from.isAfter(end))from=floor;
        }
        int written=stocks.discoveryClaimedRawWindow(accessToken,(String)row.get("instrument_key"),exchange,id,claim,from,end);
        boolean complete=written>0 && targetPresent(id,end);
        // Positive row count alone does not establish completion of the target session.
        if(complete){
          // Incremental recovery is not a full depth repair; retain a paced expansion opportunity.
          int retry=catchUp && (count<REQUIRED_DAILY_CANDLES || missing!=null)?30:720;
          finishAttempt(id,claim,true,written,retry);
          OperatorFeedCooldown.recovered(jdbc);
        }else finishAdjustedAttempt(id,claim,false,written,360,
            written>0?"RAW_MISSING_TARGET_SESSION":"RAW_NO_VALID_ROWS");
      }catch(InterruptedException ex){
        Thread.currentThread().interrupt();
        finishAttempt(id,claim,false,0,15);
        return;
      }catch(Exception ex){
        // Never store provider response bodies, URLs or credentials.
        finishAdjustedAttempt(id,claim,false,0,360,rawFailureCode(ex));
        if(OperatorFeedCooldown.record(jdbc,ex))return;
      }
    }
  }
  int claimAdjustedAttempt(long id,LocalDate end,UUID claim,LocalDate floor){
    // A successful raw capture must not delay the first adjusted migration.
    // FAILED and RUNNING rows retain the existing retry and fencing policy.
    return jdbc.update("""
      INSERT INTO discovery_history_attempts(instrument_id,attempted_at,next_attempt_at,status,target_session,claim_token)
      VALUES (?,now(),now()+interval '30 minutes','RUNNING',?,?)
      ON CONFLICT(instrument_id) DO UPDATE SET attempted_at=now(),next_attempt_at=now()+interval '30 minutes',
        status='RUNNING',target_session=EXCLUDED.target_session,claim_token=EXCLUDED.claim_token,rows_written=0,adjusted_failure_code=NULL
      WHERE (discovery_history_attempts.target_session IS NULL OR discovery_history_attempts.target_session<=EXCLUDED.target_session)
        AND (discovery_history_attempts.next_attempt_at<=now() OR (discovery_history_attempts.status='SUCCESS'
          AND (discovery_history_attempts.target_session IS NULL OR discovery_history_attempts.target_session<EXCLUDED.target_session
            OR EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=EXCLUDED.instrument_id AND c.timeframe='1d'
              AND c.adjustment_status='RAW_UNADJUSTED' AND c.quality_status='PROVIDER_VALIDATED'
              AND c.candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
              AND c.candle_time<(EXCLUDED.target_session+1)::timestamp AT TIME ZONE 'Asia/Kolkata')))
          OR (discovery_history_attempts.status='FAILED'
            AND discovery_history_attempts.target_session<EXCLUDED.target_session
            AND discovery_history_attempts.adjusted_failure_code='MISSING_TARGET_SESSION'))
      """,id,end,claim,floor);
  }

  private static final Set<String> ADJUSTED_FAILURE_CODES=Set.of(
    "INVALID_PRICE_WINDOW","INVALID_PRICE_BAR","INVALID_PRICE_DATE","INVALID_PRICE_OHLC",
    "INVALID_PRICE_OHLCV","DUPLICATE_PRICE_DATE","MISSING_TARGET_SESSION",
    "ADJUSTED_WINDOW_NOT_AUTHORIZED","ADJUSTED_WINDOW_CLAIM_LOST",
    "ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE","ADJUSTED_WINDOW_WRITE_CONFLICT");
  // The legacy diagnostic column is shared by raw and adjusted claims.
  // Prefix raw reasons so the public health projection never conflates them.
  static String rawFailureCode(Exception error){
    var provider=OperatorFeedCooldown.classify(error);
    if(provider!=null)return "RAW_"+provider.code();
    if(error instanceof FeedHttp.ProviderHttpException)return "RAW_PROVIDER_HTTP_FAILED";
    if(error instanceof org.springframework.dao.DataAccessException)return "RAW_DATABASE_FAILURE";
    if("Provider returned no valid candles".equals(error.getMessage()))return "RAW_NO_VALID_ROWS";
    if("Exact equity registry mapping required".equals(error.getMessage()))return "RAW_IDENTITY_UNAVAILABLE";
    if("Invalid candle response".equals(error.getMessage()))return "RAW_INVALID_RESPONSE";
    if(Set.of("INVALID_PRICE_WINDOW","INVALID_PRICE_BAR","INVALID_PRICE_DATE","INVALID_PRICE_OHLC","INVALID_PRICE_OHLCV","DUPLICATE_PRICE_DATE").contains(java.util.Objects.toString(error.getMessage(),"")))return "RAW_INVALID_RESPONSE";
    if("RAW_WINDOW_CLAIM_LOST".equals(error.getMessage()))return "RAW_WINDOW_CLAIM_LOST";
    if("RAW_WINDOW_PROTECTED_OR_CONFLICTING".equals(error.getMessage()))return "RAW_WINDOW_PROTECTED_OR_CONFLICTING";
    if("RAW_WINDOW_NOT_AUTHORIZED".equals(error.getMessage()))return "RAW_WINDOW_NOT_AUTHORIZED";
    return "RAW_ACQUISITION_FAILED";
  }

  static String adjustedFailureCode(Exception error){
    var provider=OperatorFeedCooldown.classify(error);
    if(provider!=null)return provider.code();
    if(error instanceof FeedHttp.ProviderHttpException)return "PROVIDER_HTTP_FAILED";
    if(error instanceof java.time.DateTimeException)return "INVALID_PRICE_DATE";
    if(error instanceof org.springframework.dao.DataAccessException)return "ADJUSTED_DATABASE_FAILURE";
    String message=error.getMessage();
    return message!=null&&ADJUSTED_FAILURE_CODES.contains(message)?message:"ADJUSTED_WINDOW_FAILED";
  }

  int finishAdjustedAttempt(long id,UUID claim,boolean complete,int written,int retryMinutes,String code){
    return jdbc.update("""
      UPDATE discovery_history_attempts SET status=?,rows_written=?,adjusted_failure_code=?,
        next_attempt_at=now()+(? * interval '1 minute')
      WHERE instrument_id=? AND status='RUNNING' AND claim_token=?
      """,complete?"SUCCESS":"FAILED",Math.max(0,written),code,retryMinutes,id,claim);
  }

  /** Uses the existing ten-request venue budget and claim/cooldown ledger.
   * Recover stale managed histories first, while reserving migration, new
   * listing and current-history gap repair slots. Unused slots are borrowed. */
  void refreshAdjustedExchange(String exchange,LocalDate end){
    LocalDate floor=end.minusMonths(30);
    var rows=jdbc.queryForList("""
      WITH expected AS MATERIALIZED (
        SELECT s.exchange_id,s.session_date
        FROM market_sessions s JOIN exchanges ex ON ex.id=s.exchange_id
        WHERE ex.code=? AND s.session_date BETWEEN ? AND ?
          AND s.session_type='REGULAR' AND s.is_trading_day
          AND extract(isodow FROM s.session_date) BETWEEN 1 AND 5
          AND s.open_time IS NOT NULL AND s.close_time IS NOT NULL AND s.open_time<s.close_time
          AND (s.open_time AT TIME ZONE 'Asia/Kolkata')::date=s.session_date
          AND (s.close_time AT TIME ZONE 'Asia/Kolkata')::date=s.session_date
          AND NOT EXISTS(SELECT 1 FROM exchange_holidays z WHERE z.exchange_code=ex.code AND z.holiday_date=s.session_date)
          AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=s.exchange_id
            AND x.session_date=s.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
      ), mapped AS MATERIALIZED (
        SELECT instrument_id,exchange,isin,instrument_key FROM discovery_quote_universe
      ), security_context AS MATERIALIZED (
        SELECT instrument_id,instrument_key,isin,security_state FROM discovery_security_context
      ), priorities AS MATERIALIZED (
        SELECT instrument_id,instrument_key,isin,priority FROM discovery_candidate_queue
      ), candidates AS (
        SELECT u.instrument_id AS id,u.instrument_key,a.attempted_at,
          coalesce(q.priority,0) priority,h.managed_dates,h.raw_dates,
          CASE WHEN h.managed_dates>0 AND NOT coalesce(h.managed_current,false) THEN 0
               WHEN h.raw_dates>=253 THEN 1 WHEN h.managed_dates>0 THEN 3 ELSE 2 END workload
        FROM mapped u JOIN instruments i ON i.id=u.instrument_id AND i.isin=u.isin
        LEFT JOIN discovery_history_attempts a ON a.instrument_id=i.id
        LEFT JOIN priorities q ON q.instrument_id=i.id AND q.isin=u.isin AND q.instrument_key=u.instrument_key
        LEFT JOIN security_context security ON security.instrument_id=i.id AND security.isin=u.isin AND security.instrument_key=u.instrument_key
        CROSS JOIN LATERAL (
          SELECT count(DISTINCT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date)
              FILTER (WHERE c.is_complete AND c.quality_status='PROVIDER_VALIDATED'
                AND c.adjustment_status='ADJUSTED' AND c.source_revision='UPSTOX_V3_PRICE_ADJUSTED_V1') managed_dates,
            count(DISTINCT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date)
              FILTER (WHERE c.adjustment_status='RAW_UNADJUSTED') raw_dates,
            min((c.candle_time AT TIME ZONE 'Asia/Kolkata')::date)
              FILTER (WHERE c.is_complete AND c.quality_status='PROVIDER_VALIDATED'
                AND c.adjustment_status='ADJUSTED' AND c.source_revision='UPSTOX_V3_PRICE_ADJUSTED_V1') first_managed_date,
            array_agg(DISTINCT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date)
              FILTER (WHERE c.is_complete AND c.quality_status='PROVIDER_VALIDATED'
                AND c.adjustment_status='ADJUSTED' AND c.source_revision='UPSTOX_V3_PRICE_ADJUSTED_V1') observed_managed_dates,
            bool_or((c.source_id IS DISTINCT FROM (SELECT id FROM data_sources WHERE source_code='UPSTOX')
                AND NOT (c.adjustment_status='RAW_UNADJUSTED' AND c.is_complete AND EXISTS(
                  SELECT 1 FROM exchange_archive_observations obs JOIN data_sources ds ON ds.id=obs.source_id
                  WHERE obs.instrument_id=c.instrument_id AND obs.session_date=(c.candle_time AT TIME ZONE 'Asia/Kolkata')::date
                    AND obs.source_id=c.source_id AND obs.ingestion_run_id=c.ingestion_run_id
                    AND ((ds.source_code=u.exchange||'_BHAVCOPY' AND c.source_revision=u.exchange||'_UDIFF_RAW_V1') OR (ds.source_code='GROWW' AND c.source_revision='GROWW_REVIEWED_RAW_V1'))
                    AND (obs.open,obs.high,obs.low,obs.close,obs.volume)=(c.open,c.high,c.low,c.close,c.volume))))
              OR c.quality_status<>'PROVIDER_VALIDATED'
              OR (c.adjustment_status='ADJUSTED' AND c.source_revision IS DISTINCT FROM 'UPSTOX_V3_PRICE_ADJUSTED_V1')) protected,
            bool_or(c.adjustment_status='ADJUSTED' AND c.source_revision='UPSTOX_V3_PRICE_ADJUSTED_V1'
              AND c.is_complete AND c.quality_status='PROVIDER_VALIDATED'
              AND c.candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata') managed_current
          FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d'
            AND c.candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
            AND c.candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
        ) h
        LEFT JOIN LATERAL (
          SELECT min(s.session_date) first_missing_date
          FROM expected s WHERE h.managed_dates>0 AND s.exchange_id=i.exchange_id
            AND s.session_date>=h.first_managed_date
            AND (i.listed_on IS NULL OR s.session_date>=i.listed_on)
            AND (i.delisted_on IS NULL OR s.session_date<i.delisted_on)
            AND NOT (s.session_date=ANY(coalesce(h.observed_managed_dates,'{}'::date[])))
        ) g ON true
        WHERE u.exchange=? AND i.active AND i.listing_status='ACTIVE' AND i.series='EQ'
          AND coalesce(security.security_state,'UNKNOWN')<>'SUSPENDED_REPORTED'
          AND NOT coalesce(h.protected,false)
          AND (h.raw_dates>0 OR NOT coalesce(h.managed_current,false)
            OR g.first_missing_date IS NOT NULL
            OR (h.managed_dates<253 AND (i.listed_on<=?::date
                OR (i.listed_on IS NOT NULL AND h.managed_dates<(SELECT count(*) FROM expected s WHERE s.exchange_id=i.exchange_id
                    AND s.session_date>=i.listed_on AND (i.delisted_on IS NULL OR s.session_date<i.delisted_on))))))
          AND (a.target_session IS NULL OR a.target_session<=?)
          AND (a.next_attempt_at IS NULL OR a.next_attempt_at<=now()
            OR (a.status='SUCCESS' AND (a.target_session IS NULL OR a.target_session<? OR h.raw_dates>0))
            OR (a.status='FAILED' AND a.target_session<(SELECT max(session_date) FROM expected)
              AND a.adjusted_failure_code='MISSING_TARGET_SESSION'))
      ), oldest AS (
        SELECT *,row_number() OVER(PARTITION BY workload ORDER BY attempted_at ASC NULLS FIRST,id) oldest_position
        FROM candidates
      ), ranked AS (
        SELECT *,row_number() OVER(PARTITION BY workload ORDER BY
          CASE WHEN oldest_position=1 THEN 1 ELSE 0 END DESC,priority DESC,
          attempted_at ASC NULLS FIRST,raw_dates DESC,id) position
        FROM oldest
      )
      SELECT id,instrument_key FROM ranked
      ORDER BY CASE WHEN workload=0 AND position<=6 THEN 0
                    WHEN workload=1 AND position<=2 THEN 1
                    WHEN workload=2 AND position<=1 THEN 2
                    WHEN workload=3 AND position<=1 THEN 3 ELSE 4 END,
        workload,position LIMIT 10
      """,exchange,floor,end,end,floor,end,exchange,end.minusMonths(BACKFILL_MONTHS),end,end);
    for(var row:rows){
      if(Thread.currentThread().isInterrupted()||OperatorFeedCooldown.blocked(jdbc))return;
      long id=((Number)row.get("id")).longValue();UUID claim=UUID.randomUUID();
      if(claimAdjustedAttempt(id,end,claim,floor)==0)continue;
      try{
        if(requestGapMs>0)Thread.sleep(Math.max(1000,requestGapMs));
        if(Thread.currentThread().isInterrupted())throw new InterruptedException("history refresh cancelled");
        if(OperatorFeedCooldown.blocked(jdbc)){finishAdjustedAttempt(id,claim,false,0,15,"PROVIDER_COOLDOWN");return;}
        int written=stocks.discoveryAdjustedWindow(accessToken,(String)row.get("instrument_key"),exchange,id,claim,floor,end);
        finishAdjustedAttempt(id,claim,written>0,written,written>0?720:360,written>0?null:"NO_VALID_ADJUSTED_ROWS");
        if(written>0)OperatorFeedCooldown.recovered(jdbc);
      }catch(InterruptedException ex){
        Thread.currentThread().interrupt();finishAdjustedAttempt(id,claim,false,0,15,"INTERRUPTED");return;
      }catch(Exception ex){
        finishAdjustedAttempt(id,claim,false,0,360,adjustedFailureCode(ex));
        if(OperatorFeedCooldown.record(jdbc,ex))return;
      }
    }
  }
}
