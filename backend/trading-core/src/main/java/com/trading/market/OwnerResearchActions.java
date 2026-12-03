package com.trading.market;

import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

@Service
public class OwnerResearchActions {
  private final JdbcTemplate db;

  public OwnerResearchActions(JdbcTemplate db) {
    this.db = db;
  }

  static void validIdentity(String identity) {
    if (identity == null || !identity.matches("S:INE[A-Z0-9]{9}|F:[1-9][0-9]{5,8}"))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "An exact research identity is required.");
  }

  void acknowledge(UUID owner, long planId, String identity) {
    db.update("""
        INSERT INTO portfolio_research_action_acknowledgements(plan_id, identity)
        SELECT p.id, ? FROM portfolio_capital_plans p
        JOIN portfolio_research_mandates m ON m.user_id=p.user_id AND m.revision=p.mandate_revision
        WHERE p.user_id=? AND p.id=? AND m.active AND p.expires_at>clock_timestamp()
          AND p.id=(SELECT newest.id FROM portfolio_capital_plans newest
            WHERE newest.user_id=m.user_id AND newest.mandate_revision=m.revision
            ORDER BY newest.generated_at DESC,newest.id DESC LIMIT 1)
          AND EXISTS (SELECT 1 FROM jsonb_array_elements(p.plan->'research_actions') item
            WHERE item->>'identity'=? AND item->>'status'='RESEARCH_REVIEW')
        ON CONFLICT (plan_id, identity) DO NOTHING
        """, identity, owner, planId, identity);
    requireAcknowledged(owner, planId, identity, HttpStatus.CONFLICT);
  }

  private void requireAcknowledged(UUID owner, long planId, String identity, HttpStatus status) {
    boolean found = Boolean.TRUE.equals(db.queryForObject("""
        SELECT EXISTS (SELECT 1 FROM portfolio_research_action_acknowledgements a
          JOIN portfolio_capital_plans p ON p.id=a.plan_id
          WHERE p.user_id=? AND a.plan_id=? AND a.identity=?)
        """, Boolean.class, owner, planId, identity));
    if (!found) throw new ResponseStatusException(status, "Research item acknowledgement is unavailable.");
  }

  List<Map<String,Object>> recent(UUID owner) {
    return db.queryForList("""
        SELECT a.plan_id,a.identity, item->>'label' AS label,a.acknowledged_at,
          CASE WHEN linked.fill_count=1 THEN linked.single_id END AS journal_transaction_id,
          linked.transaction_date, linked.fill_count,
          CASE WHEN linked.all_entries=linked.valid_entries THEN linked.cash_amount END AS cash_amount,
          CASE WHEN linked.fill_count=0 OR linked.all_entries<>linked.valid_entries OR (item->>'amount') IS NULL THEN NULL
               WHEN linked.cash_amount < (item->>'amount')::numeric THEN 'PARTIAL_RECORDED_AMOUNT'
               WHEN linked.cash_amount > (item->>'amount')::numeric THEN 'ABOVE_RESEARCH_AMOUNT'
               ELSE 'MATCHED_RESEARCH_AMOUNT' END AS journal_amount_status,
          CASE WHEN left(a.identity,2)<>'S:' OR linked.fill_count=0 THEN NULL
               WHEN linked.all_entries<>linked.valid_entries OR linked.broker_entries=0 THEN 'GROSS_EXECUTIONS_UNVERIFIED'
               WHEN linked.broker_entries=linked.fill_count THEN 'GROSS_EXECUTIONS_MATCH'
               ELSE 'PARTIAL_GROSS_EXECUTION_MATCH' END AS broker_execution_status,
          CASE WHEN linked.fill_count=0 AND (linked.all_entries>0 OR a.journal_linked_at IS NOT NULL) THEN 'JOURNAL_ENTRY_REMOVED'
               WHEN linked.fill_count<linked.all_entries THEN 'JOURNAL_PARTIAL_REMOVAL'
               WHEN linked.fill_count<>linked.valid_entries THEN 'JOURNAL_AMOUNT_UNRECONCILED'
               WHEN linked.fill_count>0 THEN 'OWNER_JOURNAL_LINKED'
               ELSE 'REVIEWED' END AS status
        FROM portfolio_research_action_acknowledgements a
        JOIN portfolio_capital_plans p ON p.id=a.plan_id
        CROSS JOIN LATERAL jsonb_array_elements(p.plan->'research_actions') item
        CROSS JOIN LATERAL (
          SELECT count(*) AS all_entries, count(tx.id) AS fill_count,
            count(tx.id) FILTER (WHERE
            """ + ELIGIBLE_JOURNAL + """
            ) AS valid_entries, count(tx.id) FILTER (WHERE
            """ + MATCHED_BROKER_GROSS + """
            ) AS broker_entries, min(tx.id::text)::uuid AS single_id,
            max(tx.transaction_date) AS transaction_date, sum(tx.cash_amount) AS cash_amount
          FROM portfolio_research_action_journal_fills f
          LEFT JOIN portfolio_transactions tx ON tx.id=f.transaction_id AND tx.user_id=p.user_id
          WHERE f.plan_id=a.plan_id AND f.identity=a.identity
        ) linked
        WHERE p.user_id=? AND item->>'identity'=a.identity
        ORDER BY a.acknowledged_at DESC,a.plan_id DESC,a.identity LIMIT 20
        """, owner);
  }

  // A record of what the owner entered in the journal, independent of plan validity today.
  // The same transaction can only be associated with one research item.
  static final String ELIGIBLE_JOURNAL = """
      tx.user_id=p.user_id AND tx.transaction_type='BUY'
      AND tx.asset_type=CASE WHEN LEFT(a.identity,2)='S:' THEN 'EQUITY' ELSE 'MUTUAL_FUND' END
      AND tx.symbol=SUBSTRING(a.identity FROM 3)
      AND tx.quantity>0 AND tx.unit_price>0 AND tx.cash_amount>0
      AND ABS(tx.quantity*tx.unit_price-tx.cash_amount)<=0.01
      AND tx.created_at>=a.acknowledged_at
      AND tx.transaction_date>=(a.acknowledged_at AT TIME ZONE 'Asia/Kolkata')::date
      AND tx.transaction_date<=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date
      """;

  // Historical reports have no execution timestamp or journal ID. Match only
  // unique, independently reported gross fingerprints; identical fills remain ambiguous.
  private static final String MATCHED_BROKER_GROSS = """
      tx.asset_type='EQUITY' AND EXISTS (
        SELECT 1 FROM portfolio_broker_execution_days d
        WHERE d.user_id=tx.user_id AND d.trade_date=tx.transaction_date AND d.conflict_digest IS NULL
        AND 1=(SELECT count(*) FROM portfolio_broker_equity_executions b
          WHERE b.user_id=d.user_id AND b.trade_date=d.trade_date AND b.isin=tx.symbol
            AND b.trade_side=tx.transaction_type AND b.quantity=tx.quantity AND b.price=tx.unit_price AND b.gross=tx.cash_amount)
      ) AND NOT EXISTS (
        SELECT 1 FROM portfolio_transactions duplicate WHERE duplicate.user_id=tx.user_id
          AND duplicate.transaction_date=tx.transaction_date AND duplicate.id<>tx.id
          AND duplicate.asset_type=tx.asset_type AND duplicate.symbol=tx.symbol
          AND duplicate.transaction_type=tx.transaction_type AND duplicate.quantity=tx.quantity
          AND duplicate.unit_price=tx.unit_price AND duplicate.cash_amount=tx.cash_amount
      )
      """;

  public List<Map<String,Object>> journalOptions(UUID owner, long planId, String identity) {
    validIdentity(identity);
    requireAcknowledged(owner, planId, identity, HttpStatus.NOT_FOUND);
    return db.queryForList("""
        SELECT tx.id,tx.transaction_date,tx.quantity,tx.cash_amount
        FROM portfolio_research_action_acknowledgements a
        JOIN portfolio_capital_plans p ON p.id=a.plan_id
        JOIN portfolio_transactions tx ON
        """ + ELIGIBLE_JOURNAL + """
        WHERE p.user_id=? AND a.plan_id=? AND a.identity=?
          AND NOT EXISTS (SELECT 1 FROM portfolio_research_action_journal_fills f
            WHERE f.journal_entry_id=tx.id)
        ORDER BY tx.transaction_date DESC,tx.created_at DESC,tx.id LIMIT 10
        """, owner, planId, identity);
  }

  public void linkJournal(UUID owner, long planId, String identity, UUID journalId) {
    validIdentity(identity);
    if (journalId == null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Journal entry is required.");
    requireAcknowledged(owner, planId, identity, HttpStatus.NOT_FOUND);
    try {
      int changed = db.update("""
          INSERT INTO portfolio_research_action_journal_fills(plan_id,identity,journal_entry_id,transaction_id)
          SELECT a.plan_id,a.identity,tx.id,tx.id
          FROM portfolio_research_action_acknowledgements a
          JOIN portfolio_capital_plans p ON p.id=a.plan_id
          JOIN portfolio_transactions tx ON
          """ + ELIGIBLE_JOURNAL + """
          WHERE p.user_id=? AND a.plan_id=? AND a.identity=? AND tx.id=?
          ON CONFLICT (journal_entry_id) DO NOTHING
          """, owner, planId, identity, journalId);
      if (changed == 1) return;
      boolean alreadyLinked = Boolean.TRUE.equals(db.queryForObject("""
          SELECT EXISTS (SELECT 1 FROM portfolio_research_action_journal_fills f
            JOIN portfolio_capital_plans p ON p.id=f.plan_id
            WHERE p.user_id=? AND f.plan_id=? AND f.identity=? AND f.transaction_id=?)
          """, Boolean.class, owner, planId, identity, journalId));
      if (alreadyLinked) return;
    } catch (DataIntegrityViolationException conflict) {
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Journal entry changed while linking.");
    }
    throw new ResponseStatusException(HttpStatus.CONFLICT, "Journal entry does not match this research item.");
  }
}
