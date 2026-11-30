# TradingView delivery queue (independent engineering slice)

The existing browser export stays unchanged. The new local SQLite delivery
queue accepts only the current strict joint-screen report with an explicitly
provided expected completed session. It preserves engine ordering, enforces
at most ten distinct issuers, and refuses preliminary/flagged evidence.
These are research watches, not qualified investment recommendations.

A dated TV-Suggestion section includes the year to avoid cross-year collisions.
Each daily snapshot is immutable. The worker makes at most one ensure-symbol
call per step, at least 60 seconds apart; rate limits and retry failures use
a persistent exponential cooldown (starting at five minutes). Denial blocks
the current batch. Old pending batches expire. Delivery requires an adapter
that verifies exact section membership and is idempotent across crashes.
No credential, broker action or private portfolio payload enters this module.

Integration contract: the authorized local research scheduler must call
Queue.enqueue(report, IST_today, expected_completed_session). An approved
TradingView MCP adapter must call Queue.step(adapter, epoch_seconds, IST_today,
expected_completed_session) periodically and implement the documented response
contract. Do not connect an unconditional add operation or scrape private
endpoints. Queue.status() provides per-symbol persisted diagnostics.

Not yet wired into the scheduler, runtime volumes or UI; no authorized MCP
server was accessible from the implementation session. The actual adapter
tool schema, permissions, end-to-end restart/429 tests, and owner-authorized
live delivery are required before enabling unattended writes. The qualification
engine must explicitly define a separate qualified publication contract before
qualified recommendations can be synchronized. This slice does not claim
live completion. Focused test command from intelligence:
python -m unittest discover -s tests -p 'test_tradingview_delivery.py' -v.
