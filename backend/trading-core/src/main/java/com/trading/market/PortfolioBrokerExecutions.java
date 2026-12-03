package com.trading.market;

import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDate;
import java.util.HexFormat;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/** Owner-authorized, gross executions from a complete broker statement day. */
@Service
public class PortfolioBrokerExecutions {
  private final JdbcTemplate db;
  private final UpstoxFeedService upstox;
  private final TransactionTemplate transactions;

  public PortfolioBrokerExecutions(JdbcTemplate db, UpstoxFeedService upstox,
                                   PlatformTransactionManager manager) {
    this.db=db;
    this.upstox=upstox;
    this.transactions=new TransactionTemplate(manager);
  }

  public Map<String,Object> importDay(UUID owner, LocalDate day) throws Exception {
    var receipt = fetch(owner,day);
    return transactions.execute(ignored -> persist(owner,day,receipt));
  }

  public Map<String,Object> compareRealisedDay(UUID owner, LocalDate day) throws Exception {
    var report = upstox.readRealizedEquity(owner,day);
    String account = digest(owner+"|UPSTOX|"+report.account());
    var totals = new HashMap<String,GrossSale>();
    BigDecimal cost=BigDecimal.ZERO,proceeds=BigDecimal.ZERO;
    for(var lot:report.lines()) {
      totals.merge(lot.isin(),new GrossSale(lot.quantity(),lot.grossProceeds()),GrossSale::plus);
      cost=cost.add(lot.grossCost());
      proceeds=proceeds.add(lot.grossProceeds());
    }
    var stored = db.queryForList("""
        SELECT d.trade_date,b.isin,sum(b.quantity) AS quantity,sum(b.gross) AS gross
        FROM portfolio_broker_execution_accounts a JOIN portfolio_broker_execution_days d ON d.user_id=a.user_id
        LEFT JOIN portfolio_broker_equity_executions b ON b.user_id=d.user_id AND b.trade_date=d.trade_date
          AND b.trade_side='SELL'
        WHERE a.user_id=? AND a.account_digest=? AND d.trade_date=? AND d.conflict_digest IS NULL
        GROUP BY d.trade_date,b.isin
        """, owner,account,day);
    int compared=0,matches=0;
    for(var row:stored) {
      if (!(row.get("isin") instanceof String isin)) continue;
      compared++;
      var reported=totals.get(isin);
      if (reported!=null && reported.quantity().compareTo((BigDecimal)row.get("quantity"))==0
          && reported.proceeds().compareTo((BigDecimal)row.get("gross"))==0) matches++;
    }
    String comparison=stored.isEmpty()?"EXECUTION_EVIDENCE_REQUIRED":
        matches==compared && matches==totals.size()?"GROSS_EXECUTION_SALES_MATCH":"GROSS_EXECUTION_SALES_DIFFER";
    return Map.ofEntries(Map.entry("status",report.lines().isEmpty()?"BROKER_REALISED_EQUITY_EMPTY":"BROKER_REALISED_EQUITY_REPORTED"),
        Map.entry("report_date",day),Map.entry("currency","INR"),Map.entry("reported_rows",report.lines().size()),
        Map.entry("reported_cost",cost),Map.entry("reported_proceeds",proceeds),Map.entry("reported_gross_gain",proceeds.subtract(cost)),
        Map.entry("execution_comparison",comparison),Map.entry("matched_sale_groups",matches),
        Map.entry("settlement_verified",false),Map.entry("tax_basis_verified",false));
  }

  private record GrossSale(BigDecimal quantity,BigDecimal proceeds) {
    GrossSale plus(GrossSale other) { return new GrossSale(quantity.add(other.quantity),proceeds.add(other.proceeds)); }
  }

  String importClaimedDay(UUID owner, LocalDate day, UUID claim) throws Exception {
    if (!validClaim(owner,day,claim,false)) return "CLAIM_WITHDRAWN";
    var receipt = fetch(owner,day);
    return transactions.execute(ignored -> {
      if (!validClaim(owner,day,claim,true)) return "CLAIM_WITHDRAWN";
      return (String)persist(owner,day,receipt).get("status");
    });
  }

  private boolean validClaim(UUID owner, LocalDate day, UUID claim, boolean lock) {
    // The owner may revoke consent or replace the credential during HTTP IO.
    // Fence publication under both persisted rows before accepting a receipt.
    return !db.queryForList("""
        SELECT s.user_id FROM portfolio_broker_execution_sync s JOIN broker_credentials b
          ON b.user_id=s.user_id AND b.broker_name='UPSTOX'
        WHERE s.user_id=? AND s.enabled AND s.status='RUNNING' AND s.claim_id=? AND s.claim_date=?
          AND s.lease_until>clock_timestamp() AND b.token_expires_at>clock_timestamp()
          AND s.credential_updated_at=b.updated_at
          AND EXISTS (SELECT 1 FROM (""" + BrokerExecutionSyncService.MISSING_DAYS + """
            ) pending WHERE pending.transaction_date=s.claim_date)
        """ + (lock ? "FOR UPDATE OF s,b" : ""), UUID.class, owner,claim,day).isEmpty();
  }

  private record Receipt(String account, String digest, List<BrokerFillComparison.Execution> rows) {}

  private Receipt fetch(UUID owner, LocalDate day) throws Exception {
    // Fetch, bound and validate every page before taking a database lock.
    var report=upstox.readEquityExecutions(owner,day);
    String account=digest(owner+"|UPSTOX|"+report.account());
    var rows=report.fills();
    var normalized=new StringBuilder("UPSTOX_EQ_GROSS_V1\n").append(day).append('\n');
    for (var fill:rows) {
      normalized.append(fill.venue()).append('|').append(fill.id()).append('|')
          .append(fill.isin()).append('|').append(fill.side()).append('|')
          .append(number(fill.quantity())).append('|').append(number(fill.price())).append('|')
          .append(number(fill.gross())).append('\n');
    }
    return new Receipt(account,digest(account+"|"+normalized),rows);
  }

  private Map<String,Object> persist(UUID owner,LocalDate day,Receipt evidence) {
    String account=evidence.account(),receipt=evidence.digest();
    var rows=evidence.rows();
    db.update("""
        INSERT INTO portfolio_broker_execution_accounts(user_id,account_digest) VALUES (?,?)
        ON CONFLICT (user_id) DO NOTHING
        """,owner,account);
    String existingAccount=db.queryForObject("""
        SELECT account_digest FROM portfolio_broker_execution_accounts WHERE user_id=? FOR UPDATE
        """,String.class,owner);
    if (!account.equals(existingAccount)) return result("BROKER_ACCOUNT_MISMATCH",day,0);

    var saved=db.queryForList("""
        SELECT receipt_digest,conflict_digest,execution_count FROM portfolio_broker_execution_days
        WHERE user_id=? AND trade_date=?
        """,owner,day);
    if (!saved.isEmpty()) {
      var prior=saved.getFirst();
      if (prior.get("conflict_digest")!=null) return result("BROKER_STATEMENT_CONFLICT",day,0);
      if (receipt.equals(prior.get("receipt_digest")))
        return result("BROKER_EXECUTIONS_CURRENT",day,((Number) prior.get("execution_count")).intValue());
      db.update("""
          UPDATE portfolio_broker_execution_days SET conflict_digest=? WHERE user_id=? AND trade_date=?
          """,receipt,owner,day);
      return result("BROKER_STATEMENT_CONFLICT",day,0);
    }

    db.update("""
        INSERT INTO portfolio_broker_execution_days(user_id,trade_date,receipt_digest,execution_count)
        VALUES (?,?,?,?)
        """,owner,day,receipt,rows.size());
    if (!rows.isEmpty()) db.batchUpdate("""
        INSERT INTO portfolio_broker_equity_executions(user_id,trade_date,execution_digest,
          isin,trade_side,quantity,price,gross) VALUES (?,?,?,?,?,?,?,?)
        """,rows.stream().map(fill -> new Object[]{owner,day,
          digest(account+"|"+day+"|"+fill.venue()+"|"+fill.id()),
          fill.isin(),fill.side(),fill.quantity(),fill.price(),fill.gross()}).toList());
    return result("BROKER_EXECUTIONS_IMPORTED",day,rows.size());
  }

  private static Map<String,Object> result(String status,LocalDate day,int count) {
    return Map.of("status",status,"trade_date",day,"execution_count",count,"settlement_verified",false);
  }

  private static String number(BigDecimal amount) {
    return amount.stripTrailingZeros().toPlainString();
  }

  private static String digest(String text) {
    try {
      return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
          .digest(text.getBytes(StandardCharsets.UTF_8)));
    } catch (NoSuchAlgorithmException impossible) {
      throw new AssertionError(impossible);
    }
  }
}
