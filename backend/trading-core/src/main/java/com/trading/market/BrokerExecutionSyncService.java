package com.trading.market;

import java.sql.Date;
import java.time.LocalDate;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

/** Acquires gross execution evidence only for recent days with a linked equity journal entry. */
@Service
public class BrokerExecutionSyncService {
  private final JdbcTemplate db;
  private final PortfolioBrokerExecutions executions;
  @Value("${atlas.broker.executions.enabled:true}") boolean enabled;

  public BrokerExecutionSyncService(JdbcTemplate db, PortfolioBrokerExecutions executions) {
    this.db = db;
    this.executions = executions;
  }

  // The same exact journal/identity/amount predicate also controls which broker
  // fills the decision view can reconcile. Completing a day removes it from
  // this queue, even when the provider reports an empty day or a conflict.
  static final String MISSING_DAYS = """
      SELECT DISTINCT tx.transaction_date FROM portfolio_capital_plans p
      JOIN portfolio_research_action_acknowledgements a ON a.plan_id=p.id
      JOIN portfolio_research_action_journal_fills f ON f.plan_id=a.plan_id AND f.identity=a.identity
      JOIN portfolio_transactions tx ON tx.id=f.transaction_id
      WHERE p.user_id=s.user_id AND left(a.identity,2)='S:'
        AND tx.transaction_date < (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date
        AND tx.transaction_date >= (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date-30
        AND NOT EXISTS(SELECT 1 FROM portfolio_broker_execution_days d
          WHERE d.user_id=p.user_id AND d.trade_date=tx.transaction_date)
        AND
      """ + OwnerResearchActions.ELIGIBLE_JOURNAL;

  public Map<String,Object> preference(UUID owner, boolean optIn) {
    db.update("""
        INSERT INTO portfolio_broker_execution_sync(user_id,enabled) VALUES (?,?)
        ON CONFLICT(user_id) DO UPDATE SET enabled=EXCLUDED.enabled,status='PENDING',
          claim_id=NULL,claim_date=NULL,lease_until=NULL,next_attempt_at=now(),failures=0,error_code=NULL
        WHERE portfolio_broker_execution_sync.enabled IS DISTINCT FROM EXCLUDED.enabled
        """, owner,optIn);
    return status(owner);
  }

  public Map<String,Object> status(UUID owner) {
    return db.queryForMap("""
        SELECT coalesce(s.enabled,false) AS enabled,
          CASE WHEN NOT coalesce(s.enabled,false) THEN 'DISABLED'
            WHEN NOT ? THEN 'SCHEDULER_DISABLED'
            WHEN b.user_id IS NULL THEN 'TOKEN_REQUIRED'
            WHEN b.token_expires_at<=clock_timestamp() THEN 'TOKEN_EXPIRED'
            WHEN s.publisher_retry_at>clock_timestamp() THEN 'PUBLISHER_COOLDOWN'
            WHEN s.status='RUNNING' AND s.lease_until>clock_timestamp() THEN 'RUNNING'
            WHEN s.credential_updated_at=b.updated_at AND s.status IN ('REAUTH_REQUIRED','ACCESS_REJECTED','REVIEW_REQUIRED')
              THEN s.status
            WHEN NOT EXISTS(""" + MISSING_DAYS + """
              ) THEN 'NO_PENDING_LINKED_DATES'
            WHEN s.status='RETRY' AND s.credential_updated_at=b.updated_at THEN 'RETRY'
            ELSE 'PENDING' END AS status,
          s.last_attempt_at,s.last_success_at,greatest(s.next_attempt_at,s.publisher_retry_at) AS next_attempt_at
        FROM atlas_users u LEFT JOIN portfolio_broker_execution_sync s ON s.user_id=u.id
        LEFT JOIN broker_credentials b ON b.user_id=u.id AND b.broker_name='UPSTOX'
        WHERE u.id=?
        """, enabled, owner);
  }

  @Scheduled(initialDelayString="${atlas.broker.executions.initial-ms:55000}",
             fixedDelayString="${atlas.broker.executions.poll-ms:60000}")
  public void scheduled() { if (enabled) runOne(); }

  public boolean runOne() {
    UUID claim = UUID.randomUUID();
    var candidates = db.queryForList("""
        WITH due AS (
          SELECT s.user_id,b.updated_at AS credential_version,pending.transaction_date
          FROM portfolio_broker_execution_sync s JOIN broker_credentials b
            ON b.user_id=s.user_id AND b.broker_name='UPSTOX'
          JOIN LATERAL (""" + MISSING_DAYS + """
            ORDER BY tx.transaction_date LIMIT 1) pending ON true
          WHERE s.enabled AND b.token_expires_at>clock_timestamp()
            AND (s.publisher_retry_at IS NULL OR s.publisher_retry_at<=clock_timestamp())
            AND (s.status<>'RUNNING' OR s.lease_until<=clock_timestamp())
            AND (s.credential_updated_at IS DISTINCT FROM b.updated_at OR (
              s.status NOT IN ('REAUTH_REQUIRED','ACCESS_REJECTED','REVIEW_REQUIRED') AND s.next_attempt_at<=clock_timestamp()))
          ORDER BY s.next_attempt_at,s.user_id LIMIT 1 FOR UPDATE OF s SKIP LOCKED
        )
        UPDATE portfolio_broker_execution_sync s SET status='RUNNING',claim_id=?,claim_date=due.transaction_date,
          lease_until=clock_timestamp()+interval '5 minutes',last_attempt_at=clock_timestamp(),
          failures=CASE WHEN s.credential_updated_at IS DISTINCT FROM due.credential_version THEN 0 ELSE s.failures END,
          credential_updated_at=due.credential_version,error_code=NULL
        FROM due WHERE s.user_id=due.user_id RETURNING s.user_id,s.claim_date
        """, claim);
    if (candidates.isEmpty()) return false;
    var selected = candidates.getFirst();
    UUID owner = (UUID) selected.get("user_id");
    Object claimedDate = selected.get("claim_date");
    LocalDate day = claimedDate instanceof Date sqlDay ? sqlDay.toLocalDate() : (LocalDate) claimedDate;
    String state = "RETRY", error = null;
    long publisherWait = 0;
    try {
      String result = executions.importClaimedDay(owner,day,claim);
      if ("BROKER_EXECUTIONS_IMPORTED".equals(result) || "BROKER_EXECUTIONS_CURRENT".equals(result)) state = "SUCCESS";
      else if ("BROKER_ACCOUNT_MISMATCH".equals(result) || "BROKER_STATEMENT_CONFLICT".equals(result)) {
        state = "REVIEW_REQUIRED";
        error = result;
      }
    } catch (FeedHttp.ProviderHttpException ex) {
      state = switch (ex.status()) { case 401 -> "REAUTH_REQUIRED"; case 403 -> "ACCESS_REJECTED"; default -> "RETRY"; };
      error = ex.reason();
      publisherWait = ex.retryAfterSeconds();
      if (ex.status() == 429) publisherWait = Math.max(300,publisherWait);
    } catch (Exception ex) {
      error = "BROKER_EXECUTION_EVIDENCE_UNAVAILABLE";
      if (ex instanceof InterruptedException) Thread.currentThread().interrupt();
    }
    db.update("""
        UPDATE portfolio_broker_execution_sync SET status=?,error_code=?,claim_id=NULL,claim_date=NULL,lease_until=NULL,
          last_success_at=CASE WHEN ?='SUCCESS' THEN clock_timestamp() ELSE last_success_at END,
          next_attempt_at=clock_timestamp()+CASE WHEN ?='SUCCESS' THEN interval '15 minutes'
            ELSE least(21600,300*power(2,least(failures,6)))*interval '1 second' END,
          publisher_retry_at=greatest(publisher_retry_at,clock_timestamp()+(?*interval '1 second')),
          failures=CASE WHEN ?='SUCCESS' THEN 0 ELSE least(failures+1,100) END
        WHERE user_id=? AND enabled AND claim_id=?
        """, state,error,state,state,publisherWait,state,owner,claim);
    return true;
  }
}
