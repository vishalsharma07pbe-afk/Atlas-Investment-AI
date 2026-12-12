package com.trading.market;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** One authorized, calendar-matched raw exchange close for an exact listing. */
@Service
public class ExchangeCloseEvidence {
 private final JdbcTemplate jdbc;
 private final ExchangeArchiveHistoryScheduler scheduler;
 private final MarketCalendarService calendar;

 public ExchangeCloseEvidence(JdbcTemplate jdbc,ExchangeArchiveHistoryScheduler scheduler,MarketCalendarService calendar){
  this.jdbc=jdbc;this.scheduler=scheduler;this.calendar=calendar;
 }

 boolean authorized(String venue,Instant now){return scheduler.authorized(venue,now);}

 @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
 public Map<String,Object> inspect(long id,Instant now){
  Map<String,Object> result=new LinkedHashMap<>();
  result.put("instrument_id",id);
  result.put("status","IDENTITY_UNAVAILABLE");
  result.put("expected_session",null);
  result.put("official_close",null);
  result.put("provider_close",null);
  var listings=jdbc.queryForList("""
    SELECT e.code exchange,i.symbol,i.isin,i.series,i.listing_status,i.instrument_type FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    WHERE i.id=? AND i.active AND i.isin ~ '^INE[A-Z0-9]{8}[0-9]$'
    AND e.code IN ('NSE','BSE') AND i.series='EQ' AND i.listing_status='ACTIVE'
    AND i.instrument_type IN ('EQ','EQUITY','STOCK')
    """,id);
  if(listings.size()!=1)return result;
  var listing=listings.getFirst();
  String venue=String.valueOf(listing.get("exchange"));
  result.put("exchange",venue);
  result.put("isin",listing.get("isin"));
  var context=calendar.completedSessionContext(venue,now);
  result.put("market_phase",context.get("phase"));
  result.put("completed_at",context.get("latest_completed_close_at"));
  if(!(context.get("latest_completed_date") instanceof String day)){
   result.put("status","CALENDAR_UNVERIFIED");return result;
  }
  result.put("expected_session",day);
  if(!scheduler.authorized(venue,now)){
   result.put("status","ARCHIVE_PERMISSION_REQUIRED");return result;
  }
  var attempts=jdbc.queryForList("""
    SELECT status,error_code,artifact_sha256 FROM exchange_archive_attempts
    WHERE exchange_code=? AND session_date=CAST(? AS date)
    """,venue,day);
  if(attempts.size()!=1||!"SUCCESS".equals(attempts.getFirst().get("status"))||
      attempts.getFirst().get("artifact_sha256")==null){
   result.put("status",attempts.size()==1&&"ARCHIVE_RAW_OVERLAP_CONFLICT".equals(attempts.getFirst().get("error_code"))?
     "SOURCE_CONFLICT":"ARCHIVE_NOT_READY");return result;
  }
  var official=jdbc.queryForList("""
    SELECT o.close,o.previous_close,o.observed_symbol FROM exchange_archive_observations o
    JOIN data_sources ds ON ds.id=o.source_id
    JOIN ingestion_runs receipt ON receipt.id=o.ingestion_run_id AND receipt.source_id=o.source_id
    WHERE o.instrument_id=? AND o.session_date=CAST(? AS date) AND ds.source_code=? AND ds.enabled
      AND receipt.status='SUCCESS' AND receipt.artifact_sha256=?
      AND o.observed_isin=? AND o.observed_symbol IS NOT NULL
      AND (ds.source_code='BSE_BHAVCOPY' OR upper(o.observed_symbol)=upper(?))
      AND NOT EXISTS (SELECT 1 FROM instruments duplicate JOIN exchanges e ON e.id=duplicate.exchange_id
        WHERE e.code=? AND duplicate.id<>o.instrument_id AND duplicate.isin=o.observed_isin
          AND duplicate.active AND duplicate.series='EQ' AND duplicate.listing_status='ACTIVE')
    """,id,day,venue+"_BHAVCOPY",attempts.getFirst().get("artifact_sha256"),listing.get("isin"),listing.get("symbol"),venue);
  if(official.size()!=1){result.put("status","EXACT_ARCHIVE_CLOSE_MISSING");return result;}
  BigDecimal close=(BigDecimal)official.getFirst().get("close");
  result.put("official_close",close);
  result.put("official_previous_close",official.getFirst().get("previous_close"));
  result.put("archive_symbol",official.getFirst().get("observed_symbol"));
  result.put("archive_sha256",attempts.getFirst().get("artifact_sha256"));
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
   result.put("status",provider.isEmpty()?"OFFICIAL_CLOSE_ONLY":"SOURCE_CONFLICT");
  }
  return result;
 }

}
