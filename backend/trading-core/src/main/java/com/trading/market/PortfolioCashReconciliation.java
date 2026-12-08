package com.trading.market;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.sql.Timestamp;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;

/** Rolling local journal from an owner-confirmed end-of-day cash balance. */
final class PortfolioCashReconciliation {
  static final String VERSION = "OWNER-CASH-JOURNAL-2";
  private static final int LIMIT = 5000;
  private static final Set<String> IN = Set.of("DEPOSIT","DIVIDEND","SELL");
  private static final Set<String> OUT = Set.of("WITHDRAWAL","FEE","BUY");
  private PortfolioCashReconciliation() {}

  record Result(String methodology, String status, long availableCash, BigDecimal journalMovement,
                int reviewedEntries, String anchorDate) {
    boolean usable() { return status.equals("OWNER_ANCHOR_PLUS_JOURNAL"); }
  }

  static String revision(JdbcTemplate db, UUID owner, LocalDate anchor) {
    return VERSION + ":" + db.queryForObject("""
      SELECT md5(coalesce(string_agg(jsonb_build_array(id,transaction_date,transaction_type,
        asset_type,symbol,cash_amount,source_code,source_reference,created_at)::text,',' ORDER BY id),''))
      FROM (SELECT id,transaction_date,transaction_type,asset_type,symbol,cash_amount,source_code,source_reference,created_at
        FROM portfolio_transactions
        WHERE user_id=? AND transaction_date>=? ORDER BY id LIMIT 5001) recorded
      """, String.class, owner, anchor);
  }

  static Result collect(JdbcTemplate db, UUID owner, CapitalMandate mandate, LocalDate today, Timestamp confirmedAt) {
    if (mandate.cashDate() == null) return withheld("CASH_ANCHOR_INVALID", null, 0);
    Boolean ambiguous = db.queryForObject("""
      SELECT EXISTS(SELECT 1 FROM portfolio_transactions
        WHERE user_id=? AND transaction_date=? AND created_at>?)
      """, Boolean.class, owner, mandate.cashDate(), confirmedAt);
    if (Boolean.TRUE.equals(ambiguous))
      return withheld("CASH_ANCHOR_DAY_ACTIVITY", mandate.cashDate(), 0);
    var movements = db.queryForList("""
      SELECT transaction_date,transaction_type,asset_type,symbol,cash_amount,source_code,source_reference
      FROM portfolio_transactions WHERE user_id=? AND transaction_date>?
      ORDER BY transaction_date,id LIMIT 5001
      """, owner, mandate.cashDate());
    return assess(mandate, movements, today);
  }

  static Result assess(CapitalMandate mandate, List<Map<String,Object>> movements, LocalDate today) {
    var anchor = mandate.cashDate();
    if (anchor == null || anchor.isAfter(today) || anchor.isBefore(today.minusDays(7)))
      return withheld("CASH_ANCHOR_INVALID", anchor, 0);
    if (movements.size() > LIMIT) return withheld("CASH_JOURNAL_LIMIT", anchor, movements.size());
    var deltas = new TreeMap<LocalDate, BigDecimal>();
    var references = new HashSet<List<String>>();
    var unreferenced = new HashSet<List<String>>();
    var pendingCredits = BigDecimal.ZERO;
    for (var row : movements) {
      var rawDate = row.get("transaction_date");
      LocalDate day = rawDate instanceof java.sql.Date d ? d.toLocalDate() :
          rawDate instanceof LocalDate d ? d : null;
      String type = String.valueOf(row.get("transaction_type"));
      String asset = String.valueOf(row.get("asset_type"));
      boolean security = asset.equals("EQUITY") || asset.equals("MUTUAL_FUND");
      if (day == null || !day.isAfter(anchor) || day.isAfter(today)
          || !(row.get("cash_amount") instanceof BigDecimal amount) || amount.signum() <= 0
          || (!IN.contains(type) && !OUT.contains(type))
          || ((type.equals("BUY") || type.equals("SELL") || type.equals("DIVIDEND")) && !security)
          || ((type.equals("DEPOSIT") || type.equals("WITHDRAWAL")) && !asset.equals("CASH")))
        return withheld("CASH_JOURNAL_INVALID", anchor, movements.size());
      String source = String.valueOf(row.get("source_code"));
      var reference = row.get("source_reference");
      boolean unique = reference instanceof String ref && !ref.isBlank()
          ? references.add(List.of(source, ref.trim()))
          : unreferenced.add(List.of(day.toString(), type, asset, String.valueOf(row.get("symbol")),
                                     amount.stripTrailingZeros().toPlainString()));
      if (!unique) return withheld("CASH_JOURNAL_AMBIGUOUS", anchor, movements.size());
      if (IN.contains(type)) pendingCredits = pendingCredits.add(amount);
      deltas.merge(day, IN.contains(type) ? amount : amount.negate(), BigDecimal::add);
    }
    var opening = BigDecimal.valueOf(mandate.cash());
    var balance = opening;
    for (var delta : deltas.values()) {
      balance = balance.add(delta);
      if (balance.signum() < 0) return withheld("CASH_JOURNAL_NEGATIVE", anchor, movements.size());
    }
    // Until separately confirmed, reported credits cannot replenish settled sizing cash.
    var settled = balance.subtract(pendingCredits);
    if (settled.signum() < 0) return withheld("CASH_CREDIT_SETTLEMENT_UNVERIFIED", anchor, movements.size());
    long available = settled.setScale(0, RoundingMode.DOWN).longValueExact();
    return new Result(VERSION, "OWNER_ANCHOR_PLUS_JOURNAL", available, balance.subtract(opening),
        movements.size(), anchor.toString());
  }

  private static Result withheld(String reason, LocalDate anchor, int count) {
    return new Result(VERSION, reason, 0, null, count, anchor == null ? null : anchor.toString());
  }
}
