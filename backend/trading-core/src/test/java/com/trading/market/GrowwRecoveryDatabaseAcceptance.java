package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.mock;

/** Runs against the same migrated PostgreSQL database as the integration suite. */
public final class GrowwRecoveryDatabaseAcceptance {
 private GrowwRecoveryDatabaseAcceptance(){}
 public static void run(JdbcTemplate db,TransactionTemplate tx){
  var service=new GrowwHistoryRecovery(db,tx,mock(MarketCalendarService.class));
  service.enabled=true;service.rights=true;service.entitlement=true;service.token="test-only-internal-token-for-acceptance";
  var d1=LocalDate.of(2025,2,3);var d2=d1.plusDays(1);
  tx.executeWithoutResult(status->{
   status.setRollbackOnly();
   long id=db.queryForObject("INSERT INTO instruments(exchange_id,symbol,series,source,isin,active,listing_status,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'GROWWACCEPT','EQ','TEST','INE999Z01017',true,'ACTIVE','EQUITY') RETURNING id",Long.class);
   for(var day:List.of(d1,d2)){
    db.update("""
     INSERT INTO market_sessions(exchange_id,session_date,session_type,open_time,close_time,is_trading_day)
     VALUES ((SELECT id FROM exchanges WHERE code='NSE'),?,'REGULAR',(?::date+time '09:15') AT TIME ZONE 'Asia/Kolkata',(?::date+time '15:30') AT TIME ZONE 'Asia/Kolkata',true)
     ON CONFLICT (exchange_id,session_date,session_type) DO UPDATE SET open_time=EXCLUDED.open_time,close_time=EXCLUDED.close_time,is_trading_day=true
     """,day,day,day);
   }
   UUID claim=UUID.randomUUID();
   db.update("INSERT INTO groww_history_attempts(instrument_id,claim_token,status,attempted_at,next_attempt_at) VALUES (?,?,'RUNNING',now(),now()+interval '5 minutes')",id,claim);
   var bar=new GrowwHistoryRecovery.Bar(d1,new BigDecimal("100"),new BigDecimal("102"),new BigDecimal("99"),new BigDecimal("101"),120);
   var work=new GrowwHistoryRecovery.Work(id,"NSE","INE999Z01017","GROWWACCEPT",d1,d2,claim);
   var batch=new GrowwHistoryRecovery.Batch("a".repeat(64),List.of(bar));
   service.persist(work,batch);
   assertEquals(1,db.queryForObject("SELECT count(*)::int FROM market_candles WHERE instrument_id=? AND adjustment_status='RAW_UNADJUSTED' AND quality_status='PROVIDER_VALIDATED'",Integer.class,id));
   assertEquals(1,db.queryForObject("SELECT count(*)::int FROM exchange_archive_observations WHERE instrument_id=?",Integer.class,id));
   db.update("UPDATE groww_history_attempts SET status='RUNNING',next_attempt_at=now()+interval '5 minutes' WHERE instrument_id=?",id);
   service.persist(work,batch);
   assertEquals(0,db.queryForObject("SELECT rows_written FROM groww_history_attempts WHERE instrument_id=?",Integer.class,id));
   db.update("UPDATE groww_history_attempts SET status='RUNNING',next_attempt_at=now()+interval '5 minutes' WHERE instrument_id=?",id);
   var conflict=new GrowwHistoryRecovery.Bar(d1,new BigDecimal("100"),new BigDecimal("102"),new BigDecimal("99"),new BigDecimal("100"),120);
   var newBar=new GrowwHistoryRecovery.Bar(d2,new BigDecimal("100"),new BigDecimal("102"),new BigDecimal("99"),new BigDecimal("101"),120);
   var nested=new TransactionTemplate(tx.getTransactionManager());
   nested.setPropagationBehavior(org.springframework.transaction.TransactionDefinition.PROPAGATION_NESTED);
   assertThrows(IllegalStateException.class,()->nested.executeWithoutResult(inner->service.persist(work,new GrowwHistoryRecovery.Batch("a".repeat(64),List.of(newBar,conflict)))));
   assertEquals(1,db.queryForObject("SELECT count(*)::int FROM market_candles WHERE instrument_id=?",Integer.class,id));
   assertEquals(1,db.queryForObject("SELECT count(*)::int FROM exchange_archive_observations WHERE instrument_id=?",Integer.class,id));
  });
 }
 public static void runAdjusted(JdbcTemplate db,TransactionTemplate tx){
  var service=new GrowwHistoryRecovery(db,tx,mock(MarketCalendarService.class));
  service.adjusted=true;service.rights=true;service.entitlement=true;service.token="test-only-internal-token-for-acceptance";
  var to=LocalDate.of(2024,12,2);var from=to.minusMonths(30);
  tx.executeWithoutResult(status->{
   status.setRollbackOnly();
   long id=db.queryForObject("INSERT INTO instruments(exchange_id,symbol,series,source,isin,active,listing_status,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='BSE'),'GROWWADJTEST','EQ','TEST','INE999Z01018',true,'ACTIVE','EQUITY') RETURNING id",Long.class);
   db.update("""
     INSERT INTO market_sessions(exchange_id,session_date,session_type,open_time,close_time,is_trading_day)
     SELECT e.id,d::date,'REGULAR',(d::date+time '09:15') AT TIME ZONE 'Asia/Kolkata',(d::date+time '15:30') AT TIME ZONE 'Asia/Kolkata',true
     FROM exchanges e CROSS JOIN generate_series(?::date,?::date,interval '1 day') d
     WHERE e.code='BSE' AND extract(isodow from d) BETWEEN 1 AND 5
     ON CONFLICT (exchange_id,session_date,session_type) DO UPDATE SET open_time=EXCLUDED.open_time,close_time=EXCLUDED.close_time,is_trading_day=true
     """,from,to);
   var dates=db.queryForList("""
     SELECT ms.session_date FROM market_sessions ms JOIN exchanges e ON e.id=ms.exchange_id
     WHERE e.code='BSE' AND ms.session_date BETWEEN ? AND ? AND ms.session_type='REGULAR'
       AND ms.is_trading_day AND ms.open_time<ms.close_time AND ms.close_time<now()
       AND NOT EXISTS(SELECT 1 FROM exchange_holidays h WHERE h.exchange_code=e.code AND h.holiday_date=ms.session_date)
     ORDER BY ms.session_date
     """,LocalDate.class,from,to);
   assertTrue(dates.size()>=253);assertEquals(to,dates.getLast());
   var bars=dates.stream().map(day->new GrowwHistoryRecovery.Bar(day,new BigDecimal("100"),new BigDecimal("102"),new BigDecimal("99"),new BigDecimal("101"),120)).toList();
   UUID claim=UUID.randomUUID();
   db.update("INSERT INTO groww_history_attempts(instrument_id,claim_token,status,attempted_at,next_attempt_at) VALUES (?,?,'RUNNING',now(),now()+interval '5 minutes')",id,claim);
   var work=new GrowwHistoryRecovery.Work(id,"BSE","INE999Z01018","GROWWADJTEST",from,to,claim);
   var batch=new GrowwHistoryRecovery.Batch("b".repeat(64),bars);
   // Simulate a prior primary provider raw discovery projection with a
   // completed acquisition receipt; the alternate writer must preserve it.
   long primary=db.queryForObject("SELECT id FROM data_sources WHERE source_code='UPSTOX'",Long.class);
   UUID rawRun=db.queryForObject("""
     INSERT INTO ingestion_runs(source_id,job_name,status,started_at,finished_at,source_revision)
     VALUES (?,'upstox-v3-raw-discovery-window','SUCCESS',now(),now(),'UPSTOX_V3_RAW_DISCOVERY_V1') RETURNING id
     """,UUID.class,primary);
   var first=dates.getFirst();
   db.update("""
     INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
     VALUES (?,'1d',?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
     """,id,java.sql.Timestamp.from(first.atStartOfDay(MarketCalendarService.IST).toInstant()),primary,rawRun,new BigDecimal("200"),new BigDecimal("202"),new BigDecimal("199"),new BigDecimal("201"),120);
   service.persistAdjusted(work,batch);
   assertEquals(new BigDecimal("201.000000"),db.queryForObject("SELECT close FROM exchange_archive_observations WHERE instrument_id=? AND session_date=? AND source_id=?",BigDecimal.class,id,first,primary));
   assertEquals(bars.size(),db.queryForObject("SELECT count(*)::int FROM market_candles WHERE instrument_id=? AND adjustment_status='ADJUSTED' AND source_revision='GROWW_REVIEWED_PRICE_ADJUSTED_V1'",Integer.class,id));
   assertEquals(bars.size(),db.queryForObject("SELECT count(*)::int FROM groww_adjusted_observations WHERE instrument_id=?",Integer.class,id));
   db.update("UPDATE groww_history_attempts SET status='RUNNING',next_attempt_at=now()+interval '5 minutes' WHERE instrument_id=?",id);
   service.persistAdjusted(work,batch);
   assertEquals(bars.size()-1,db.queryForObject("SELECT count(*)::int FROM market_candles WHERE instrument_id=? AND revision=1",Integer.class,id));
   assertEquals(2,db.queryForObject("SELECT revision FROM market_candles WHERE instrument_id=? AND (candle_time AT TIME ZONE 'Asia/Kolkata')::date=?",Integer.class,id,first));
   db.update("UPDATE groww_history_attempts SET status='RUNNING',next_attempt_at=now()+interval '5 minutes' WHERE instrument_id=?",id);
   var incomplete=new java.util.ArrayList<>(bars);incomplete.remove(0);
   assertThrows(IllegalStateException.class,()->service.persistAdjusted(work,new GrowwHistoryRecovery.Batch("b".repeat(64),incomplete)));
   assertEquals(bars.size(),db.queryForObject("SELECT count(*)::int FROM market_candles WHERE instrument_id=?",Integer.class,id));
   assertEquals(2*bars.size(),db.queryForObject("SELECT count(*)::int FROM groww_adjusted_observations WHERE instrument_id=?",Integer.class,id));
  });
 }
}
