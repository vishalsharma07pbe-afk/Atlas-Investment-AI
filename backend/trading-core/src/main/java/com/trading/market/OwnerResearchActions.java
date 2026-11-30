package com.trading.market;

import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.dao.DuplicateKeyException;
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
          tx.id AS journal_transaction_id,tx.transaction_date,tx.cash_amount,
          CASE WHEN tx.id IS NULL OR (item->>'amount') IS NULL OR ABS(tx.quantity*tx.unit_price-tx.cash_amount)>0.01 THEN NULL
               WHEN tx.cash_amount < (item->>'amount')::numeric THEN 'PARTIAL_RECORDED_AMOUNT'
               WHEN tx.cash_amount > (item->>'amount')::numeric THEN 'ABOVE_RESEARCH_AMOUNT'
               ELSE 'MATCHED_RESEARCH_AMOUNT' END AS journal_amount_status,
          CASE WHEN tx.id IS NOT NULL AND ABS(tx.quantity*tx.unit_price-tx.cash_amount)>0.01 THEN 'JOURNAL_AMOUNT_UNRECONCILED'
               WHEN tx.id IS NOT NULL THEN 'OWNER_JOURNAL_LINKED'
               WHEN a.journal_linked_at IS NOT NULL THEN 'JOURNAL_ENTRY_REMOVED'
               ELSE 'REVIEWED' END AS status
        FROM portfolio_research_action_acknowledgements a
        JOIN portfolio_capital_plans p ON p.id=a.plan_id
        CROSS JOIN LATERAL jsonb_array_elements(p.plan->'research_actions') item
        LEFT JOIN portfolio_transactions tx ON tx.id=a.journal_transaction_id AND tx.user_id=p.user_id
        WHERE p.user_id=? AND item->>'identity'=a.identity
        ORDER BY a.acknowledged_at DESC,a.plan_id DESC,a.identity LIMIT 20
        """, owner);
  }

  // A record of what the owner entered in the journal, independent of plan validity today.
  // The same transaction can only be associated with one research item.
  private static final String ELIGIBLE_JOURNAL = """
      tx.user_id=p.user_id AND tx.transaction_type='BUY'
      AND tx.asset_type=CASE WHEN LEFT(a.identity,2)='S:' THEN 'EQUITY' ELSE 'MUTUAL_FUND' END
      AND tx.symbol=SUBSTRING(a.identity FROM 3)
      AND tx.quantity>0 AND tx.unit_price>0 AND tx.cash_amount>0
      AND ABS(tx.quantity*tx.unit_price-tx.cash_amount)<=0.01
      AND tx.created_at>=a.acknowledged_at
      AND tx.transaction_date>=(a.acknowledged_at AT TIME ZONE 'Asia/Kolkata')::date
      AND tx.transaction_date<=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date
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
        WHERE p.user_id=? AND a.plan_id=? AND a.identity=? AND a.journal_linked_at IS NULL
          AND NOT EXISTS (SELECT 1 FROM portfolio_research_action_acknowledgements other
            WHERE other.journal_transaction_id=tx.id)
        ORDER BY tx.transaction_date DESC,tx.created_at DESC,tx.id LIMIT 10
        """, owner, planId, identity);
  }

  public void linkJournal(UUID owner, long planId, String identity, UUID journalId) {
    validIdentity(identity);
    if (journalId == null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Journal entry is required.");
    requireAcknowledged(owner, planId, identity, HttpStatus.NOT_FOUND);
    try {
      int changed = db.update("""
          UPDATE portfolio_research_action_acknowledgements a
          SET journal_transaction_id=tx.id,journal_linked_at=coalesce(a.journal_linked_at,clock_timestamp())
          FROM portfolio_capital_plans p, portfolio_transactions tx
          WHERE p.id=a.plan_id AND p.user_id=? AND a.plan_id=? AND a.identity=? AND tx.id=?
            AND (a.journal_linked_at IS NULL OR a.journal_transaction_id=tx.id) AND
          """ + ELIGIBLE_JOURNAL, owner, planId, identity, journalId);
      if (changed == 1) return;
    } catch (DuplicateKeyException conflict) {
      throw new ResponseStatusException(HttpStatus.CONFLICT, "Journal entry is already linked.");
    }
    throw new ResponseStatusException(HttpStatus.CONFLICT, "Journal entry does not match this research item.");
  }
}
