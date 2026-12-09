# Point-in-time annual fundamentals for long-history research

The existing explicitly authorized, read-only `long-history.json` corpus supports an optional `fundamental_vintages` object. Existing price-only files continue to work. The same long-history worker, local permission gate, file identity/cache, historical membership, terminal observations and gross TRI are used. No source entitlement is created by this schema. Do not construct historical facts from today's restated series.

## Optional source contract

```json
{
  "fundamental_vintages": {
    "methodology": "PIT-ANNUAL-FACTORS-1",
    "point_in_time_attested": true,
    "rows": [
      {
        "isin": "INE002A01018",
        "period_end": "2020-03-31",
        "known_on": "2020-06-30",
        "source_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "sector": "INDUSTRIAL",
        "scope": "CONSOLIDATED",
        "units": "INR_CRORE",
        "facts": {
          "profit": 10,
          "revenue": 100,
          "cash": 12,
          "assets": 150,
          "gross_profit": 40,
          "long_debt": 20,
          "current_assets": 35,
          "current_liabilities": 20,
          "issuance": 0,
          "dividends": -2,
          "repurchases": 0
        }
      }
    ]
  }
}
```

The example is synthetic, not an issuer statement or source receipt. Each row represents a complete observed vintage for one full annual period. Missing leaves must be omitted, never synthesized as zero. Profit is consolidated net profit, cash is operating cash flow, gross profit is actual gross profit, long debt is long-term borrowings, issuance is cash proceeds from equity issuance; dividends and repurchases are signed nonpositive payments. Dates must represent original availability rather than the fiscal close date. A revision is another row with a later known-on date. Same-day duplicates are ambiguous and rejected. The sector is the contemporaneous classification for that vintage. Only exact ISINs present in the authorized historical membership are admitted. The supplied digest is an operator-attested reference, not proof that ATLAS has verified the source document bytes.

## Replay contract

At each monthly signal close, only vintages known strictly before that date are visible. The latest version replaces the entire prior period. Use the existing nine-component Piotroski formula and four-component QMJ-style adaptation; the latter needs at least 20 comparable sector/fiscal-period observations. Historical membership and the existing 127-session/turnover filters determine the denominator. At least ten evidence-eligible companies and 80% matched coverage are needed per lane. The strategy selects up to ten passing companies; the matched control holds all evidence-eligible companies. A coverage failure leaves both in cash; a valid no-match leaves the strategy in cash. No future constituent substitutions, silent missing held marks, imputed financial leaves or selection using future outcomes. Subsequent closing total-return marks, terminal proceeds, 15/30/60 bps per side, chronological windows and gross TRI comparisons are descriptive fractional-unit experiments. No real settlement, tax, canonical QMJ certification, PEAD feed, or investment-performance qualification. Missing or invalid input does not confer any clearance.

Run through the existing authorized long-history job; the analyst displays the result only for the current corpus/cache version. Tests use synthetic corpora, not live or independently verified data.
