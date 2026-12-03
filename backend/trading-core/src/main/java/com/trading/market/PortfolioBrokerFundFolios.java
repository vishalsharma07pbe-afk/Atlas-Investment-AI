package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;

/** Compare owner-authorized completed broker orders with the broker's current folios. */
@Service
public class PortfolioBrokerFundFolios {
  private static final int PAGE_SIZE=30, MAX_ORDERS=900, MAX_FOLIOS=500;
  private static final DateTimeFormatter TIMESTAMP=DateTimeFormatter.ofPattern("uuuu-MM-dd HH:mm:ss",Locale.ROOT)
      .withResolverStyle(ResolverStyle.STRICT);
  private static final BigDecimal HALF_PAISE=new BigDecimal("0.005");
  private final UpstoxFeedService upstox;
  private final NamedParameterJdbcTemplate db;

  public PortfolioBrokerFundFolios(UpstoxFeedService upstox,JdbcTemplate jdbc) {
    this.upstox=upstox;
    this.db=new NamedParameterJdbcTemplate(jdbc);
  }

  private record Folio(String isin,String number) {}
  private record Holding(BigDecimal units,BigDecimal average) {}
  private record Order(boolean buy,boolean fresh,LocalDateTime exchangeTime,BigDecimal units,BigDecimal nav) {}
  private record Lot(BigDecimal units,BigDecimal nav) {}

  public Map<String,Object> reconcile(UUID owner)throws Exception {
    String credential=upstox.requiredAccountCredential(owner);
    var before=holdings(credential);
    if (before.isEmpty()) return result("NO_REPORTED_FOLIOS",0,0,0,0);
    var orders=orders(credential,LocalDateTime.now(MarketCalendarService.IST));
    var after=holdings(credential);
    if (!before.equals(after)) return result("BROKER_HOLDINGS_CHANGED",before.size(),0,0,orders.values().stream().mapToInt(List::size).sum());
    var registered=exactSchemes(before,LocalDate.now(MarketCalendarService.IST));
    int unitsMatched=0, costMatched=0;
    for (var position:after.entrySet()) {
      var folio=position.getKey();
      var holding=position.getValue();
      var movements=orders.getOrDefault(folio,List.of());
      if (!registered.contains(folio.isin())||movements.isEmpty()) continue;
      BigDecimal units=movements.stream().map(order->order.buy()?order.units():order.units().negate())
          .reduce(BigDecimal.ZERO,BigDecimal::add);
      if (units.compareTo(holding.units())!=0) continue;
      unitsMatched++;
      if (costMatches(movements,holding)) costMatched++;
    }
    String status=costMatched==before.size()?"BROKER_FOLIO_GROSS_COSTS_MATCH":
        unitsMatched==before.size()?"BROKER_FOLIO_UNITS_MATCH":
        unitsMatched>0?"BROKER_FOLIOS_PARTIALLY_RECONCILED":"BROKER_FOLIOS_UNRECONCILED";
    return result(status,before.size(),unitsMatched,costMatched,orders.values().stream().mapToInt(List::size).sum());
  }

  private Map<Folio,Holding> holdings(String credential)throws Exception {
    JsonNode rows=upstox.readAccountEvidence("/v2/mf/holdings",credential,1_000_000).path("data");
    if (!rows.isArray()||rows.size()>MAX_FOLIOS) throw incomplete();
    Map<Folio,Holding> found=new HashMap<>();
    for (var row:rows) {
      var key=folio(row);
      var units=positive(row.path("quantity"));
      var average=positive(row.path("average_price"));
      if (found.putIfAbsent(key,new Holding(units,average))!=null) throw incomplete();
    }
    return found;
  }

  private Map<Folio,List<Order>> orders(String credential,LocalDateTime now)throws Exception {
    Map<Folio,List<Order>> byFolio=new HashMap<>();
    Set<String> ids=new HashSet<>();
    int declared=-1;
    for (int page=1;;page++) {
      var body=upstox.readAccountEvidence("/v2/mf/orders?status=COMPLETED&records="+PAGE_SIZE+"&page_number="+page,
          credential,250_000);
      var rows=body.path("data");
      var meta=body.path("meta_data").path("page");
      int total=integer(meta.path("total_records")),pages=integer(meta.path("total_pages"));
      if (total<0||total>MAX_ORDERS||(declared>=0&&declared!=total)||integer(meta.path("page_number"))!=page
          ||integer(meta.path("records"))!=PAGE_SIZE||(pages!=(total+PAGE_SIZE-1)/PAGE_SIZE&&!(total==0&&pages==1))
          ||!rows.isArray()||rows.size()!=Math.min(PAGE_SIZE,total-ids.size())) throw incomplete();
      declared=total;
      for (var row:rows) {
        String id=row.path("order_id").asText(""),side=row.path("transaction_type").asText("");
        if (!row.path("order_id").isTextual()||!id.matches("[A-Za-z0-9._-]{1,100}")||!ids.add(id)
            ||!"COMPLETED".equals(row.path("status").asText())||!Set.of("BUY","SELL").contains(side)) throw incomplete();
        var placed=timestamp(row.path("order_timestamp"));
        var exchange=timestamp(row.path("exchange_timestamp"));
        if (placed==null||placed.isAfter(now)||exchange!=null&&(exchange.isBefore(placed)||exchange.isAfter(now))) throw incomplete();
        byFolio.computeIfAbsent(folio(row),ignored->new ArrayList<>()).add(new Order("BUY".equals(side),
            "FRESH".equals(row.path("purchase_type").asText()),exchange,positive(row.path("quantity")),
            positive(row.path("average_price"))));
      }
      if (ids.size()==declared) return byFolio;
    }
  }

  private Set<String> exactSchemes(Map<Folio,Holding> holdings,LocalDate today) {
    List<String> isins=holdings.keySet().stream().map(Folio::isin).distinct().toList();
    var rows=db.queryForList("""
        SELECT isin_growth,isin_reinvestment,amfi_plan,amfi_option,amfi_metadata_date
        FROM mutual_fund_schemes WHERE isin_growth IN (:isins) OR isin_reinvestment IN (:isins)
        """,Map.of("isins",isins));
    Set<String> exact=new HashSet<>(),seen=new HashSet<>(),duplicate=new HashSet<>();
    for (var row:rows) {
      Set<String> candidates=new HashSet<>();
      if (row.get("isin_growth") instanceof String v) candidates.add(v);
      if (row.get("isin_reinvestment") instanceof String v) candidates.add(v);
      for (String isin:candidates) {
        if (!seen.add(isin)) duplicate.add(isin);
        if (exactGrowthScheme(row,isin,today))
          exact.add(isin);
      }
    }
    exact.removeAll(duplicate);
    return exact;
  }

  static boolean exactGrowthScheme(Map<String,Object> row,String isin,LocalDate today) {
    // The AMFI row may also carry a reinvestment ISIN. This owner research
    // lane has an exact growth-plan identity only for the growth ISIN.
    return isin.equals(row.get("isin_growth")) && isin.matches("INF[A-Z0-9]{8}[0-9]")
        && ("DIRECT".equals(row.get("amfi_plan")) || "REGULAR".equals(row.get("amfi_plan")))
        && "GROWTH".equals(row.get("amfi_option"))
        && row.get("amfi_metadata_date") instanceof java.sql.Date date
        && !date.toLocalDate().isAfter(today) && !date.toLocalDate().isBefore(today.minusDays(31));
  }

  private static boolean costMatches(List<Order> rows,Holding holding) {
    BigDecimal cost;
    if (rows.stream().allMatch(Order::buy)) {
      // For an all-purchase history, order order does not affect gross invested cost.
      cost=rows.stream().map(order->order.units().multiply(order.nav())).reduce(BigDecimal.ZERO,BigDecimal::add);
    } else {
      if (rows.stream().anyMatch(order->order.exchangeTime()==null)) return false;
      var sorted=rows.stream().sorted(Comparator.comparing(Order::exchangeTime)).toList();
      if (!sorted.getFirst().buy()||!sorted.getFirst().fresh()) return false;
      Deque<Lot> lots=new ArrayDeque<>();
      LocalDateTime prior=null;
      for (var order:sorted) {
        // Equal execution timestamps have no authoritative within-timestamp ordering.
        if (order.exchangeTime().equals(prior)) return false;
        prior=order.exchangeTime();
        var remaining=order.units();
        if (order.buy()) {
          lots.addLast(new Lot(remaining,order.nav()));
          continue;
        }
        while (remaining.signum()>0&&!lots.isEmpty()) {
          var lot=lots.removeFirst();
          var consumed=remaining.min(lot.units());
          var unspent=lot.units().subtract(consumed);
          remaining=remaining.subtract(consumed);
          if (unspent.signum()>0) lots.addFirst(new Lot(unspent,lot.nav()));
        }
        if (remaining.signum()>0) return false;
      }
      cost=lots.stream().map(lot->lot.units().multiply(lot.nav())).reduce(BigDecimal.ZERO,BigDecimal::add);
    }
    return cost.subtract(holding.units().multiply(holding.average())).abs()
        .compareTo(holding.units().multiply(HALF_PAISE))<=0;
  }

  private static Folio folio(JsonNode row) {
    var id=row.path("instrument_key");
    var number=row.path("folio");
    if (!id.isTextual()||!id.asText().matches("INF[A-Z0-9]{8}[0-9]")||!number.isTextual()
        ||!number.asText().matches("[A-Za-z0-9/-]{1,40}")) throw incomplete();
    return new Folio(id.asText(),number.asText());
  }

  private static int integer(JsonNode value) {
    if (!value.isIntegralNumber()||!value.canConvertToInt()) throw incomplete();
    return value.intValue();
  }

  private static BigDecimal positive(JsonNode value) {
    if (!value.isNumber()) throw incomplete();
    var amount=value.decimalValue().stripTrailingZeros();
    if (amount.signum()<=0||amount.compareTo(BigDecimal.TEN.pow(14))>=0||amount.scale()>8) throw incomplete();
    return amount;
  }

  private static LocalDateTime timestamp(JsonNode value) {
    if (value.isNull()||value.isMissingNode()||value.isTextual()&&value.asText().isBlank()) return null;
    try {
      return LocalDateTime.parse(value.asText(),TIMESTAMP);
    } catch (DateTimeParseException malformed) {
      throw incomplete();
    }
  }

  private static IllegalStateException incomplete() {
    return new IllegalStateException("Incomplete broker mutual fund evidence");
  }

  private static Map<String,Object> result(String status,int folios,int units,int costs,int orders) {
    return Map.of("status",status,"reported_folios",folios,"quantity_matches",units,"gross_cost_matches",costs,
        "completed_orders",orders,"observed_at",Instant.now(),"tax_lots_verified",false);
  }
}
