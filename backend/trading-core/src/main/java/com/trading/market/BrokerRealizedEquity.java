package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;

/** Strict, bounded comparison of the provider's reported realised gross equity basis. */
final class BrokerRealizedEquity {
  static final DateTimeFormatter DATE_FORMAT = DateTimeFormatter.ofPattern("dd-MM-uuuu",Locale.ROOT)
      .withResolverStyle(ResolverStyle.STRICT);
  private static final BigDecimal HALF_PAISE = new BigDecimal("0.005");
  private static final BigDecimal PAISE = new BigDecimal("0.01");
  record Metadata(int count,int pageSize) { int pages() { return (count+pageSize-1)/pageSize; } }
  record Line(String isin,LocalDate buyDate,BigDecimal quantity,BigDecimal grossCost,BigDecimal grossProceeds) {}

  private final LocalDate day;
  private final Metadata scope;
  private final List<Line> lines = new ArrayList<>();
  private final HashSet<Line> seen = new HashSet<>();
  private int nextPage = 1;

  BrokerRealizedEquity(LocalDate day,Metadata scope) { this.day=day; this.scope=scope; }

  static Metadata metadata(JsonNode body) {
    JsonNode data=body.path("data");
    int count=integer(data.path("trades_count"),0,5_000);
    int size=integer(data.path("page_size_limit"),1,5_000);
    var metadata=new Metadata(count,Math.min(size,500));
    if (metadata.pages()>10) throw unavailable();
    return metadata;
  }

  void accept(JsonNode body,int page) {
    var block=body.path("metadata").path("page");
    if (nextPage!=page || page>scope.pages() || integer(block.path("page_number"),1,10)!=page
        || integer(block.path("page_size"),1,500)!=scope.pageSize()) throw unavailable();
    var data=body.path("data");
    if (!data.isArray() || data.size()!=Math.min(scope.pageSize(),scope.count()-lines.size())) throw unavailable();
    for (JsonNode row:data) {
      String isin=row.path("isin").asText();
      if (!"EQ".equals(row.path("trade_type").asText()) || !isin.matches("INE[A-Z0-9]{8}[0-9]")) throw unavailable();
      LocalDate buy=day(row.path("buy_date"));
      LocalDate sell=day(row.path("sell_date"));
      if (!sell.equals(day) || buy.isAfter(day)) throw unavailable();
      BigDecimal quantity=positive(row.path("quantity"));
      BigDecimal buyCost=positive(row.path("buy_amount")),proceeds=positive(row.path("sell_amount"));
      if (quantity.stripTrailingZeros().scale()>0 || !reconciles(quantity,row.path("buy_average"),buyCost)
          || !reconciles(quantity,row.path("sell_average"),proceeds)) throw unavailable();
      var lot=new Line(isin,buy,quantity.stripTrailingZeros(),buyCost.stripTrailingZeros(),proceeds.stripTrailingZeros());
      if (!seen.add(lot)) throw unavailable();
      lines.add(lot);
    }
    nextPage++;
  }

  List<Line> complete(Metadata after) {
    if (!after.equals(scope) || lines.size()!=scope.count() || nextPage!=scope.pages()+1) throw unavailable();
    return List.copyOf(lines);
  }

  private static boolean reconciles(BigDecimal quantity,JsonNode average,BigDecimal total) {
    // The displayed per-unit average may be rounded to a paise.
    return total.subtract(quantity.multiply(positive(average))).abs()
        .compareTo(quantity.multiply(HALF_PAISE).add(PAISE))<=0;
  }

  private static LocalDate day(JsonNode node) {
    if(!node.isTextual() || !node.textValue().matches("[0-9]{2}-[0-9]{2}-[0-9]{4}")) throw unavailable();
    try { return LocalDate.parse(node.textValue(),DATE_FORMAT); }
    catch(DateTimeParseException invalid) { throw unavailable(); }
  }

  private static BigDecimal positive(JsonNode node) {
    if (!node.isNumber()) throw unavailable();
    BigDecimal value=node.decimalValue();
    if (value.signum()<=0 || value.compareTo(BigDecimal.TEN.pow(12))>=0 || value.stripTrailingZeros().scale()>8)
      throw unavailable();
    return value;
  }

  private static int integer(JsonNode node,int min,int max) {
    if (!node.isIntegralNumber() || !node.canConvertToInt() || node.asInt()<min || node.asInt()>max) throw unavailable();
    return node.asInt();
  }

  private static IllegalStateException unavailable() { return new IllegalStateException("Broker realised equity evidence is incomplete"); }
}
