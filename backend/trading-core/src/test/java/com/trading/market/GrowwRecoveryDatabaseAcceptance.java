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
}
