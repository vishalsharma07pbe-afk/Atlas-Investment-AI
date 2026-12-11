package com.trading.market;

/** Exact active exchange listing for a manually recorded portfolio symbol. */
public final class PortfolioEquityIdentity {
  private PortfolioEquityIdentity() {}

  // The input row is p. A shared ISIN across two venues can resolve to the
  // NSE primary listing. Multiple rows on one venue remain ambiguous.
  public static final String JOIN = """
    LEFT JOIN LATERAL (
      WITH candidates AS (
        SELECT x.id,e.code AS exchange,x.isin,x.symbol,x.security_name,x.tick_size
        FROM instruments x JOIN exchanges e ON e.id=x.exchange_id
        WHERE upper(x.symbol)=upper(p.symbol) AND x.active AND x.series='EQ'
          AND x.listing_status='ACTIVE' AND x.instrument_type IN ('EQ','EQUITY','STOCK')
          AND e.code IN ('NSE','BSE')
      ), matches AS (
        SELECT count(*) AS n,count(DISTINCT isin) AS issuers,count(DISTINCT exchange) AS venues,
          bool_and(isin IS NOT NULL AND isin ~ '^INE[A-Z0-9]{8}[0-9]$') AS valid
        FROM candidates
      )
      SELECT c.*,CASE WHEN m.n=0 THEN 'ACTIVE_LISTING_NOT_FOUND'
        WHEN c.id IS NULL THEN 'AMBIGUOUS_OR_INCOMPLETE_LISTING'
        WHEN m.n=1 THEN 'EXACT_SYMBOL'
        ELSE 'SAME_ISIN_NSE_PRIMARY' END AS identity_basis
      FROM matches m LEFT JOIN LATERAL (
        SELECT * FROM candidates ORDER BY CASE WHEN exchange='NSE' THEN 0 ELSE 1 END,id LIMIT 1
      ) c ON m.valid AND m.issuers=1 AND m.venues=m.n
    ) i ON true
    """;
}
