package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.*;

/** CASH_HOLDING_HIGH: a pure equity fund's monthly disclosure shows a lot of cash that has just risen sharply.
 *
 * Uses the monthly portfolio disclosure the repository already parses (Cash share of the fund with its date).
 * Both thresholds must hold, against two consecutive dated disclosures. One disclosure gives no event.
 * A fact with source and date; Watch and review only, never a verdict. All numbers and the category list are here. */
final class FundCashRule {
  private FundCashRule(){}
  /** Owner-approved default (11 Dec 2026): cash share of the fund at or above this many percent... */
  static final BigDecimal MIN_CASH_PERCENT=new BigDecimal("10");
  /** ...and up by at least this many percentage points on the fund's previous monthly disclosure. Owner-approved default. */
  static final BigDecimal MIN_RISE_POINTS=new BigDecimal("5");
  /** "Consecutive" monthly disclosures: month-end dates are 28 to 31 days apart. A longer gap means a missed month. */
  static final int MIN_GAP_DAYS=27,MAX_GAP_DAYS=35;
  static final int MAX_PORTFOLIO_AGE_DAYS=60,KEEP_DISCLOSURES=3;
  static final String SOURCE="TIGZIG_AMC_DERIVED";

  /** Pure equity categories only. Anything not listed is excluded, including liquid, overnight, money market, arbitrage,
   * hybrid, multi-asset, debt, index, fund-of-funds, close-ended and any category we have not seen (fail closed).
   * Matched after the same spacing clean-up the comparison uses. Both AMFI spellings of the equity prefix appear in its files. */
  static final Set<String> EQUITY_CATEGORIES;
  static{
    var s=new TreeSet<String>();
    for(String name:List.of("Contra Fund","Dividend Yield Fund","Flexi Cap Fund","Focused Fund","Large & Mid Cap Fund","Large Cap Fund",
        "Mid Cap Fund","Multi Cap Fund","Small Cap Fund","Value Fund","Sectoral/ Thematic","ELSS","Sectoral Fund","Thematic Fund","ELSS- Tax Saver Fund"))
      for(String prefix:List.of("Equity Scheme - ","Equity Schemes - "))s.add(key("Open Ended Schemes("+prefix+name+")"));
    EQUITY_CATEGORIES=Collections.unmodifiableSet(s);
  }
  static String key(String category){return FundSurvivorship.normalize(category).toLowerCase(Locale.ROOT);}
  static boolean applies(String category){return category!=null&&EQUITY_CATEGORIES.contains(key(category));}

  record Point(LocalDate date,BigDecimal percent){}
  record Result(List<Map<String,Object>> baseline,Point now,Point before,boolean triggered){}

  private static BigDecimal percent(JsonNode n){
    if(!n.isNumber()||!Double.isFinite(n.asDouble()))return null;
    BigDecimal v=BigDecimal.valueOf(n.asDouble());
    return v.signum()<0||v.compareTo(new BigDecimal("100"))>0?null:v;
  }
  /** The latest valid monthly disclosure on the holding, or null. */
  static Point current(JsonNode holding,LocalDate today){
    var p=holding.path("fund_thesis_evidence").path("portfolio");
    if(!"SECONDARY_COMPOSITION_ONLY".equals(p.path("status").asText())||!SOURCE.equals(p.path("source").asText()))return null;
    BigDecimal total=percent(p.path("reported_weight_total_percent")),cash=percent(p.path("asset_allocation_percent").path("Cash"));
    if(total==null||cash==null||total.compareTo(new BigDecimal("99.5"))<0||total.compareTo(new BigDecimal("100.5"))>0)return null;
    LocalDate day;
    try{day=LocalDate.parse(p.path("portfolio_date").asText());}catch(RuntimeException e){return null;}
    if(day.isAfter(today)||day.isBefore(today.minusDays(MAX_PORTFOLIO_AGE_DAYS)))return null;
    return new Point(day,cash);
  }
  static List<Point> baseline(JsonNode rows){
    List<Point> out=new ArrayList<>();
    for(var r:rows){
      try{BigDecimal v=percent(r.path("percent"));if(v!=null)out.add(new Point(LocalDate.parse(r.path("date").asText()),v));}
      catch(RuntimeException ignored){/* A bad stored row is not evidence. */}
    }
    return out;
  }
  /** `earlier` is the stored baseline (empty for a new fund). Never returns an event from one disclosure. */
  static Result assess(JsonNode holding,List<Point> earlier,LocalDate today){
    String category=holding.path("scheme_category").asText(null);
    if(!applies(category))return new Result(List.of(),null,null,false);
    Point now=current(holding,today);
    TreeMap<LocalDate,BigDecimal> byDate=new TreeMap<>();
    for(Point p:earlier)byDate.put(p.date(),p.percent());
    Point before=null;
    if(now!=null){
      var earlierEntry=byDate.lowerEntry(now.date());
      if(earlierEntry!=null)before=new Point(earlierEntry.getKey(),earlierEntry.getValue());
      byDate.put(now.date(),now.percent());
    }
    while(byDate.size()>KEEP_DISCLOSURES)byDate.pollFirstEntry();
    List<Map<String,Object>> rows=new ArrayList<>();
    byDate.forEach((d,v)->rows.add(Map.of("date",d.toString(),"percent",v)));
    boolean hit=false;
    if(now!=null&&before!=null){
      long gap=ChronoUnit.DAYS.between(before.date(),now.date());
      hit=gap>=MIN_GAP_DAYS&&gap<=MAX_GAP_DAYS&&now.percent().compareTo(MIN_CASH_PERCENT)>=0
          &&now.percent().subtract(before.percent()).compareTo(MIN_RISE_POINTS)>=0;
    }
    return new Result(rows,now,before,hit);
  }
  static String pct(BigDecimal v){return v.stripTrailingZeros().toPlainString()+"%";}
}
