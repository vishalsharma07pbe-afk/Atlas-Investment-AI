package com.trading.market;

import java.io.*;
import java.net.URI;
import java.net.http.*;
import java.security.MessageDigest;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Independent, bounded end-of-day recovery. Existing Upstox leases and cooldown remain separate. */
@Service
public class ExchangeArchiveHistoryScheduler {
 private final JdbcTemplate jdbc;
 private final TransactionTemplate tx;
 private final HttpClient http=HttpClient.newBuilder().followRedirects(HttpClient.Redirect.NEVER)
     .connectTimeout(Duration.ofSeconds(10)).build();
 @Value("${ATLAS_NSE_ARCHIVE_AUTHORIZED:false}") boolean nse;
 @Value("${ATLAS_BSE_ARCHIVE_AUTHORIZED:false}") boolean bse;
 @Value("${ATLAS_NSE_ARCHIVE_AUTHORIZED_UNTIL:}") String nseUntil="";
 @Value("${ATLAS_BSE_ARCHIVE_AUTHORIZED_UNTIL:}") String bseUntil="";
 public ExchangeArchiveHistoryScheduler(JdbcTemplate jdbc,TransactionTemplate tx){this.jdbc=jdbc;this.tx=tx;}
 boolean authorized(String venue,Instant now){
  return switch(venue){
   case "NSE"->ExchangeDailyArchive.authorized(nse,nseUntil,now);
   case "BSE"->ExchangeDailyArchive.authorized(bse,bseUntil,now);
   default->false;
  };
 }
 record Work(String venue,LocalDate day,UUID token,String registryFingerprint){}
 record Artifact(byte[] bytes,String sha){}
 @Scheduled(initialDelayString="${atlas.exchange-archive.initial-ms:90000}",
   fixedDelayString="${atlas.exchange-archive.poll-ms:900000}")
 public void scheduled(){
  for(String venue:List.of("NSE","BSE")){
   if(Thread.currentThread().isInterrupted())return;
   if(!authorized(venue,Instant.now()))continue;
   Work work=tx.execute(status->claim(venue));
   if(work==null)continue;
   try{
    if(Thread.currentThread().isInterrupted())throw new InterruptedException("archive cancelled");
    if(!authorized(venue,Instant.now())){fail(work,"SOURCE_GRANT_EXPIRED",86400,false);continue;}
    byte[] bytes=download(work);
    var bars=ExchangeDailyArchive.parse(venue,work.day(),bytes);
    String digest=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    tx.executeWithoutResult(status->persist(work,new Artifact(bytes,digest),bars));
   }catch(InterruptedException ex){
    Thread.currentThread().interrupt();fail(work,"INTERRUPTED",900,false);return;
   }catch(ArchiveHttpFailure ex){
    boolean block=ex.status==401||ex.status==403||ex.status==429||ex.status>=500;
    int delay=ex.status==404?86400:Math.max(3600,ex.retryAfter);
    fail(work,ex.status==401||ex.status==403?"SOURCE_ACCESS_REJECTED":
      ex.status==429?"SOURCE_RATE_LIMITED":ex.status==404?"ARCHIVE_NOT_FOUND":"SOURCE_HTTP_FAILED",delay,block);
   }catch(RawOverlapConflict ex){fail(work,"ARCHIVE_RAW_OVERLAP_CONFLICT",86400,false);}
   catch(ArchiveRevisionConflict ex){fail(work,"ARCHIVE_ARTIFACT_REVISION_CONFLICT",86400,false);}
   catch(IllegalArgumentException ex){fail(work,"ARCHIVE_VALIDATION_FAILED",86400,false);}
   catch(IOException ex){fail(work,"SOURCE_TRANSPORT_FAILED",3600,true);}
   catch(Exception ex){fail(work,"ARCHIVE_INGESTION_FAILED",3600,false);}
  }
 }
 // Fingerprint only mapping/eligibility fields, not volatile quote or import timestamps.
 static String registryFingerprint(JdbcTemplate jdbc,String venue){
  return jdbc.queryForObject("""
    SELECT md5(coalesce(string_agg(jsonb_build_array(i.id,i.isin,i.symbol,i.listed_on,i.delisted_on)::text,
      ',' ORDER BY i.id),'')) FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    WHERE e.code=? AND i.active AND i.listing_status='ACTIVE' AND i.series='EQ'
      AND i.instrument_type IN ('EQ','EQUITY','STOCK') AND i.isin IS NOT NULL
    """,String.class,venue);
 }
 private Work claim(String venue){
  if(!authorized(venue,Instant.now()))return null;
  // Transaction-scoped venue lock: only one operator request per venue every
  // fifteen minutes, including after restart or with multiple local instances.
  if(!Boolean.TRUE.equals(jdbc.queryForObject("SELECT pg_try_advisory_xact_lock(482026,?)",Boolean.class,
      venue.equals("NSE")?1:2)))return null;
  if(Boolean.TRUE.equals(jdbc.queryForObject("""
    SELECT EXISTS(SELECT 1 FROM exchange_archive_attempts WHERE exchange_code=?
      AND (attempted_at>now()-interval '15 minutes'
        OR (status='RUNNING' AND next_attempt_at>now())
        OR (venue_blocked AND next_attempt_at>now())))
    """,Boolean.class,venue)))return null;
  LocalDate end=LocalDate.now(MarketCalendarService.IST);
  LocalDate floor=end.minusMonths(15).isAfter(ExchangeDailyArchive.FIRST_DAY)?
      end.minusMonths(15):ExchangeDailyArchive.FIRST_DAY;
  String fingerprint=registryFingerprint(jdbc,venue);
  if(fingerprint==null)return null;
  var dates=jdbc.queryForList("""
    SELECT ms.session_date FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
    LEFT JOIN exchange_archive_attempts a ON a.exchange_code=e.code AND a.session_date=ms.session_date
    WHERE e.code=? AND ms.session_date BETWEEN ? AND ? AND ms.is_trading_day
      AND ms.session_type='REGULAR' AND ms.open_time IS NOT NULL AND ms.close_time IS NOT NULL
      AND ms.open_time<ms.close_time AND ms.close_time<=now()-interval '90 minutes'
      AND (ms.open_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
      AND (ms.close_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
      AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
      AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=ms.exchange_id
        AND x.session_date=ms.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
      AND (a.status IS NULL OR (a.next_attempt_at<=now() AND
        (a.status<>'SUCCESS' OR a.registry_fingerprint IS DISTINCT FROM ?)))
    ORDER BY CASE WHEN a.artifact_sha256 IS NULL THEN 0 ELSE 1 END,
      CASE WHEN a.artifact_sha256 IS NOT NULL THEN a.attempted_at END ASC NULLS FIRST,
      ms.session_date DESC LIMIT 1
    """,LocalDate.class,venue,floor,end,fingerprint);
  if(dates.isEmpty())return null;
  LocalDate day=dates.getFirst();UUID token=UUID.randomUUID();
  int changed=jdbc.update("""
    INSERT INTO exchange_archive_attempts(exchange_code,session_date,claim_token,status,attempted_at,next_attempt_at)
    VALUES (?,?,?,'RUNNING',now(),now()+interval '30 minutes')
    ON CONFLICT(exchange_code,session_date) DO UPDATE SET claim_token=EXCLUDED.claim_token,
      status='RUNNING',attempted_at=now(),next_attempt_at=now()+interval '30 minutes',venue_blocked=false,error_code=NULL
    WHERE exchange_archive_attempts.next_attempt_at<=now() AND
      (exchange_archive_attempts.status<>'SUCCESS' OR exchange_archive_attempts.registry_fingerprint IS DISTINCT FROM ?)
    """,venue,day,token,fingerprint);
  return changed==1?new Work(venue,day,token,fingerprint):null;
 }
 static final class ArchiveHttpFailure extends IOException{
  final int status,retryAfter;
  ArchiveHttpFailure(int status,int retryAfter){super("EXCHANGE_ARCHIVE_HTTP_FAILURE");this.status=status;this.retryAfter=retryAfter;}
 }
 private byte[] download(Work work)throws IOException,InterruptedException{
  var request=HttpRequest.newBuilder(URI.create(ExchangeDailyArchive.url(work.venue(),work.day())))
      .timeout(Duration.ofSeconds(25)).header("User-Agent","ATLAS/2.0")
      .header("Accept","application/zip,text/csv,application/octet-stream").GET().build();
  var response=http.send(request,HttpResponse.BodyHandlers.ofInputStream());
  try(var stream=response.body()){
   if(response.statusCode()!=200)throw new ArchiveHttpFailure(response.statusCode(),
      (int)FeedHttp.numericRetryAfter(response.headers().firstValue("Retry-After").orElse(null)));
   // Body subscriber timeout is independent of the request header timeout.
   // Bound the body read using a cancellable virtual-thread task and close the stream on timeout.
   try(var executor=java.util.concurrent.Executors.newVirtualThreadPerTaskExecutor()){
    var task=executor.submit(()->stream.readNBytes(ExchangeDailyArchive.MAX_BYTES+1));
    try{
     byte[] bytes=task.get(25,java.util.concurrent.TimeUnit.SECONDS);
     if(bytes.length==0||bytes.length>ExchangeDailyArchive.MAX_BYTES)throw new IllegalArgumentException("INVALID_EXCHANGE_ARCHIVE");
     return bytes;
    }catch(java.util.concurrent.TimeoutException ex){
     task.cancel(true);stream.close();throw new IOException("ARCHIVE_BODY_TIMEOUT");
    }catch(java.util.concurrent.ExecutionException ex){throw new IOException("ARCHIVE_BODY_FAILED");}
    catch(InterruptedException ex){task.cancel(true);stream.close();throw ex;}
   }
  }
 }
 private void fail(Work work,String code,int delay,boolean block){
  jdbc.update("""
    UPDATE exchange_archive_attempts SET status='FAILED',error_code=?,venue_blocked=?,
      next_attempt_at=now()+(? * interval '1 second')
    WHERE exchange_code=? AND session_date=? AND claim_token=? AND status='RUNNING'
    """,code,block,delay,work.venue(),work.day(),work.token());
 }
 static Map<String,Map<String,Object>> unambiguousRegistry(List<Map<String,Object>> identities){
  Map<String,Map<String,Object>> registry=new HashMap<>();
  Set<String> ambiguous=new HashSet<>();
  for(var row:identities){
   String isin=(String)row.get("isin");
   if(isin==null||ambiguous.contains(isin))continue;
   if(registry.putIfAbsent(isin,row)!=null){
    registry.remove(isin);ambiguous.add(isin);
   }
  }
  return registry;
 }
 static final class ArchiveRevisionConflict extends IllegalStateException{
  ArchiveRevisionConflict(){super("ARCHIVE_ARTIFACT_REVISION_CONFLICT");}
 }
 static void verifyArtifactRevision(String previous,String incoming){
  if(previous!=null&&!previous.equals(incoming))throw new ArchiveRevisionConflict();
 }
 static final class RawOverlapConflict extends IllegalStateException{
  RawOverlapConflict(){super("ARCHIVE_RAW_OVERLAP_CONFLICT");}
 }
 // Check both arrival orders: the Upstox writer already checks retained
 // archive projections; the archive writer must reject contrary existing
 // provider-validated raw prices before its transaction can succeed.
 static void verifyRawOverlap(JdbcTemplate jdbc,long source,LocalDate day){
  if(Boolean.TRUE.equals(jdbc.queryForObject("""
    SELECT EXISTS(SELECT 1 FROM exchange_archive_observations obs
      JOIN market_candles c ON c.instrument_id=obs.instrument_id AND c.timeframe='1d'
        AND c.candle_time>=obs.session_date::timestamp AT TIME ZONE 'Asia/Kolkata'
        AND c.candle_time<(obs.session_date+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
      WHERE obs.source_id=? AND obs.session_date=? AND c.adjustment_status='RAW_UNADJUSTED'
        AND c.quality_status='PROVIDER_VALIDATED' AND c.is_complete
        AND (obs.open,obs.high,obs.low,obs.close,obs.volume)
          IS DISTINCT FROM (c.open,c.high,c.low,c.close,c.volume)
      UNION ALL
      SELECT 1 FROM exchange_archive_observations obs JOIN exchange_archive_observations other
        ON other.instrument_id=obs.instrument_id AND other.session_date=obs.session_date AND other.source_id<>obs.source_id
      WHERE obs.source_id=? AND obs.session_date=? AND (obs.open,obs.high,obs.low,obs.close,obs.volume)
        IS DISTINCT FROM (other.open,other.high,other.low,other.close,other.volume))
    """,Boolean.class,source,day,source,day)))throw new RawOverlapConflict();
 }
 private void persist(Work work,Artifact artifact,List<ExchangeDailyArchive.Bar> bars){
  if(!authorized(work.venue(),Instant.now()))throw new IllegalStateException("SOURCE_GRANT_EXPIRED");
  var claims=jdbc.queryForList("""
    SELECT artifact_sha256 FROM exchange_archive_attempts WHERE exchange_code=? AND session_date=?
      AND claim_token=? AND status='RUNNING' AND next_attempt_at>now() FOR UPDATE
    """,work.venue(),work.day(),work.token());
  if(claims.size()!=1)throw new IllegalStateException("ARCHIVE_CLAIM_LOST");
  verifyArtifactRevision((String)claims.getFirst().get("artifact_sha256"),artifact.sha());
  var sessions=jdbc.queryForList("""
    SELECT ms.close_time FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
    WHERE e.code=? AND ms.session_date=? AND ms.session_type='REGULAR' AND ms.is_trading_day
      AND ms.open_time IS NOT NULL AND ms.close_time IS NOT NULL AND ms.open_time<ms.close_time AND ms.close_time<now()
      AND (ms.open_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
      AND (ms.close_time AT TIME ZONE 'Asia/Kolkata')::date=ms.session_date
      AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
      AND NOT EXISTS(SELECT 1 FROM market_sessions x WHERE x.exchange_id=ms.exchange_id
        AND x.session_date=ms.session_date AND x.is_trading_day AND x.session_type<>'REGULAR')
    FOR SHARE OF ms
    """,work.venue(),work.day());
  if(sessions.size()!=1)throw new IllegalStateException("ARCHIVE_SESSION_UNVERIFIED");
  Object value=sessions.getFirst().get("close_time");
  Instant stamp=value instanceof java.sql.Timestamp ts?ts.toInstant():value instanceof OffsetDateTime dt?dt.toInstant():null;
  if(stamp==null)throw new IllegalStateException("ARCHIVE_SESSION_UNVERIFIED");
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code=? AND enabled",Long.class,work.venue()+"_BHAVCOPY");
  // Lock existing identities in stable order, as other candle writers do.
  // The issuer's exact venue+ISIN is authoritative; NSE also checks the
  // currently registered symbol to avoid attaching renamed/ambiguous securities.
  var identities=jdbc.queryForList("""
    SELECT i.id,i.isin,i.symbol FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    WHERE e.code=? AND i.active AND i.listing_status='ACTIVE' AND i.series='EQ'
      AND i.instrument_type IN ('EQ','EQUITY','STOCK') AND i.isin IS NOT NULL
      AND (i.listed_on IS NULL OR i.listed_on<=?) AND (i.delisted_on IS NULL OR i.delisted_on>?)
    ORDER BY i.id FOR UPDATE OF i
    """,work.venue(),work.day(),work.day());
  // A disputed issuer identity cannot invalidate thousands of unrelated
  // exact registry matches in the same authorized market archive.
  var registry=unambiguousRegistry(identities);
  String revision=work.venue()+"_UDIFF_RAW_V1";
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,artifact_name,artifact_sha256,source_revision)
    VALUES (?,'exchange-udiff-daily','RUNNING',now(),?,?,?) RETURNING id
    """,UUID.class,source,ExchangeDailyArchive.filename(work.venue(),work.day()),artifact.sha(),revision);
  Map<Long,UUID> retainedRuns=new HashMap<>();
  for(var old:jdbc.queryForList("""
    SELECT instrument_id,ingestion_run_id FROM exchange_archive_observations
    WHERE source_id=? AND session_date=?
    """,source,work.day())){
   retainedRuns.put(((Number)old.get("instrument_id")).longValue(),(UUID)old.get("ingestion_run_id"));
  }
  var args=new ArrayList<Object[]>();var evidence=new ArrayList<Object[]>();int matched=0;
  for(var bar:bars){
   var identity=registry.get(bar.isin());if(identity==null)continue;
   if(work.venue().equals("NSE")&&!bar.symbol().equals(identity.get("symbol")))continue;
   matched++;
   long id=((Number)identity.get("id")).longValue();
   evidence.add(new Object[]{id,work.day(),source,run,bar.open(),bar.high(),bar.low(),bar.close(),bar.volume(),bar.symbol(),bar.isin(),bar.previousClose()});
   args.add(new Object[]{id,java.sql.Timestamp.from(stamp),source,retainedRuns.getOrDefault(id,run),revision,bar.open(),bar.high(),bar.low(),bar.close(),bar.volume(),
     id,id,work.day(),work.day()});
  }
  if(matched==0)throw new IllegalStateException("ARCHIVE_NO_EXACT_REGISTRY_MATCH");
  int[] retained=jdbc.batchUpdate("""
    INSERT INTO exchange_archive_observations(instrument_id,session_date,source_id,ingestion_run_id,open,high,low,close,volume,observed_symbol,observed_isin,previous_close)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(instrument_id,session_date,source_id) DO UPDATE
      SET ingestion_run_id=exchange_archive_observations.ingestion_run_id,
        observed_symbol=coalesce(exchange_archive_observations.observed_symbol,EXCLUDED.observed_symbol),
        observed_isin=coalesce(exchange_archive_observations.observed_isin,EXCLUDED.observed_isin),
        previous_close=coalesce(exchange_archive_observations.previous_close,EXCLUDED.previous_close)
      WHERE (exchange_archive_observations.observed_symbol IS NULL OR exchange_archive_observations.observed_symbol=EXCLUDED.observed_symbol)
        AND (exchange_archive_observations.observed_isin IS NULL OR exchange_archive_observations.observed_isin=EXCLUDED.observed_isin)
        AND (exchange_archive_observations.previous_close IS NULL OR EXCLUDED.previous_close IS NULL
          OR exchange_archive_observations.previous_close=EXCLUDED.previous_close)
        AND (exchange_archive_observations.open,exchange_archive_observations.high,
        exchange_archive_observations.low,exchange_archive_observations.close,exchange_archive_observations.volume)
        =(EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume)
    """,evidence);
  if(retained.length!=matched||Arrays.stream(retained).anyMatch(n->n!=1))
    throw new IllegalStateException("ARCHIVE_EVIDENCE_WRITE_UNCONFIRMED");
  verifyRawOverlap(jdbc,source,work.day());
  // Fill missing sessions only. Do not overwrite a manual/provider candle,
  // create a second timestamp for one session or mix raw into adjusted series.
  int[] written=jdbc.batchUpdate("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,source_revision,
      open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    SELECT ?,'1d',?,?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED'
    WHERE NOT EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=? AND c.timeframe='1d' AND c.adjustment_status='ADJUSTED')
      AND NOT EXISTS(SELECT 1 FROM market_candles c WHERE c.instrument_id=? AND c.timeframe='1d'
        AND c.candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
        AND c.candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata')
    ON CONFLICT(instrument_id,timeframe,candle_time) DO NOTHING
    """,args);
  if(written.length!=matched)throw new IllegalStateException("ARCHIVE_WRITE_UNCONFIRMED");
  int count=0;
  for(int result:written){if(result!=0&&result!=1)throw new IllegalStateException("ARCHIVE_WRITE_UNCONFIRMED");count+=result;}
  jdbc.update("""
    UPDATE ingestion_runs SET status='SUCCESS',finished_at=now(),records_seen=?,records_written=?,failure_count=0 WHERE id=?
    """,bars.size(),count,run);
  if(jdbc.update("""
    UPDATE exchange_archive_attempts SET status='SUCCESS',artifact_sha256=?,rows_seen=?,rows_matched=?,rows_written=?,
      next_attempt_at=now(),error_code=NULL,venue_blocked=false,registry_fingerprint=?
    WHERE exchange_code=? AND session_date=? AND claim_token=? AND status='RUNNING'
    """,artifact.sha(),bars.size(),matched,count,work.registryFingerprint(),work.venue(),work.day(),work.token())!=1)
    throw new IllegalStateException("ARCHIVE_CLAIM_LOST");
 }
}
