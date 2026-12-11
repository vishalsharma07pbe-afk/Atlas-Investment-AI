package com.trading.market;
import java.time.*;
import java.time.temporal.ChronoUnit;
import java.util.*;

/** Point-to-point 1/2/3/5-year comparison against funds of the same AMFI category,
 * plan and option sharing the same official NAV end date.
 * Historical research context only: not a rating, benchmark TRI comparison,
 * forward return or recommendation. A missing window is reported, never filled. */
final class FundSimilarComparison {
  static final int[] YEARS={1,2,3,5};
  static final int MINIMUM_COHORT=5;
  private FundSimilarComparison(){}

  /** Rows carry scheme_code,end_date,end_nav and for each window y: d{y},b{y} (start date and NAV). */
  static Map<String,Object> build(List<Map<String,Object>> rows,long heldCode){
    Map<String,Object> held=null;
    for(var row:rows)if(num(row.get("scheme_code"))==heldCode)held=row;
    if(held==null||date(held.get("end_date"))==null)return Map.of("status","HELD_FUND_NOT_COMPARABLE","windows",List.of(),"qualified",false);
    LocalDate end=date(held.get("end_date"));
    List<Map<String,Object>> cohort=new ArrayList<>();
    for(var row:rows)if(end.equals(date(row.get("end_date"))))cohort.add(row);
    List<Map<String,Object>> windows=new ArrayList<>();
    for(int years:YEARS){
      Double own=annualised(held,end,years);
      Map<String,Object> w=new LinkedHashMap<>();
      w.put("years",years);
      if(own==null){w.put("status","NOT_ENOUGH_HISTORY");w.put("fund_percent",null);windows.add(w);continue;}
      List<Double> peers=new ArrayList<>();
      for(var row:cohort)if(num(row.get("scheme_code"))!=heldCode){
        Double value=annualised(row,end,years);
        if(value!=null)peers.add(value);
      }
      w.put("fund_percent",round(own));
      w.put("cohort_size",peers.size()+1);
      if(peers.size()+1<MINIMUM_COHORT){w.put("status","SMALL_COHORT");windows.add(w);continue;}
      List<Double> all=new ArrayList<>(peers);all.add(own);Collections.sort(all);
      int beats=0;for(double v:peers)if(own>v)beats++;
      double percentile=100.0*beats/peers.size();
      w.put("status","COMPARED");
      w.put("peer_median_percent",round(median(all)));
      w.put("beats_count",beats);
      w.put("peer_count",peers.size());
      w.put("peer_percentile",round(percentile));
      w.put("band",percentile>=67?"AHEAD_OF_SIMILAR":percentile>=33?"IN_LINE_WITH_SIMILAR":"BEHIND_SIMILAR");
      windows.add(w);
    }
    Map<String,Object> result=new LinkedHashMap<>();
    result.put("status","AVAILABLE");
    result.put("method","POINT_TO_POINT_SAME_CATEGORY_PLAN_OPTION");
    result.put("end_date",end.toString());
    result.put("windows",windows);
    result.put("qualified",false);
    result.put("notice","Compared with funds of the same AMFI category, plan and option on the same official NAV date. Past returns only: not a rating, benchmark comparison or forecast. Funds that have closed or merged are not included, so results can look slightly better than the full picture.");
    result.put("closed_funds_included",false);
    return result;
  }

  static Double annualised(Map<String,Object> row,LocalDate end,int years){
    Object startNav=row.get("b"+years);LocalDate start=date(row.get("d"+years));
    Object endNav=row.get("end_nav");
    if(start==null||!(startNav instanceof Number s)||!(endNav instanceof Number e))return null;
    double a=s.doubleValue(),b=e.doubleValue();long days=ChronoUnit.DAYS.between(start,end);
    if(!Double.isFinite(a)||!Double.isFinite(b)||a<=0||b<=0||days<=0)return null;
    double value=100*(Math.pow(b/a,365.2425/days)-1);
    return Double.isFinite(value)?value:null;
  }
  private static double median(List<Double> sorted){
    int n=sorted.size();return n%2==0?(sorted.get(n/2-1)+sorted.get(n/2))/2:sorted.get(n/2);
  }
  private static long num(Object o){return o instanceof Number n?n.longValue():Long.MIN_VALUE;}
  private static LocalDate date(Object d){return d instanceof java.sql.Date x?x.toLocalDate():d instanceof LocalDate x?x:null;}
  private static double round(double n){return Math.round(n*10000d)/10000d;}
}
