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

## Local worker

From the intelligence directory, run with Python 3.11+:

```sh
python -m scripts.tradingview_worker
python -m scripts.tradingview_worker --status
```

The default mode stages current strict watches in a local SQLite queue, without remote writes. The worker consumes the existing public research overview on localhost, checks both venue calendars and snapshot timestamps, and stops sending whenever the current shortlist changes or becomes unavailable. To run unattended while the machine is awake, use `--loop`. An authorized local MCP executable may be enabled explicitly with `--enable-writes --adapter /absolute/path/to/approved-bridge`. The executable receives a single JSON ensure_symbol request on stdin and returns JSON on stdout. PRESENT requires exact watchlist, section and symbol fields; RATE_LIMITED may include retry_after_seconds; RETRY and DENIED are also supported. The adapter is responsible for idempotent exact membership verification and throttling every internal MCP call. The worker never sends credentials or private portfolio data. The SQLite state defaults to ~/.atlas/tradingview.sqlite3; keep it outside the repository, and include it separately in owner backups if desired.

The actual authorized TradingView MCP tool schema and live adapter are not available in this environment. No live write or fully qualified recommendation delivery is certified. Current output is strict research watch-only, not TradingView Strong Buy or final qualification. A separate qualified publication contract must be verified against the new engine. No automatic process installation, broker access or data deletion.

Focused tests: from intelligence, run `python -m unittest discover -s tests -p 'test_tradingview*.py' -v`.
