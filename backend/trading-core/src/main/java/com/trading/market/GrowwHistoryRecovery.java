package com.trading.market;

import java.net.URI;
import java.net.http.*;
import java.time.*;
import java.util.*;
import java.math.BigDecimal;
import com.fasterxml.jackson.databind.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Local, independently scoped raw gap repair; no mutation of adjusted series. */
@Service
public class GrowwHistoryRecovery {
 private final JdbcTemplate jdbc;
 private final TransactionTemplate tx;
 private final MarketCalendarService calendar;
 private final ObjectMapper json=new ObjectMapper();
 private final HttpClient client=HttpClient.newBuilder().followRedirects(HttpClient.Redirect.NEVER).connectTimeout(Duration.ofSeconds(5)).build();
 @Value("${ATLAS_GROWW_RAW_RECOVERY_ENABLED:false}") boolean enabled;
 @Value("${ATLAS_GROWW_ADJUSTED_RECOVERY_ENABLED:false}") boolean adjusted;
 @Value("${MARKET_DATA_USAGE_RIGHTS_CONFIRMED:false}") boolean rights;
 @Value("${MARKET_DATA_ENTITLEMENT_CONFIRMED:false}") boolean entitlement;
 @Value("${INTERNAL_SERVICE_TOKEN:}") String token="";
 static final String REVISION="GROWW_REVIEWED_RAW_V1";
 record Work(long id,String exchange,String isin,String symbol,LocalDate from,LocalDate to,UUID claim){}
 record Bar(LocalDate day,BigDecimal open,BigDecimal high,BigDecimal low,BigDecimal close,long volume){}
 record Batch(String review,List<Bar> bars){}
 public GrowwHistoryRecovery(JdbcTemplate jdbc,TransactionTemplate tx,MarketCalendarService calendar){this.jdbc=jdbc;this.tx=tx;this.calendar=calendar;}
 boolean authorized(){return enabled!=adjusted&&rights&&entitlement&&token!=null&&token.length()>=32;}
 @Scheduled(initialDelayString="${atlas.groww.recovery.initial-ms:150000}",fixedDelayString="${atlas.groww.recovery.poll-ms:180000}")
 public void scheduled(){
  if(!authorized())return;
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  for(String venue:List.of("NSE","BSE")){
   if(Thread.currentThread().isInterrupted())return;
   LocalDate target=DiscoveryHistoryScheduler.verifiedPriorSession(calendar,venue,today);
   if(target==null)continue;
   Work work=tx.execute(status->adjusted?claimAdjusted(venue,target):claim(venue,target));
   if(work==null)continue;
   try{
    Batch batch=fetch(work);
    tx.executeWithoutResult(status->{if(adjusted)persistAdjusted(work,batch);else persist(work,batch);});
   }catch(InterruptedException ex){Thread.currentThread().interrupt();fail(work,"INTERRUPTED",15);return;}
   catch(Exception ex){fail(work,"REVIEWED_SOURCE_UNAVAILABLE_OR_CONFLICT",360);}
  }
 }
 Work claim(String venue,LocalDate target){
  // Independent attempt ledger: Upstox rejection never disables an authorized alternative.
  var rows=jdbc.queryForList("""
    WITH expected AS MATERIALIZED (
      SELECT ms.exchange_id,ms.session_date FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
      WHERE e.code=? AND ms.session_date BETWEEN ? AND ? AND ms.session_type='REGULAR' AND ms.is_trading_day
      AND ms.open_time<ms.close_time AND ms.close_time<now()
      AND (ms.open_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
      AND (ms.close_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
      AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
      AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=ms.exchange_id AND x.session_date=ms.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
    )
    SELECT i.id,i.isin,i.symbol,gap.day FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    LEFT JOIN groww_history_attempts a ON a.instrument_id=i.id
    LEFT JOIN discovery_security_context quality ON quality.instrument_id=i.id AND quality.isin=i.isin
    LEFT JOIN discovery_history_attempts primary_attempt ON primary_attempt.instrument_id=i.id
    CROSS JOIN LATERAL (
      SELECT min(s.session_date) day FROM expected s WHERE s.exchange_id=i.exchange_id
       AND (i.listed_on IS NULL OR s.session_date>=i.listed_on) AND (i.delisted_on IS NULL OR s.session_date<i.delisted_on)
       AND NOT EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d'
         AND c.candle_time>=s.session_date::timestamp AT TIME ZONE 'Asia/Kolkata'
         AND c.candle_time<(s.session_date+1)::timestamp AT TIME ZONE 'Asia/Kolkata')
    ) gap
    WHERE e.code=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE' AND i.instrument_type IN ('EQ','EQUITY','STOCK')
     AND i.isin ~ '^INE[A-Z0-9]{9}$' AND gap.day IS NOT NULL AND coalesce(quality.security_state,'UNKNOWN')<>'SUSPENDED_REPORTED'
     AND NOT EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d' AND c.adjustment_status='ADJUSTED')
     AND (a.next_attempt_at IS NULL OR a.next_attempt_at<=now())
    ORDER BY CASE WHEN primary_attempt.status='FAILED' THEN 0 ELSE 1 END,a.attempted_at NULLS FIRST,i.id LIMIT 1
    """,venue,target.minusMonths(15),target,venue);
  if(rows.isEmpty())return null;
  var row=rows.getFirst();long id=((Number)row.get("id")).longValue();
  Object value=row.get("day");LocalDate from=value instanceof java.sql.Date ds?ds.toLocalDate():(LocalDate)value;
  LocalDate to=from.plusDays(179).isBefore(target)?from.plusDays(179):target;
  UUID claim=UUID.randomUUID();
  int n=jdbc.update("""
    INSERT INTO groww_history_attempts(instrument_id,claim_token,status,attempted_at,next_attempt_at)
    VALUES (?,?,'RUNNING',now(),now()+interval '5 minutes')
    ON CONFLICT(instrument_id) DO UPDATE SET claim_token=EXCLUDED.claim_token,status='RUNNING',attempted_at=now(),
      next_attempt_at=EXCLUDED.next_attempt_at,rows_written=0,error_code=NULL
    WHERE groww_history_attempts.next_attempt_at<=now()
    """,id,claim);
  return n==1?new Work(id,venue,(String)row.get("isin"),(String)row.get("symbol"),from,to,claim):null;
 }
 Work claimAdjusted(String venue,LocalDate target){
  LocalDate start=target.minusMonths(30);
  var rows=jdbc.queryForList("""
    SELECT i.id,i.isin,i.symbol FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    LEFT JOIN groww_history_attempts a ON a.instrument_id=i.id
    LEFT JOIN discovery_history_attempts primary_attempt ON primary_attempt.instrument_id=i.id
    WHERE e.code=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
     AND i.instrument_type IN ('EQ','EQUITY','STOCK') AND i.isin ~ '^INE[A-Z0-9]{9}
  // Only the internal read-only acquisition service knows the provider token.
  URI uri=URI.create("http://intelligence:8000/api/v1/internal/groww/"+(adjusted?"adjusted":"raw")+"-recovery?instrument_id="+work.id()+"&from_date="+work.from()+"&to_date="+work.to());
  var request=HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(adjusted?100:35)).header("X-Atlas-Service-Token",token).header("Accept","application/json").GET().build();
  var response=client.send(request,HttpResponse.BodyHandlers.ofInputStream());
  try(var stream=response.body()){
   if(response.statusCode()!=200)throw new IllegalStateException("RECOVERY_UNAVAILABLE");
   try(var executor=java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor()){
    var task=executor.submit(()->stream.readNBytes(262145));
    try{byte[] bytes=task.get(20,java.util.concurrent.TimeUnit.SECONDS);if(bytes.length>262144)throw new IllegalStateException("RECOVERY_RESPONSE_LIMIT");return parse(json.readTree(bytes),work,adjusted);}
    catch(java.util.concurrent.TimeoutException ex){task.cancel(true);stream.close();throw new IllegalStateException("RECOVERY_TIMEOUT");}
    catch(InterruptedException ex){task.cancel(true);stream.close();throw ex;}
   }
  }
 }
 static Batch parse(JsonNode body,Work work){return parse(body,work,false);}
 static Batch parse(JsonNode body,Work work,boolean adjusted){
  if(!(adjusted?"REVIEWED_PROVIDER_ADJUSTED_CANDIDATES":"REVIEWED_PROVIDER_RAW_CANDIDATES").equals(body.path("status").asText())||!body.path("qualified").isBoolean()||body.path("qualified").asBoolean()
   ||!body.path("instrument_id").isIntegralNumber()||body.path("instrument_id").asLong()!=work.id()
   ||!work.exchange().equals(body.path("exchange").asText())||!work.isin().equals(body.path("isin").asText())||!work.symbol().equals(body.path("symbol").asText()))throw new IllegalArgumentException("RECOVERY_IDENTITY");
  String review=body.path("basis_review_sha256").asText();var rows=body.path("rows");
  if(!review.matches("[a-f0-9]{64}")||!rows.isArray()||rows.isEmpty()||rows.size()>(adjusted?800:180))throw new IllegalArgumentException("RECOVERY_SCHEMA");
  var bars=new TreeMap<LocalDate,Bar>();
  for(var row:rows){
   LocalDate day=LocalDate.parse(row.path("date").asText());
   if(day.isBefore(work.from())||day.isAfter(work.to())||!row.path("volume").isIntegralNumber()||!row.path("volume").canConvertToLong()||row.path("volume").asLong()<=0)throw new IllegalArgumentException("RECOVERY_BAR");
   BigDecimal o=price(row.path("open")),h=price(row.path("high")),l=price(row.path("low")),c=price(row.path("close"));
   if(h.compareTo(o.max(c).max(l))<0||l.compareTo(o.min(c))>0||bars.putIfAbsent(day,new Bar(day,o,h,l,c,row.path("volume").asLong()))!=null)throw new IllegalArgumentException("RECOVERY_BAR");
  }
  if(adjusted&&(bars.size()<253||!bars.lastKey().equals(work.to())))throw new IllegalArgumentException("ADJUSTED_WINDOW_INCOMPLETE");
  return new Batch(review,List.copyOf(bars.values()));
 }
 static BigDecimal price(JsonNode node){
  if(!node.isNumber())throw new IllegalArgumentException("RECOVERY_PRICE");
  BigDecimal p=node.decimalValue().stripTrailingZeros();
  if(p.signum()<=0||p.compareTo(new BigDecimal("100000000000"))>0||p.scale()>6)throw new IllegalArgumentException("RECOVERY_PRICE");
  return p;
 }
 void persist(Work work,Batch batch){
  if(!authorized()||adjusted)throw new IllegalStateException("RECOVERY_DISABLED");
  var locked=jdbc.queryForList("""
    SELECT i.id FROM instruments i JOIN exchanges e ON e.id=i.exchange_id JOIN groww_history_attempts a ON a.instrument_id=i.id
    WHERE i.id=? AND i.isin=? AND i.symbol=? AND e.code=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
      AND i.instrument_type IN ('EQ','EQUITY','STOCK')
      AND NOT EXISTS(SELECT 1 FROM discovery_security_context sc WHERE sc.instrument_id=i.id AND sc.isin=i.isin AND sc.security_state='SUSPENDED_REPORTED')
      AND (i.listed_on IS NULL OR i.listed_on<=?) AND (i.delisted_on IS NULL OR i.delisted_on>?)
      AND a.claim_token=? AND a.status='RUNNING' AND a.next_attempt_at>now() FOR UPDATE OF i,a
    """,work.id(),work.isin(),work.symbol(),work.exchange(),work.from(),work.to(),work.claim());
  if(locked.size()!=1)throw new IllegalStateException("RECOVERY_CLAIM_LOST");
  if(Boolean.TRUE.equals(jdbc.queryForObject("SELECT EXISTS(SELECT 1 FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND adjustment_status='ADJUSTED')",Boolean.class,work.id())))throw new IllegalStateException("RECOVERY_ADJUSTED_PROTECTED");
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code='GROWW' AND enabled",Long.class);
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,source_revision,quality_summary)
    VALUES (?,'groww-reviewed-raw-recovery','RUNNING',now(),?,jsonb_build_object('basis_review_sha256',?::text)) RETURNING id
    """,UUID.class,source,REVISION,batch.review());
  int written=0;
  for(Bar b:batch.bars()){
   var sessions=jdbc.queryForList("""
      SELECT ms.close_time FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
      WHERE e.code=? AND ms.session_date=? AND ms.session_type='REGULAR' AND ms.is_trading_day
       AND ms.open_time<ms.close_time AND ms.close_time<now()
       AND (ms.open_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date AND (ms.close_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
       AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
       AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=ms.exchange_id AND x.session_date=ms.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
      FOR SHARE OF ms
      """,work.exchange(),b.day());
   if(sessions.size()!=1)throw new IllegalStateException("RECOVERY_SESSION_UNVERIFIED");
   var old=jdbc.queryForList("""
     SELECT open,high,low,close,volume,adjustment_status,quality_status,is_complete FROM market_candles WHERE instrument_id=? AND timeframe='1d'
       AND candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata' AND candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata' FOR UPDATE
     """,work.id(),b.day(),b.day());
   var retained=jdbc.queryForList("SELECT open,high,low,close,volume FROM exchange_archive_observations WHERE instrument_id=? AND session_date=?",work.id(),b.day());
   if(retained.stream().anyMatch(x->!matches(x,b))||old.size()>1||old.stream().anyMatch(x->!"RAW_UNADJUSTED".equals(x.get("adjustment_status"))||!"PROVIDER_VALIDATED".equals(x.get("quality_status"))||!Boolean.TRUE.equals(x.get("is_complete"))||!matches(x,b)))throw new IllegalStateException("RECOVERY_SOURCE_CONFLICT");
   int evidence=jdbc.update("""
     INSERT INTO exchange_archive_observations(instrument_id,session_date,source_id,ingestion_run_id,open,high,low,close,volume)
     VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(instrument_id,session_date,source_id) DO NOTHING
     """,work.id(),b.day(),source,run,b.open(),b.high(),b.low(),b.close(),b.volume());
   if(old.isEmpty()){
    UUID retainedRun=jdbc.queryForObject("SELECT ingestion_run_id FROM exchange_archive_observations WHERE instrument_id=? AND session_date=? AND source_id=?",UUID.class,work.id(),b.day(),source);
    int n=jdbc.update("""
      INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,source_revision,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
      VALUES (?,'1d',?,?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
      ON CONFLICT(instrument_id,timeframe,candle_time) DO NOTHING
      """,work.id(),sessions.getFirst().get("close_time"),source,retainedRun,REVISION,b.open(),b.high(),b.low(),b.close(),b.volume());
    if(n!=1)throw new IllegalStateException("RECOVERY_WRITE_CONFLICT");written+=n;
   }
  }
  jdbc.update("UPDATE ingestion_runs SET status='SUCCESS',finished_at=now(),records_seen=?,records_written=? WHERE id=?",batch.bars().size(),written,run);
  jdbc.update("""
    INSERT INTO instrument_source_freshness(instrument_id,source_id,last_synced_at,latest_candle_at)
    VALUES (?,?,now(),(SELECT max(candle_time) FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND source_id=?))
    ON CONFLICT(instrument_id,source_id) DO UPDATE SET last_synced_at=now(),latest_candle_at=EXCLUDED.latest_candle_at
    """,work.id(),source,work.id(),source);
  if(jdbc.update("UPDATE groww_history_attempts SET status='SUCCESS',rows_written=?,next_attempt_at=now()+interval '30 minutes' WHERE instrument_id=? AND claim_token=? AND status='RUNNING'",written,work.id(),work.claim())!=1)throw new IllegalStateException("RECOVERY_CLAIM_LOST");
 }
 static final String ADJUSTED_REVISION="GROWW_REVIEWED_PRICE_ADJUSTED_V1";
 void persistAdjusted(Work work,Batch batch){
  if(!authorized()||!adjusted||batch.bars().size()<253||!work.from().equals(work.to().minusMonths(30)))throw new IllegalStateException("ADJUSTED_RECOVERY_DISABLED_OR_RANGE");
  var locked=jdbc.queryForList("""
    SELECT i.id FROM instruments i JOIN exchanges e ON e.id=i.exchange_id JOIN groww_history_attempts a ON a.instrument_id=i.id
    WHERE i.id=? AND i.isin=? AND i.symbol=? AND e.code=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
      AND i.instrument_type IN ('EQ','EQUITY','STOCK')
      AND (i.listed_on IS NULL OR i.listed_on<=?) AND (i.delisted_on IS NULL OR i.delisted_on>?)
      AND NOT EXISTS(SELECT 1 FROM discovery_security_context sc WHERE sc.instrument_id=i.id AND sc.isin=i.isin AND sc.security_state='SUSPENDED_REPORTED')
      AND a.claim_token=? AND a.status='RUNNING' AND a.next_attempt_at>now() FOR UPDATE OF i,a
    """,work.id(),work.isin(),work.symbol(),work.exchange(),work.from(),work.to(),work.claim());
  if(locked.size()!=1)throw new IllegalStateException("RECOVERY_CLAIM_LOST");
  var incoming=new TreeMap<LocalDate,Bar>();
  for(Bar b:batch.bars())if(b.day().isBefore(work.from())||b.day().isAfter(work.to())||incoming.putIfAbsent(b.day(),b)!=null)throw new IllegalStateException("ADJUSTED_WINDOW_INVALID");
  // The internal acquisition already checked the complete calendar including
  // reviewed live special dates. Recheck regular-day completeness at commit.
  var regular=jdbc.queryForList("""
    SELECT ms.session_date FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
    WHERE e.code=? AND ms.session_date BETWEEN ? AND ? AND ms.session_type='REGULAR'
      AND ms.is_trading_day AND ms.open_time<ms.close_time AND ms.close_time<now()
      AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
    FOR SHARE OF ms
    """,work.exchange(),work.from(),work.to());
  if(regular.isEmpty()||regular.stream().anyMatch(row->!incoming.containsKey(day(row.get("session_date")))))throw new IllegalStateException("ADJUSTED_WINDOW_CALENDAR_CHANGED");
  var retained=jdbc.queryForList("SELECT session_date FROM exchange_archive_observations WHERE instrument_id=? AND session_date BETWEEN ? AND ?",work.id(),work.from(),work.to());
  if(retained.stream().anyMatch(row->!incoming.containsKey(day(row.get("session_date")))))throw new IllegalStateException("ADJUSTED_WINDOW_RETAINED_COVERAGE");
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code='GROWW' AND enabled",Long.class);
  var existing=jdbc.queryForList("""
    SELECT c.*,ds.source_code,(c.candle_time AT TIME ZONE 'Asia/Kolkata')::date AS session_date,
      EXISTS(SELECT 1 FROM exchange_archive_observations o WHERE o.instrument_id=c.instrument_id
        AND o.session_date=(c.candle_time AT TIME ZONE 'Asia/Kolkata')::date AND o.source_id=c.source_id AND o.ingestion_run_id=c.ingestion_run_id
        AND (o.open,o.high,o.low,o.close,o.volume)=(c.open,c.high,c.low,c.close,c.volume)) AS retained_raw
    FROM market_candles c LEFT JOIN data_sources ds ON ds.id=c.source_id WHERE c.instrument_id=? AND c.timeframe='1d'
      AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date BETWEEN ? AND ? FOR UPDATE OF c
    """,work.id(),work.from(),work.to());
  var seen=new HashSet<LocalDate>();
  for(var row:existing){
    LocalDate date=day(row.get("session_date"));Bar bar=incoming.get(date);
    if(!seen.add(date)||bar==null||!Boolean.TRUE.equals(row.get("is_complete"))||!"PROVIDER_VALIDATED".equals(row.get("quality_status")))throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED");
    if("RAW_UNADJUSTED".equals(row.get("adjustment_status"))){
      if(!Boolean.TRUE.equals(row.get("retained_raw")))throw new IllegalStateException("RAW_EVIDENCE_NOT_RETAINED");
    }else if("ADJUSTED".equals(row.get("adjustment_status"))){
      // Cross-provider changes require exact overlap; same-source revisions
      // are preserved before replacing the complete chart window.
      boolean managed="GROWW".equals(row.get("source_code"))&&ADJUSTED_REVISION.equals(row.get("source_revision"));
      if(!managed&&(!"UPSTOX".equals(row.get("source_code"))||!UpstoxFeedService.PRICE_BASIS.equals(row.get("source_revision"))||!matches(row,bar)))throw new IllegalStateException("ADJUSTED_SOURCE_CONFLICT");
    }else throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED");
  }
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,source_revision,quality_summary)
    VALUES (?,'groww-reviewed-adjusted-recovery','RUNNING',now(),?,jsonb_build_object('basis_review_sha256',?::text)) RETURNING id
    """,UUID.class,source,ADJUSTED_REVISION,batch.review());
  // Preserve prior adjusted evidence with its source and revision, as well as
  // the new reviewed window. Raw observations remain in their original table.
  jdbc.update("""
    INSERT INTO groww_adjusted_observations(instrument_id,session_date,source_id,ingestion_run_id,source_revision,open,high,low,close,volume)
    SELECT instrument_id,(candle_time AT TIME ZONE 'Asia/Kolkata')::date,source_id,ingestion_run_id,source_revision,open,high,low,close,volume
    FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND adjustment_status='ADJUSTED'
     AND (candle_time AT TIME ZONE 'Asia/Kolkata')::date BETWEEN ? AND ? ON CONFLICT DO NOTHING
    """,work.id(),work.from(),work.to());
  int deleted=jdbc.update("DELETE FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND (candle_time AT TIME ZONE 'Asia/Kolkata')::date BETWEEN ? AND ?",work.id(),work.from(),work.to());
  if(deleted!=existing.size())throw new IllegalStateException("ADJUSTED_WRITE_CONFLICT");
  var args=new ArrayList<Object[]>();
  for(Bar b:incoming.values())args.add(new Object[]{work.id(),b.day(),source,run,ADJUSTED_REVISION,b.open(),b.high(),b.low(),b.close(),b.volume()});
  int[] stored=jdbc.batchUpdate("""
    INSERT INTO groww_adjusted_observations(instrument_id,session_date,source_id,ingestion_run_id,source_revision,open,high,low,close,volume) VALUES (?,?,?,?,?,?,?,?,?,?)
    """,args);
  if(stored.length!=args.size()||Arrays.stream(stored).anyMatch(n->n!=1&&n!=java.sql.Statement.SUCCESS_NO_INFO))throw new IllegalStateException("ADJUSTED_EVIDENCE_WRITE_CONFLICT");
  var canonical=new ArrayList<Object[]>();
  for(Bar b:incoming.values())canonical.add(new Object[]{work.id(),java.sql.Timestamp.from(b.day().atStartOfDay(MarketCalendarService.IST).toInstant()),source,run,ADJUSTED_REVISION,b.open(),b.high(),b.low(),b.close(),b.volume()});
  int[] written=jdbc.batchUpdate("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,source_revision,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    VALUES (?,'1d',?,?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','ADJUSTED')
    """,canonical);
  if(written.length!=canonical.size()||Arrays.stream(written).anyMatch(n->n!=1&&n!=java.sql.Statement.SUCCESS_NO_INFO))throw new IllegalStateException("ADJUSTED_WRITE_CONFLICT");
  jdbc.update("UPDATE ingestion_runs SET status='SUCCESS',finished_at=now(),records_seen=?,records_written=? WHERE id=?",written.length,written.length,run);
  jdbc.update("""
    INSERT INTO instrument_source_freshness(instrument_id,source_id,last_synced_at,latest_candle_at)
    VALUES (?,?,now(),(SELECT max(candle_time) FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND source_id=?))
    ON CONFLICT(instrument_id,source_id) DO UPDATE SET last_synced_at=now(),latest_candle_at=EXCLUDED.latest_candle_at
    """,work.id(),source,work.id(),source);
  if(jdbc.update("UPDATE groww_history_attempts SET status='SUCCESS',rows_written=?,next_attempt_at=now()+interval '12 hours' WHERE instrument_id=? AND claim_token=? AND status='RUNNING'",written.length,work.id(),work.claim())!=1)throw new IllegalStateException("RECOVERY_CLAIM_LOST");
 }
 private static LocalDate day(Object value){return value instanceof java.sql.Date d?d.toLocalDate():value instanceof LocalDate d?d:null;}
 static boolean matches(Map<String,Object> row,Bar b){
  return row.get("open") instanceof BigDecimal o&&o.compareTo(b.open())==0&&row.get("high") instanceof BigDecimal h&&h.compareTo(b.high())==0
   &&row.get("low") instanceof BigDecimal l&&l.compareTo(b.low())==0&&row.get("close") instanceof BigDecimal c&&c.compareTo(b.close())==0
   &&row.get("volume") instanceof Number v&&v.longValue()==b.volume();
 }
 private void fail(Work work,String code,int minutes){
  jdbc.update("UPDATE groww_history_attempts SET status='FAILED',error_code=?,next_attempt_at=now()+(?*interval '1 minute') WHERE instrument_id=? AND claim_token=? AND status='RUNNING'",code,minutes,work.id(),work.claim());
 }
}

     AND (i.listed_on IS NULL OR i.listed_on<=?) AND (i.delisted_on IS NULL OR i.delisted_on>?)
     AND NOT EXISTS(SELECT 1 FROM discovery_security_context sc WHERE sc.instrument_id=i.id AND sc.isin=i.isin AND sc.security_state='SUSPENDED_REPORTED')
     AND (a.next_attempt_at IS NULL OR a.next_attempt_at<=now())
     AND (NOT EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d'
       AND c.adjustment_status='ADJUSTED' AND c.quality_status='PROVIDER_VALIDATED'
       AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date=?)
       OR (SELECT count(*) FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d'
         AND c.adjustment_status='ADJUSTED' AND c.quality_status='PROVIDER_VALIDATED'
         AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date BETWEEN ? AND ?) < 500
       OR EXISTS(SELECT 1 FROM market_sessions ms WHERE ms.exchange_id=i.exchange_id AND ms.is_trading_day
          AND ms.session_type='REGULAR' AND ms.session_date BETWEEN ? AND ?
          AND NOT EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=i.id AND c.timeframe='1d'
           AND c.adjustment_status='ADJUSTED' AND c.quality_status='PROVIDER_VALIDATED'
           AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date)))
    ORDER BY CASE WHEN primary_attempt.adjusted_failure_code IS NOT NULL THEN 0 ELSE 1 END,a.attempted_at NULLS FIRST,i.id LIMIT 1
    """,venue,start,target,target,start,target,start,target);
  if(rows.isEmpty())return null;
  var row=rows.getFirst();long id=((Number)row.get("id")).longValue();UUID claim=UUID.randomUUID();
  int n=jdbc.update("""
    INSERT INTO groww_history_attempts(instrument_id,claim_token,status,attempted_at,next_attempt_at)
    VALUES (?,?,'RUNNING',now(),now()+interval '5 minutes')
    ON CONFLICT(instrument_id) DO UPDATE SET claim_token=EXCLUDED.claim_token,status='RUNNING',attempted_at=now(),
     next_attempt_at=EXCLUDED.next_attempt_at,rows_written=0,error_code=NULL WHERE groww_history_attempts.next_attempt_at<=now()
    """,id,claim);
  return n==1?new Work(id,venue,(String)row.get("isin"),(String)row.get("symbol"),start,target,claim):null;
 }
 private Batch fetch(Work work)throws Exception{
  // Only the internal read-only acquisition service knows the provider token.
  URI uri=URI.create("http://intelligence:8000/api/v1/internal/groww/raw-recovery?instrument_id="+work.id()+"&from_date="+work.from()+"&to_date="+work.to());
  var request=HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(35)).header("X-Atlas-Service-Token",token).header("Accept","application/json").GET().build();
  var response=client.send(request,HttpResponse.BodyHandlers.ofInputStream());
  try(var stream=response.body()){
   if(response.statusCode()!=200)throw new IllegalStateException("RECOVERY_UNAVAILABLE");
   try(var executor=java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor()){
    var task=executor.submit(()->stream.readNBytes(262145));
    try{byte[] bytes=task.get(20,java.util.concurrent.TimeUnit.SECONDS);if(bytes.length>262144)throw new IllegalStateException("RECOVERY_RESPONSE_LIMIT");return parse(json.readTree(bytes),work);}
    catch(java.util.concurrent.TimeoutException ex){task.cancel(true);stream.close();throw new IllegalStateException("RECOVERY_TIMEOUT");}
    catch(InterruptedException ex){task.cancel(true);stream.close();throw ex;}
   }
  }
 }
 static Batch parse(JsonNode body,Work work){
  if(!"REVIEWED_PROVIDER_RAW_CANDIDATES".equals(body.path("status").asText())||!body.path("qualified").isBoolean()||body.path("qualified").asBoolean()
   ||!body.path("instrument_id").isIntegralNumber()||body.path("instrument_id").asLong()!=work.id()
   ||!work.exchange().equals(body.path("exchange").asText())||!work.isin().equals(body.path("isin").asText())||!work.symbol().equals(body.path("symbol").asText()))throw new IllegalArgumentException("RECOVERY_IDENTITY");
  String review=body.path("basis_review_sha256").asText();var rows=body.path("rows");
  if(!review.matches("[a-f0-9]{64}")||!rows.isArray()||rows.isEmpty()||rows.size()>180)throw new IllegalArgumentException("RECOVERY_SCHEMA");
  var bars=new TreeMap<LocalDate,Bar>();
  for(var row:rows){
   LocalDate day=LocalDate.parse(row.path("date").asText());
   if(day.isBefore(work.from())||day.isAfter(work.to())||!row.path("volume").isIntegralNumber()||!row.path("volume").canConvertToLong()||row.path("volume").asLong()<=0)throw new IllegalArgumentException("RECOVERY_BAR");
   BigDecimal o=price(row.path("open")),h=price(row.path("high")),l=price(row.path("low")),c=price(row.path("close"));
   if(h.compareTo(o.max(c).max(l))<0||l.compareTo(o.min(c))>0||bars.putIfAbsent(day,new Bar(day,o,h,l,c,row.path("volume").asLong()))!=null)throw new IllegalArgumentException("RECOVERY_BAR");
  }
  return new Batch(review,List.copyOf(bars.values()));
 }
 static BigDecimal price(JsonNode node){
  if(!node.isNumber())throw new IllegalArgumentException("RECOVERY_PRICE");
  BigDecimal p=node.decimalValue().stripTrailingZeros();
  if(p.signum()<=0||p.compareTo(new BigDecimal("100000000000"))>0||p.scale()>6)throw new IllegalArgumentException("RECOVERY_PRICE");
  return p;
 }
 void persist(Work work,Batch batch){
  if(!authorized())throw new IllegalStateException("RECOVERY_DISABLED");
  var locked=jdbc.queryForList("""
    SELECT i.id FROM instruments i JOIN exchanges e ON e.id=i.exchange_id JOIN groww_history_attempts a ON a.instrument_id=i.id
    WHERE i.id=? AND i.isin=? AND i.symbol=? AND e.code=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
      AND i.instrument_type IN ('EQ','EQUITY','STOCK')
      AND NOT EXISTS(SELECT 1 FROM discovery_security_context sc WHERE sc.instrument_id=i.id AND sc.isin=i.isin AND sc.security_state='SUSPENDED_REPORTED')
      AND (i.listed_on IS NULL OR i.listed_on<=?) AND (i.delisted_on IS NULL OR i.delisted_on>?)
      AND a.claim_token=? AND a.status='RUNNING' AND a.next_attempt_at>now() FOR UPDATE OF i,a
    """,work.id(),work.isin(),work.symbol(),work.exchange(),work.from(),work.to(),work.claim());
  if(locked.size()!=1)throw new IllegalStateException("RECOVERY_CLAIM_LOST");
  if(Boolean.TRUE.equals(jdbc.queryForObject("SELECT EXISTS(SELECT 1 FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND adjustment_status='ADJUSTED')",Boolean.class,work.id())))throw new IllegalStateException("RECOVERY_ADJUSTED_PROTECTED");
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code='GROWW' AND enabled",Long.class);
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,source_revision,quality_summary)
    VALUES (?,'groww-reviewed-raw-recovery','RUNNING',now(),?,jsonb_build_object('basis_review_sha256',?::text)) RETURNING id
    """,UUID.class,source,REVISION,batch.review());
  int written=0;
  for(Bar b:batch.bars()){
   var sessions=jdbc.queryForList("""
      SELECT ms.close_time FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
      WHERE e.code=? AND ms.session_date=? AND ms.session_type='REGULAR' AND ms.is_trading_day
       AND ms.open_time<ms.close_time AND ms.close_time<now()
       AND (ms.open_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date AND (ms.close_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
       AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
       AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=ms.exchange_id AND x.session_date=ms.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
      FOR SHARE OF ms
      """,work.exchange(),b.day());
   if(sessions.size()!=1)throw new IllegalStateException("RECOVERY_SESSION_UNVERIFIED");
   var old=jdbc.queryForList("""
     SELECT open,high,low,close,volume,adjustment_status,quality_status,is_complete FROM market_candles WHERE instrument_id=? AND timeframe='1d'
       AND candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata' AND candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata' FOR UPDATE
     """,work.id(),b.day(),b.day());
   var retained=jdbc.queryForList("SELECT open,high,low,close,volume FROM exchange_archive_observations WHERE instrument_id=? AND session_date=?",work.id(),b.day());
   if(retained.stream().anyMatch(x->!matches(x,b))||old.size()>1||old.stream().anyMatch(x->!"RAW_UNADJUSTED".equals(x.get("adjustment_status"))||!"PROVIDER_VALIDATED".equals(x.get("quality_status"))||!Boolean.TRUE.equals(x.get("is_complete"))||!matches(x,b)))throw new IllegalStateException("RECOVERY_SOURCE_CONFLICT");
   int evidence=jdbc.update("""
     INSERT INTO exchange_archive_observations(instrument_id,session_date,source_id,ingestion_run_id,open,high,low,close,volume)
     VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(instrument_id,session_date,source_id) DO NOTHING
     """,work.id(),b.day(),source,run,b.open(),b.high(),b.low(),b.close(),b.volume());
   if(old.isEmpty()){
    UUID retainedRun=jdbc.queryForObject("SELECT ingestion_run_id FROM exchange_archive_observations WHERE instrument_id=? AND session_date=? AND source_id=?",UUID.class,work.id(),b.day(),source);
    int n=jdbc.update("""
      INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,source_revision,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
      VALUES (?,'1d',?,?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
      ON CONFLICT(instrument_id,timeframe,candle_time) DO NOTHING
      """,work.id(),sessions.getFirst().get("close_time"),source,retainedRun,REVISION,b.open(),b.high(),b.low(),b.close(),b.volume());
    if(n!=1)throw new IllegalStateException("RECOVERY_WRITE_CONFLICT");written+=n;
   }
  }
  jdbc.update("UPDATE ingestion_runs SET status='SUCCESS',finished_at=now(),records_seen=?,records_written=? WHERE id=?",batch.bars().size(),written,run);
  jdbc.update("""
    INSERT INTO instrument_source_freshness(instrument_id,source_id,last_synced_at,latest_candle_at)
    VALUES (?,?,now(),(SELECT max(candle_time) FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND source_id=?))
    ON CONFLICT(instrument_id,source_id) DO UPDATE SET last_synced_at=now(),latest_candle_at=EXCLUDED.latest_candle_at
    """,work.id(),source,work.id(),source);
  if(jdbc.update("UPDATE groww_history_attempts SET status='SUCCESS',rows_written=?,next_attempt_at=now()+interval '30 minutes' WHERE instrument_id=? AND claim_token=? AND status='RUNNING'",written,work.id(),work.claim())!=1)throw new IllegalStateException("RECOVERY_CLAIM_LOST");
 }
 static boolean matches(Map<String,Object> row,Bar b){
  return row.get("open") instanceof BigDecimal o&&o.compareTo(b.open())==0&&row.get("high") instanceof BigDecimal h&&h.compareTo(b.high())==0
   &&row.get("low") instanceof BigDecimal l&&l.compareTo(b.low())==0&&row.get("close") instanceof BigDecimal c&&c.compareTo(b.close())==0
   &&row.get("volume") instanceof Number v&&v.longValue()==b.volume();
 }
 private void fail(Work work,String code,int minutes){
  jdbc.update("UPDATE groww_history_attempts SET status='FAILED',error_code=?,next_attempt_at=now()+(?*interval '1 minute') WHERE instrument_id=? AND claim_token=? AND status='RUNNING'",code,minutes,work.id(),work.claim());
 }
}
