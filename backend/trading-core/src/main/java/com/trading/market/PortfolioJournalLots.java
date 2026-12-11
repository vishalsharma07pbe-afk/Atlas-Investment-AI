package com.trading.market;

import java.math.*;
import java.time.*;
import java.time.temporal.ChronoUnit;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;

/** Provisional FIFO of recorded journal rows, not broker tax lots. */
final class PortfolioJournalLots {
  private PortfolioJournalLots(){}
  private static final int LIMIT=5000;
  record Lot(LocalDate acquired,BigDecimal quantity,BigDecimal unitPrice){}
  record OpenLot(String acquired,BigDecimal quantity,BigDecimal unitPrice,long calendarDaysHeld){}
  record Holding(String symbol,String assetType,String identity,String status,BigDecimal recordedQuantity,
      BigDecimal journalQuantity,BigDecimal journalOpenCost,BigDecimal recordedCost,List<OpenLot> openLots){}
  static Map<String,Object> collect(JdbcTemplate jdbc,UUID owner,List<Map<String,Object>> holdings,LocalDate today){
    var trades=jdbc.queryForList("""
      SELECT symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount,source_reference
      FROM portfolio_transactions WHERE user_id=? AND transaction_type IN ('BUY','SELL','DIVIDEND','FEE')
      ORDER BY transaction_date,id LIMIT 5001
      """,owner);
    return assess(holdings,trades,today);
  }
  static Map<String,Object> collectEquity(JdbcTemplate jdbc,UUID owner,List<Map<String,Object>> holdings,LocalDate today){
    var trades=jdbc.queryForList("""
      SELECT symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount,source_reference
      FROM portfolio_transactions WHERE user_id=? AND asset_type='EQUITY'
        AND transaction_type IN ('BUY','SELL','DIVIDEND','FEE')
      ORDER BY transaction_date,id LIMIT 5001
      """,owner);
    return assess(holdings,trades,today);
  }
  private static String key(Map<String,Object> row){
    return row.get("asset_type")+":"+String.valueOf(row.get("symbol")).toUpperCase(Locale.ROOT);
  }
  private static String holdingKey(Map<String,Object> row){
    if ("EQUITY".equals(row.get("asset_type")) && row.get("isin") instanceof String isin
        && isin.matches("INE[A-Z0-9]{9}")) return "EQUITY:"+isin;
    return key(row);
  }
  private static LocalDate day(Object o){return o instanceof java.sql.Date d?d.toLocalDate():o instanceof LocalDate d?d:null;}
  private static BigDecimal amount(Map<String,Object> row,String field){
    return row.get(field) instanceof BigDecimal v&&Double.isFinite(v.doubleValue())?v:null;
  }
  record RealizedLot(LocalDate acquired,LocalDate sold,BigDecimal quantity,BigDecimal cost,BigDecimal proceeds){}
  record Replay(String status,Deque<Lot> lots,List<RealizedLot> realized){}
  record DailyTrade(String type, BigDecimal quantity, BigDecimal price, boolean referenced){}
  private static Replay replay(List<Map<String,Object>> history,LocalDate today){
    Deque<Lot> lots=new ArrayDeque<>();
    List<RealizedLot> realized=new ArrayList<>();
    String status=null;
    Map<LocalDate,DailyTrade> days=new TreeMap<>();
    Set<String> refs=new HashSet<>();
    for(var t:history){
      LocalDate d=day(t.get("transaction_date"));String type=String.valueOf(t.get("transaction_type"));
      BigDecimal q=amount(t,"quantity"),p=amount(t,"unit_price"),cash=amount(t,"cash_amount");
      if(d==null||d.isAfter(today)||d.isBefore(LocalDate.of(1970,1,1))||
         !Set.of("BUY","SELL").contains(type)||q==null||q.signum()<=0||p==null||p.signum()<=0||
         cash==null||cash.signum()<=0||q.multiply(p).subtract(cash).abs().compareTo(new BigDecimal("0.01"))>0){
        status="INVALID_OR_UNRECONCILED_TRADE";break;
      }
      String ref=t.get("source_reference") instanceof String value ? value.strip() : "";
      if(!ref.isEmpty()&&!refs.add(ref.strip())){status="DUPLICATE_SOURCE_REFERENCE";break;}
      DailyTrade previous=days.get(d);
      if(previous!=null){
        if(!previous.type().equals(type)){status="AMBIGUOUS_SAME_DAY_TRADES";break;}
        // Journal dates have no intraday ordering. Only equivalent prices with
        // distinct references can be combined without changing FIFO results.
        if(!previous.referenced()||ref.isEmpty()||p.compareTo(previous.price())!=0){
          status="BUY".equals(type)?"AMBIGUOUS_SAME_DAY_ACQUISITIONS":"AMBIGUOUS_SAME_DAY_TRADES";
          break;
        }
        q=q.add(previous.quantity());
      }
      days.put(d,new DailyTrade(type,q,p,!ref.isEmpty()));
    }
    if(status==null){
      for(var entry:days.entrySet()){
        DailyTrade trade=entry.getValue();
        BigDecimal q=trade.quantity(),p=trade.price();LocalDate date=entry.getKey();
        if("BUY".equals(trade.type()))lots.addLast(new Lot(date,q,p));
        else{
          while(q.signum()>0&&!lots.isEmpty()){
            Lot first=lots.removeFirst();BigDecimal consumed=q.min(first.quantity());
            realized.add(new RealizedLot(first.acquired(),date,consumed,consumed.multiply(first.unitPrice()),consumed.multiply(p)));
            q=q.subtract(consumed);BigDecimal left=first.quantity().subtract(consumed);
            if(left.signum()>0)lots.addFirst(new Lot(first.acquired(),left,first.unitPrice()));
          }
          if(q.signum()>0){status="SALE_EXCEEDS_RECORDED_ACQUISITIONS";break;}
        }
      }
    }
    return new Replay(status,lots,status==null?realized:List.of());
  }
  private static int fiscalYear(LocalDate d){return d.getYear()-(d.getMonthValue()<4?1:0);}
  private static Map<String,Object> realizedAmounts(List<RealizedLot> rows){
    var cost=rows.stream().map(RealizedLot::cost).reduce(BigDecimal.ZERO,BigDecimal::add);
    var proceeds=rows.stream().map(RealizedLot::proceeds).reduce(BigDecimal.ZERO,BigDecimal::add);
    var gains=rows.stream().map(l->l.proceeds().subtract(l.cost()).max(BigDecimal.ZERO)).reduce(BigDecimal.ZERO,BigDecimal::add);
    var losses=rows.stream().map(l->l.cost().subtract(l.proceeds()).max(BigDecimal.ZERO)).reduce(BigDecimal.ZERO,BigDecimal::add);
    Map<String,Object> row=new LinkedHashMap<>();
    row.put("lot_count",rows.size());
    row.put("cost",rows.isEmpty()?null:cost.setScale(2,RoundingMode.HALF_UP));
    row.put("proceeds",rows.isEmpty()?null:proceeds.setScale(2,RoundingMode.HALF_UP));
    row.put("gains",rows.isEmpty()?null:gains.setScale(2,RoundingMode.HALF_UP));
    row.put("losses",rows.isEmpty()?null:losses.setScale(2,RoundingMode.HALF_UP));
    row.put("net",rows.isEmpty()?null:proceeds.subtract(cost).setScale(2,RoundingMode.HALF_UP));
    return row;
  }
  private static Map<String,Object> realizedDigest(Map<String,List<RealizedLot>> covered,Set<String> allKeys,Set<String> closed,LocalDate today){
    var all=covered.values().stream().flatMap(Collection::stream).toList();
    // Lifetime means all reconciled recorded sales, not complete broker history.
    // Retain the existing two-year minimum and include every older recorded FY.
    int latest=fiscalYear(today),first=Math.min(latest-1,all.stream().mapToInt(l->fiscalYear(l.sold())).min().orElse(latest-1));
    Map<Integer,List<RealizedLot>> grouped=new HashMap<>();
    for(var lot:all)grouped.computeIfAbsent(fiscalYear(lot.sold()),y->new ArrayList<>()).add(lot);
    List<Map<String,Object>> periods=new ArrayList<>();
    for(int year=first;year<=latest;year++){
      Map<String,Object> row=realizedAmounts(grouped.getOrDefault(year,List.of()));
      row.put("year",year);periods.add(row);
    }
    return Map.of("status",covered.isEmpty()?"NO_RECONCILED_JOURNAL":covered.size()==allKeys.size()?"PROVISIONAL_RECORDED_JOURNAL":"PARTIAL_RECORDED_JOURNAL",
      "covered_identities",covered.size(),"recorded_identities",allKeys.size(),"closed_identities",closed.size(),"periods",periods,
      "lifetime",realizedAmounts(all),
      "notice","All recorded reconciled FIFO gross results only; excludes charges, adjustments, statutory basis and eligibility. No completeness or tax certification. Do not add to separately recorded redemption totals.");
  }
  /** Cash rows are separate from FIFO prices. Only exact reconciled journal identities qualify.
   * Missing distributions/charges remain unknown; no private ledger amounts are joined. */
  private static Map<String,Object> cashDigest(List<Map<String,Object>> rows,Map<String,List<RealizedLot>> covered,
      Set<String> allKeys,Set<String> duplicateRefs,LocalDate today){
    var fingerprints=new HashMap<List<String>,Integer>();
    for(var r:rows){
      var a=amount(r,"cash_amount");
      if(a!=null) fingerprints.merge(List.of(key(r),String.valueOf(r.get("transaction_type")),
        String.valueOf(day(r.get("transaction_date"))),a.stripTrailingZeros().toPlainString()),1,Integer::sum);
    }
    BigDecimal dividends=BigDecimal.ZERO,fees=BigDecimal.ZERO;
    int dc=0,fc=0,excluded=0;
    for(var r:rows){
      var a=amount(r,"cash_amount");var d=day(r.get("transaction_date"));
      var ref=r.get("source_reference");
      if(a==null||a.signum()<=0||d==null||d.isAfter(today)||d.isBefore(LocalDate.of(1970,1,1))||
          !covered.containsKey(key(r))||r.get("quantity")!=null||r.get("unit_price")!=null||
          (ref instanceof String sourceRef && duplicateRefs.contains(sourceRef.strip()))||fingerprints.getOrDefault(List.of(key(r),String.valueOf(r.get("transaction_type")),
          String.valueOf(d),a.stripTrailingZeros().toPlainString()),0)>1){excluded++;continue;}
      if("DIVIDEND".equals(r.get("transaction_type"))){dividends=dividends.add(a);dc++;}
      else{fees=fees.add(a);fc++;}
    }
    var sales=covered.values().stream().flatMap(Collection::stream).toList();
    var gross=sales.stream().map(l->l.proceeds().subtract(l.cost())).reduce(BigDecimal.ZERO,BigDecimal::add);
    var result=new LinkedHashMap<String,Object>();
    result.put("recorded_rows",rows.size());result.put("excluded_rows",excluded);
    result.put("dividend_rows",dc);result.put("fee_rows",fc);
    result.put("dividends",dc==0?null:dividends.setScale(2,RoundingMode.HALF_UP));
    result.put("fees",fc==0?null:fees.setScale(2,RoundingMode.HALF_UP));
    // A combined result is limited to reconciled recorded rows, not certified net return.
    result.put("cash_adjusted_recorded_result",excluded==0&&!rows.isEmpty()&&!sales.isEmpty()&&covered.keySet().equals(allKeys)?
      gross.add(dividends).subtract(fees).setScale(2,RoundingMode.HALF_UP):null);
    return result;
  }
  static Map<String,Object> assess(List<Map<String,Object>> holdings,List<Map<String,Object>> journal,LocalDate today){
    var out=new LinkedHashMap<String,Object>();
    out.put("notice","Provisional FIFO reconstruction from recorded journal entries. Equity ISIN takes precedence when supported by the holding registry. Scheme code and legacy symbol records are also supported. Mixed exact and legacy identities, same-day mixed trades, duplicate references, and quantity or cost mismatches require reconciliation. Broker lots and tax amounts require additional evidence.");
    out.put("holdings",List.of());out.put("reconciled_count",0);
    if(journal.size()>LIMIT){out.put("status","JOURNAL_LIMIT_EXCEEDED");return out;}
    var trades=journal.stream().filter(r->Set.of("BUY","SELL").contains(String.valueOf(r.get("transaction_type")))).toList();
    var cashRows=journal.stream().filter(r->Set.of("DIVIDEND","FEE").contains(String.valueOf(r.get("transaction_type")))).toList();
    Map<String,List<Map<String,Object>>> byKey=new HashMap<>();
    for(var row:trades)byKey.computeIfAbsent(key(row),k->new ArrayList<>()).add(row);
    Map<String,Long> counts=new HashMap<>(), symbolCounts=new HashMap<>();
    for(var row:holdings){
      counts.merge(holdingKey(row),1L,Long::sum);
      symbolCounts.merge(key(row),1L,Long::sum);
    }
    List<Holding> results=new ArrayList<>();
    Map<String,List<RealizedLot>> covered=new HashMap<>();Set<String> closed=new HashSet<>();
    Set<String> globallyDuplicated=new HashSet<>(),seenReferences=new HashSet<>();
    for(var t:journal)if(t.get("source_reference") instanceof String ref&&!ref.isBlank()&&!seenReferences.add(ref.strip()))globallyDuplicated.add(ref.strip());
    java.util.function.Predicate<Map<String,Object>> duplicate=t->
      t.get("source_reference") instanceof String ref && globallyDuplicated.contains(ref.strip());
    Set<String> usedKeys=new HashSet<>();
    for(var h:holdings){
      String symbol=String.valueOf(h.get("symbol")),asset=String.valueOf(h.get("asset_type"));
      BigDecimal quantity=amount(h,"quantity"),cost=amount(h,"invested");
      String k=holdingKey(h), symbolKey=key(h);
      List<Map<String,Object>> exact=byKey.getOrDefault(k,List.of());
      List<Map<String,Object>> legacy=k.equals(symbolKey)?List.of():byKey.getOrDefault(symbolKey,List.of());
      List<Map<String,Object>> history=exact.isEmpty()?legacy:exact;
      String status=null;
      if(quantity==null||quantity.signum()<=0||cost==null||cost.signum()<0||counts.get(k)!=1L||
          (k.equals(symbolKey)&&symbolCounts.get(symbolKey)!=1L)||
          !Set.of("EQUITY","MUTUAL_FUND").contains(asset))status="AMBIGUOUS_RECORDED_HOLDING";
      else if(!legacy.isEmpty() && (!exact.isEmpty() || symbolCounts.get(symbolKey)!=1L))status="AMBIGUOUS_JOURNAL_IDENTITY";
      else if(history.isEmpty())status="NO_RECORDED_TRADES";
      else if(history.stream().anyMatch(duplicate))status="DUPLICATE_SOURCE_REFERENCE";
      Replay replay=status==null?replay(history,today):new Replay(status,new ArrayDeque<>(),List.of());
      status=replay.status();Deque<Lot> lots=replay.lots();
      BigDecimal journalQuantity=null,journalCost=null;List<OpenLot> visible=List.of();
      if(status==null){
        journalQuantity=lots.stream().map(Lot::quantity).reduce(BigDecimal.ZERO,BigDecimal::add);
        journalCost=lots.stream().map(l->l.quantity().multiply(l.unitPrice())).reduce(BigDecimal.ZERO,BigDecimal::add);
        if(journalQuantity.compareTo(quantity)!=0)status="QUANTITY_MISMATCH";
        else if(journalCost.subtract(cost).abs().compareTo(new BigDecimal("0.01"))>0)status="COST_BASIS_MISMATCH";
        else if(lots.size()>100)status="OPEN_LOT_LIMIT_EXCEEDED";
        else{
          status="PROVISIONAL_JOURNAL_RECONCILED";
          visible=lots.stream().map(l->new OpenLot(l.acquired().toString(),l.quantity(),l.unitPrice(),ChronoUnit.DAYS.between(l.acquired(),today))).toList();
        }
      }
      // Mark both exact and legacy aliases as occupied, even if ambiguous.
      usedKeys.add(k);usedKeys.add(symbolKey);
      if("PROVISIONAL_JOURNAL_RECONCILED".equals(status))
        covered.put(exact.isEmpty()?symbolKey:k,replay.realized());
      results.add(new Holding(symbol,asset,k,status,quantity,journalQuantity,journalCost,cost,visible));
    }
    // A completely sold-out exact journal identity can contribute even when
    // no current holding row exists. Never treat an unrecognized symbol-only
    // history or an unexplained remaining quantity as a closed position.
    // Legacy equity symbols could alias canonical ISINs; if any unmatched
    // equity symbol exists, withhold closed equity groups rather than sum both.
    boolean unknownEquityAlias=byKey.keySet().stream().anyMatch(k->k.startsWith("EQUITY:")&&!k.matches("EQUITY:INE[A-Z0-9]{9}")&&!covered.containsKey(k));
    boolean unresolvedEquityHolding=holdings.stream().anyMatch(h->"EQUITY".equals(h.get("asset_type"))&&holdingKey(h).equals(key(h))&&!holdingKey(h).matches("EQUITY:INE[A-Z0-9]{9}"));
    boolean unknownFundAlias=byKey.keySet().stream().anyMatch(k->k.startsWith("MUTUAL_FUND:")&&!k.matches("MUTUAL_FUND:[1-9][0-9]{5,8}"));
    for(var e:byKey.entrySet()){
      String k=e.getKey();
      if(usedKeys.contains(k)||!(k.matches("EQUITY:INE[A-Z0-9]{9}")&&!unknownEquityAlias&&!unresolvedEquityHolding||k.matches("MUTUAL_FUND:[1-9][0-9]{5,8}")&&!unknownFundAlias)||e.getValue().stream().anyMatch(duplicate))continue;
      Replay replay=replay(e.getValue(),today);
      if(replay.status()==null&&replay.lots().isEmpty()&&!replay.realized().isEmpty()){
        covered.put(k,replay.realized());closed.add(k);
      }
    }
    out.put("realized_journal",realizedDigest(covered,byKey.keySet(),closed,today));
    out.put("cash_journal",cashDigest(cashRows,covered,byKey.keySet(),globallyDuplicated,today));
    long count=results.stream().filter(h->"PROVISIONAL_JOURNAL_RECONCILED".equals(h.status())).count();
    out.put("status",results.isEmpty()?"NO_HOLDINGS":count==0?"NO_RECONCILED_HOLDINGS":count==results.size()?"PROVISIONAL_JOURNAL_RECONCILED":"PARTIAL_JOURNAL_RECONCILIATION");
    out.put("reconciled_count",count);out.put("holdings",results);return out;
  }
}
