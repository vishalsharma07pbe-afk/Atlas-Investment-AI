package com.trading.market;

import java.time.Instant;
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
   result.put("blocked",Boolean.TRUE.equals(jdbc.queryForObject("""
     SELECT EXISTS(SELECT 1 FROM exchange_archive_attempts WHERE exchange_code=? AND venue_blocked AND next_attempt_at>now())
     """,Boolean.class,venue)));
   venues.add(result);
  }
  return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("generated_at",now.toString(),
    "scope","RAW_DAILY_RESEARCH_ONLY","live_market_data_connected",false,"exchanges",venues));
 }
}
