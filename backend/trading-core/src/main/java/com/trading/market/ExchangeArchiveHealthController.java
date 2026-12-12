package com.trading.market;

import java.time.Instant;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

/** Read-only aggregate archive diagnostics; no provider call, credentials or holdings. */
@RestController
@RequestMapping("/api/v1/data-health")
public class ExchangeArchiveHealthController {
 private final JdbcTemplate jdbc;
 private final ExchangeArchiveHistoryScheduler scheduler;
 public ExchangeArchiveHealthController(JdbcTemplate jdbc,ExchangeArchiveHistoryScheduler scheduler){
  this.jdbc=jdbc;this.scheduler=scheduler;
 }
 @GetMapping("/exchange-archive")
 public ResponseEntity<Map<String,Object>> status(){
  var now=Instant.now();var venues=new ArrayList<Map<String,Object>>();
  for(String venue:List.of("NSE","BSE")){
   var result=new LinkedHashMap<String,Object>();
   result.put("exchange",venue);
   result.put("configured",scheduler.authorized(venue,now));
   result.put("sessions",jdbc.queryForList("""
     SELECT status,count(*) AS sessions,sum(rows_matched) AS matched,sum(rows_written) AS written,
       max(session_date) AS latest_session
     FROM exchange_archive_attempts WHERE exchange_code=? GROUP BY status ORDER BY status
     """,venue));
   result.put("failures",jdbc.queryForList("""
     SELECT error_code,count(*) AS sessions FROM exchange_archive_attempts
     WHERE exchange_code=? AND status='FAILED' GROUP BY error_code ORDER BY error_code
     """,venue));
   LocalDate end=now.atZone(MarketCalendarService.IST).toLocalDate().minusDays(1);
   LocalDate floor=end.minusMonths(15).isAfter(ExchangeDailyArchive.FIRST_DAY)?
       end.minusMonths(15):ExchangeDailyArchive.FIRST_DAY;
   String fingerprint=ExchangeArchiveHistoryScheduler.registryFingerprint(jdbc,venue);
   result.put("pending_registry_replay",jdbc.queryForObject("""
     SELECT count(*) FROM exchange_archive_attempts WHERE exchange_code=? AND status='SUCCESS'
       AND session_date BETWEEN ? AND ? AND registry_fingerprint IS DISTINCT FROM ?
     """,Long.class,venue,floor,end,fingerprint));
   result.put("blocked",Boolean.TRUE.equals(jdbc.queryForObject("""
     SELECT EXISTS(SELECT 1 FROM exchange_archive_attempts WHERE exchange_code=? AND venue_blocked AND next_attempt_at>now())
     """,Boolean.class,venue)));
   venues.add(result);
  }
  return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("generated_at",now.toString(),
    "scope","RAW_DAILY_RESEARCH_ONLY","live_market_data_connected",false,"exchanges",venues));
 }
 /** Independent raw cash-market closing-price evidence for one exact listing.
  * Never compare a split-adjusted research close with the exchange's raw close.
  * Source permissions, successful artifact receipt and identity must all hold.
  */
 @GetMapping("/instrument-close/{id}")
 @org.springframework.transaction.annotation.Transactional(readOnly=true,isolation=org.springframework.transaction.annotation.Isolation.REPEATABLE_READ)
 public ResponseEntity<Map<String,Object>> instrumentClose(@PathVariable long id){
  var now=Instant.now();
  Map<String,Object> result=new LinkedHashMap<>();
  result.put("instrument_id",id);
  result.put("status","IDENTITY_UNAVAILABLE");
  result.put("expected_session",null);
  result.put("official_close",null);
  result.put("provider_close",null);
  var listings=jdbc.queryForList("""
    SELECT e.code exchange,i.symbol,i.isin FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    WHERE i.id=? AND i.active AND i.isin ~ '^INE[A-Z0-9]{8}[0-9]$'
    AND e.code IN ('NSE','BSE')
    """,id);
  if(listings.size()!=1)return closeResponse(result);
  var listing=listings.getFirst();
  String venue=String.valueOf(listing.get("exchange"));
  result.put("exchange",venue);
  result.put("isin",listing.get("isin"));
  var context=new MarketCalendarService(jdbc).completedSessionContext(venue,now);
  if(!(context.get("latest_completed_date") instanceof String day)){
   result.put("status","CALENDAR_UNVERIFIED");return closeResponse(result);
  }
  result.put("expected_session",day);
  if(!scheduler.authorized(venue,now)){
   result.put("status","ARCHIVE_PERMISSION_REQUIRED");return closeResponse(result);
  }
  var attempts=jdbc.queryForList("""
    SELECT status,error_code,artifact_sha256 FROM exchange_archive_attempts
    WHERE exchange_code=? AND session_date=CAST(? AS date)
    """,venue,day);
  if(attempts.size()!=1||!"SUCCESS".equals(attempts.getFirst().get("status"))||
      attempts.getFirst().get("artifact_sha256")==null){
   result.put("status",attempts.size()==1&&"ARCHIVE_RAW_OVERLAP_CONFLICT".equals(attempts.getFirst().get("error_code"))?
     "SOURCE_CONFLICT":"ARCHIVE_NOT_READY");return closeResponse(result);
  }
  var official=jdbc.queryForList("""
    SELECT o.close FROM exchange_archive_observations o JOIN data_sources ds ON ds.id=o.source_id
    WHERE o.instrument_id=? AND o.session_date=CAST(? AS date) AND ds.source_code=? AND ds.enabled
      AND o.observed_isin=? AND upper(o.observed_symbol)=upper(?)
    """,id,day,venue+"_BHAVCOPY",listing.get("isin"),listing.get("symbol"));
  if(official.size()!=1){result.put("status","EXACT_ARCHIVE_CLOSE_MISSING");return closeResponse(result);}
  BigDecimal close=(BigDecimal)official.getFirst().get("close");
  result.put("official_close",close);
  result.put("source",venue+"_BHAVCOPY");
  var provider=jdbc.queryForList("""
    SELECT c.close FROM market_candles c JOIN data_sources ds ON ds.id=c.source_id
    WHERE c.instrument_id=? AND c.timeframe='1d' AND c.is_complete AND c.quality_status='PROVIDER_VALIDATED'
      AND c.adjustment_status='RAW_UNADJUSTED' AND ds.source_code='UPSTOX' AND ds.enabled
      AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date=CAST(? AS date)
    """,id,day);
  if(provider.size()==1){
   BigDecimal other=(BigDecimal)provider.getFirst().get("close");
   result.put("provider_close",other);
   result.put("status",close.compareTo(other)==0?"INDEPENDENT_CLOSE_MATCH":"SOURCE_CONFLICT");
  }else{
   result.put("status","OFFICIAL_CLOSE_ONLY");
  }
  return closeResponse(result);
 }
 private static ResponseEntity<Map<String,Object>> closeResponse(Map<String,Object> result){
  return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(result);
 }

}
