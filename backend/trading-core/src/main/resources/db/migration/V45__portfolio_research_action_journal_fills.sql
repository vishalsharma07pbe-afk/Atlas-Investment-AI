CREATE TABLE portfolio_research_action_journal_fills (
  plan_id bigint NOT NULL,
  identity varchar(24) NOT NULL,
  journal_entry_id uuid PRIMARY KEY,
  transaction_id uuid REFERENCES portfolio_transactions(id) ON DELETE SET NULL,
  linked_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (plan_id, identity) REFERENCES portfolio_research_action_acknowledgements(plan_id, identity) ON DELETE CASCADE,
  CHECK (transaction_id IS NULL OR transaction_id=journal_entry_id)
);

CREATE INDEX portfolio_research_action_journal_fills_item_idx
  ON portfolio_research_action_journal_fills(plan_id, identity);

INSERT INTO portfolio_research_action_journal_fills(plan_id,identity,journal_entry_id,transaction_id,linked_at)
SELECT plan_id,identity,journal_transaction_id,journal_transaction_id,coalesce(journal_linked_at,acknowledged_at)
FROM portfolio_research_action_acknowledgements
WHERE journal_transaction_id IS NOT NULL;
