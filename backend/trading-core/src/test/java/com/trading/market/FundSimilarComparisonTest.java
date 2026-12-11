package com.trading.market;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class FundSimilarComparisonTest {
 static final LocalDate END=LocalDate.of(2026,11,24);

 /** Fund whose NAV compounds at roughly `rate` per year, with history for the given windows only. */
 static Map<String,Object> fund(long code,double rate,int... windows){
  Map<String,Object> row=new HashMap<>();
  row.put("scheme_code",code);row.put("end_date",END);row.put("end_nav",100.0);
  for(int y:windows){
   row.put("d"+y,END.minusYears(y));
   row.put("b"+y,100.0/Math.pow(1+rate,y));
  }
  return row;
 }

 @SuppressWarnings("unchecked")
 static Map<String,Object> window(Map<String,Object> result,int years){
  for(var w:(List<Map<String,Object>>)result.get("windows"))if((int)w.get("years")==years)return w;
  throw new AssertionError("missing window "+years);
 }

 @Test void ranksAgainstSimilarFundsOnEachWindow(){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(fund(1,.20,1,2,3,5));
  for(int i=0;i<9;i++)rows.add(fund(10+i,.05+i*.01,1,2,3,5));
  var result=FundSimilarComparison.build(rows,1);
  assertEquals("AVAILABLE",result.get("status"));
  assertEquals(false,result.get("qualified"));
  var w=window(result,3);
  assertEquals("COMPARED",w.get("status"));
  assertEquals(10,w.get("cohort_size"));
  assertEquals(9,w.get("beats_count"));
  assertEquals("AHEAD_OF_SIMILAR",w.get("band"));
  assertEquals(20.0,(Double)w.get("fund_percent"),.01);
 }

 @Test void laggardIsBehindAndMiddleIsInLine(){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(fund(1,.01,1,2,3,5));rows.add(fund(2,.10,1,2,3,5));rows.add(fund(3,.11,1,2,3,5));
  rows.add(fund(4,.12,1,2,3,5));rows.add(fund(5,.13,1,2,3,5));rows.add(fund(6,.14,1,2,3,5));
  assertEquals("BEHIND_SIMILAR",window(FundSimilarComparison.build(rows,1),2).get("band"));
  assertEquals("IN_LINE_WITH_SIMILAR",window(FundSimilarComparison.build(rows,4),2).get("band"));
 }

 @Test void missingHistoryIsReportedNotEstimated(){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(fund(1,.12,1,2,3));
  for(int i=0;i<6;i++)rows.add(fund(10+i,.10,1,2,3,5));
  var result=FundSimilarComparison.build(rows,1);
  var five=window(result,5);
  assertEquals("NOT_ENOUGH_HISTORY",five.get("status"));
  assertNull(five.get("fund_percent"));
  assertEquals("COMPARED",window(result,3).get("status"));
 }

 @Test void smallCohortIsNotRanked(){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(fund(1,.12,1,2,3,5));rows.add(fund(2,.10,1,2,3,5));rows.add(fund(3,.09,1,2,3,5));
  var w=window(FundSimilarComparison.build(rows,1),3);
  assertEquals("SMALL_COHORT",w.get("status"));
  assertNull(w.get("band"));
 }

 @Test void fundsOnADifferentOfficialDateAreExcluded(){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(fund(1,.12,1,2,3,5));
  for(int i=0;i<4;i++){var stale=fund(10+i,.10,1,2,3,5);stale.put("end_date",END.minusDays(3));rows.add(stale);}
  assertEquals("SMALL_COHORT",window(FundSimilarComparison.build(rows,1),3).get("status"));
 }

 @Test void saysClosedAndMergedFundsAreNotIncluded(){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(fund(1,.12,1,2,3,5));for(int i=0;i<5;i++)rows.add(fund(10+i,.10,1,2,3,5));
  var result=FundSimilarComparison.build(rows,1);
  assertEquals(false,result.get("closed_funds_included"));
  assertTrue(((String)result.get("notice")).contains("closed or merged"));
 }

 @Test void unknownHeldFundIsNotComparable(){
  assertEquals("HELD_FUND_NOT_COMPARABLE",FundSimilarComparison.build(List.of(fund(2,.1,1)),1).get("status"));
 }
}
