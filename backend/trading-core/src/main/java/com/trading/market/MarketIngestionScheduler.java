package com.trading.market;

import com.trading.data.DataImportService;
import java.security.MessageDigest;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Durable, fenced processing of existing authorized local market artifacts.
 * A claim is committed before work; the import and successful completion share
 * a transaction and row lock. A stopped process releases that lock, allowing
 * expired claims to be reclaimed without replaying a completed artifact. */
@Service public class MarketIngestionScheduler {
 private final JdbcTemplate jdbc;private final DataImportService importer;
 private final TransactionTemplate transactions;
 @Value("${atlas.market.scheduler.enabled:false}") boolean enabled;
 @Value("${atlas.market.scheduler.max-attempts:5}") int maxAttempts;
 @Value("${atlas.market.scheduler.base-backoff-seconds:30}") long base;
 @Value("${atlas.market.scheduler.max-backoff-seconds:3600}") long cap;
 public MarketIngestionScheduler(JdbcTemplate jdbc,DataImportService importer,TransactionTemplate transactions){
  this.jdbc=jdbc;this.importer=importer;this.transactions=transactions;
 }
 public static long backoffSeconds(int attempt,long base,long cap){if(attempt<1||base<1||cap<1)throw new IllegalArgumentException();long v=base;for(int i=1;i<attempt;i++)v=v>cap/2?cap:Math.min(cap,v*2);return Math.min(v,cap);}
 @Scheduled(fixedDelayString="${atlas.market.scheduler.poll-ms:60000}")
 public void poll(){
  if(!enabled)return;
  // Never steal a row locked by a live import, even after the lease interval.
  jdbc.update("""
    WITH expired AS (SELECT id FROM market_ingestion_queue
      WHERE state='RUNNING' AND (locked_at IS NULL OR locked_at<=now()-interval '30 minutes')
        AND attempts>=? ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 20)
    UPDATE market_ingestion_queue q SET state='FAILED',locked_at=NULL,last_error='IMPORT_INTERRUPTED_MAX_ATTEMPTS',
      completed_at=now() FROM expired e WHERE q.id=e.id
    """,Math.max(1,maxAttempts));
  jdbc.update("""
    UPDATE market_worker_executions e SET status='FAILED',finished_at=now(),error_message='IMPORT_INTERRUPTED_MAX_ATTEMPTS'
    FROM market_ingestion_queue q WHERE e.queue_id=q.id AND e.status='RUNNING' AND q.state='FAILED'
    """);
  for(int i=0;i<20;i++){
   List<Map<String,Object>> rows=jdbc.queryForList("""
     UPDATE market_ingestion_queue q SET state='RUNNING',locked_at=now(),attempts=attempts+1
     WHERE id=(SELECT id FROM market_ingestion_queue
       WHERE attempts<? AND ((state IN ('PENDING','RETRY') AND next_attempt_at<=now())
         OR (state='RUNNING' AND (locked_at IS NULL OR locked_at<=now()-interval '30 minutes')))
       ORDER BY next_attempt_at,id FOR UPDATE SKIP LOCKED LIMIT 1)
     RETURNING id,attempts,job_type
     """,Math.max(1,maxAttempts));
   if(rows.isEmpty())break;
   var row=rows.getFirst();long id=((Number)row.get("id")).longValue();int attempt=((Number)row.get("attempts")).intValue();
   String type=(String)row.get("job_type");
   jdbc.update("""
     UPDATE market_worker_executions SET status='FAILED',finished_at=now(),error_message='IMPORT_INTERRUPTED'
     WHERE queue_id=? AND status='RUNNING' AND attempt<?
     """,id,attempt);
   try{
    transactions.executeWithoutResult(tx->{
     var locked=jdbc.queryForList("""
       SELECT artifact_name,artifact_sha256,csv_payload,exchange_code
       FROM market_ingestion_queue WHERE id=? AND state='RUNNING' AND attempts=? FOR UPDATE
       """,id,attempt);
     if(locked.size()!=1)return;
     var artifact=locked.getFirst();byte[] bytes=(byte[])artifact.get("csv_payload");
     verifyArtifact(bytes,(String)artifact.get("artifact_sha256"),(String)artifact.get("exchange_code"));
     // Historical files are not live market requests. Validate each candle's
     // own session in the importer instead of delaying work on today's holiday.
     importer.importCsv(type,(String)artifact.get("artifact_name"),bytes);
     jdbc.update("""
       INSERT INTO market_worker_executions(queue_id,job_name,status,attempt,finished_at)
       VALUES (?,?,'SUCCESS',?,now())
       """,id,type,attempt);
     if(jdbc.update("""
       UPDATE market_ingestion_queue SET state='SUCCESS',completed_at=now(),locked_at=NULL,last_error=NULL,csv_payload=''::bytea
       WHERE id=? AND state='RUNNING' AND attempts=?
       """,id,attempt)!=1)throw new IllegalStateException("IMPORT_CLAIM_LOST");
    });
   }catch(Exception ex){
    boolean terminal=attempt>=Math.max(1,maxAttempts);
    long delay=backoffSeconds(attempt,base,cap);
    // Do not persist arbitrary parser, database or artifact text here.
    String reason=ex instanceof com.trading.data.ImportRejectedException?"IMPORT_ARTIFACT_REJECTED":"IMPORT_EXECUTION_FAILED";
    transactions.executeWithoutResult(tx->{
     if(jdbc.update("""
       UPDATE market_ingestion_queue SET state=?,locked_at=NULL,last_error=?,next_attempt_at=now()+(? * interval '1 second'),
       completed_at=CASE WHEN ? THEN now() ELSE NULL END WHERE id=? AND state='RUNNING' AND attempts=?
       """,terminal?"FAILED":"RETRY",reason,delay,terminal,id,attempt)==1)
       jdbc.update("""
         INSERT INTO market_worker_executions(queue_id,job_name,status,attempt,error_message,finished_at)
         VALUES (?,?,?,?,?,now())
         """,id,type,terminal?"FAILED":"RETRY",attempt,reason);
    });
   }
  }
 }
 static void verifyArtifact(byte[] bytes,String expected,String exchange){
  try{
   if(bytes==null||bytes.length==0||bytes.length>5_000_000||!Set.of("NSE","BSE").contains(exchange)
       ||!HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes)).equals(expected))
     throw new com.trading.data.ImportRejectedException("Queued artifact integrity failed");
   // All three queued schemas place exchange in the first column. The existing
   // strict CSV parser handles the full format and rejects malformed rows.
   String text=new String(bytes,java.nio.charset.StandardCharsets.UTF_8).replace("\r\n","\n").replace('\r','\n');
   String[] lines=text.split("\n",-1);
   for(int i=1;i<lines.length;i++)if(!lines[i].isBlank()&&!lines[i].split(",",2)[0].trim().equalsIgnoreCase(exchange))
     throw new com.trading.data.ImportRejectedException("Queued artifact venue mismatch");
  }catch(java.security.NoSuchAlgorithmException ex){throw new IllegalStateException("IMPORT_DIGEST_UNAVAILABLE",ex);}
 }
}
