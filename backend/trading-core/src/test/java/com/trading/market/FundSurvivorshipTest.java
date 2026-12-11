package com.trading.market;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class FundSurvivorshipTest {
 static final ObjectMapper JSON=new ObjectMapper();
 static final String CATEGORY="Open Ended Schemes(Equity Scheme - Large Cap Fund)";

 static Map<String,Object> comparison(String category){
  List<Map<String,Object>> rows=new ArrayList<>();
  rows.add(FundSimilarComparisonTest.fund(1,.20,1,2,3,5));
  for(int i=0;i<9;i++)rows.add(FundSimilarComparisonTest.fund(10+i,.05+i*.01,1,2,3,5));
  var out=new LinkedHashMap<>(FundSimilarComparison.build(rows,1));
  out.put("cohort_identity",Map.of("category",category,"plan","DIRECT","option","GROWTH"));
  return out;
 }
 static com.fasterxml.jackson.databind.JsonNode closures(String status,String windows,String counts)throws Exception{
  return closures(status,windows,counts,"{}");
 }
 static com.fasterxml.jackson.databind.JsonNode closures(String status,String windows,String counts,String confirmed)throws Exception{
  return closures(status,windows,counts,confirmed,"{}");
 }
 static com.fasterxml.jackson.databind.JsonNode closures(String status,String windows,String counts,String confirmed,String unplaced)throws Exception{
  return JSON.readTree("{\"unplaced\":"+unplaced+",\"status\":\""+status+"\",\"attested_on\":\"2026-12-01\",\"current_listing_date\":\"2026-12-01\",\"windows\":"+windows+",\"counts\":"+counts+",\"confirmed\":"+confirmed+"}");
 }
 static final String COUNTS="{\""+CATEGORY+"|DIRECT|GROWTH\":{\"3\":2,\"5\":3}}";

 @Test void closedFundsAreCountedAtEachWindowStartTheyWereListedAndNeverRanked()throws Exception{
  var result=FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[1,2,3,5]",COUNTS));
  var w5=FundSimilarComparisonTest.window(result,5);
  assertEquals(3,w5.get("no_longer_listed_count"));
  assertEquals(10+3,w5.get("existed_at_start_count"));
  assertEquals(10,w5.get("cohort_size"));                       // the ranking itself is unchanged
  assertEquals(9,w5.get("peer_count"));
  assertEquals(false,result.get("closed_funds_included"));
  assertEquals("2026-12-01",((Map<?,?>)result.get("survivorship")).get("listing_date"));
 }
 @Test void aFundThatClosedBeforeTheWindowStartIsNotCountedForIt()throws Exception{
  var result=FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[1,2,3,5]",COUNTS));
  for(int years:new int[]{1,2}){
   assertEquals(0,FundSimilarComparisonTest.window(result,years).get("no_longer_listed_count"));
   assertEquals(10,FundSimilarComparisonTest.window(result,years).get("existed_at_start_count"));
  }
  assertEquals(2,FundSimilarComparisonTest.window(result,3).get("no_longer_listed_count"));
 }
 @Test void onlyOwnerConfirmedEntriesAreCalledClosedOrMerged()throws Exception{
  var none=FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[5]",COUNTS));
  assertEquals(0,FundSimilarComparisonTest.window(none,5).get("confirmed_closed_or_merged_count"));
  var some=FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[5]",COUNTS,"{\""+CATEGORY+"|DIRECT|GROWTH\":{\"5\":1}}"));
  assertEquals(3,FundSimilarComparisonTest.window(some,5).get("no_longer_listed_count"));
  assertEquals(1,FundSimilarComparisonTest.window(some,5).get("confirmed_closed_or_merged_count"));
  assertFalse(FundSurvivorship.NOTE.contains("closed or merged since"));
  assertTrue(FundSurvivorship.NOTE.contains("no longer listed"));
 }
 @Test void unplacedLeaversAreReportedPerCategoryOnlyWhenPositiveAndValid()throws Exception{
  String unplaced="{\""+CATEGORY+"\":{\"5\":7,\"3\":0}}";
  var result=FundSurvivorship.apply(comparison("Open Ended Schemes ( Equity Scheme - Large Cap Fund )"),closures("VALID","[3,5]",COUNTS,"{}",unplaced));
  assertEquals(7,FundSimilarComparisonTest.window(result,5).get("unplaced_no_longer_listed_count"));
  assertFalse(FundSimilarComparisonTest.window(result,3).containsKey("unplaced_no_longer_listed_count"));
  var base=comparison(CATEGORY);
  assertSame(base,FundSurvivorship.apply(base,closures("STALE_IGNORED","[]","{}","{}",unplaced)));
  var none=FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[5]",COUNTS));
  assertFalse(FundSimilarComparisonTest.window(none,5).containsKey("unplaced_no_longer_listed_count"));
 }
 @Test void aMergedFundIsCountedOnceAsTheFileCountsIt()throws Exception{
  // The service counts one merged scheme once per window it was listed; its merge target is never added.
  var result=FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[5]","{\""+CATEGORY+"|DIRECT|GROWTH\":{\"5\":1}}"));
  assertEquals(1,FundSimilarComparisonTest.window(result,5).get("no_longer_listed_count"));
  assertEquals(11,FundSimilarComparisonTest.window(result,5).get("existed_at_start_count"));
  assertFalse(FundSimilarComparisonTest.window(result,1).containsKey("no_longer_listed_count"));   // no snapshot for 1 year
 }
 @Test void categorySpacingDoesNotChangeTheMatch()throws Exception{
  var result=FundSurvivorship.apply(comparison("Open Ended Schemes ( Equity Scheme - Large Cap Fund )"),closures("VALID","[5]",COUNTS));
  assertEquals(3,FundSimilarComparisonTest.window(result,5).get("no_longer_listed_count"));
 }
 @Test void staleInvalidMissingOrUnreachableFilesChangeNothing()throws Exception{
  var base=comparison(CATEGORY);
  for(String status:List.of("STALE_IGNORED","INVALID_IGNORED","NOT_PRESENT")){
   var result=FundSurvivorship.apply(base,closures(status,"[]","{}"));
   assertSame(base,result);assertFalse(result.containsKey("survivorship"));
   assertEquals(false,result.get("closed_funds_included"));
  }
  assertSame(base,FundSurvivorship.apply(base,null));
 }
 @Test void aWindowWithoutAComparisonCohortGetsNoLine()throws Exception{
  var base=comparison(CATEGORY);
  var result=FundSurvivorship.apply(base,closures("VALID","[5]",COUNTS));
  assertEquals(3,FundSimilarComparisonTest.window(result,5).get("no_longer_listed_count"));
  var short_=new LinkedHashMap<>(FundSimilarComparison.build(List.of(FundSimilarComparisonTest.fund(1,.1,1)),1));
  short_.put("cohort_identity",Map.of("category",CATEGORY,"plan","DIRECT","option","GROWTH"));
  assertSame(short_,FundSurvivorship.apply(short_,closures("VALID","[2,3,5]",COUNTS)));   // those windows have no cohort at all
 }
 @Test void theCoachCardPassesTheCountsThroughUnchanged()throws Exception{
  var holding=new LinkedHashMap<String,Object>();
  holding.put("fund_similar_comparison",FundSurvivorship.apply(comparison(CATEGORY),closures("VALID","[1,2,3,5]",COUNTS)));
  @SuppressWarnings("unchecked") var periods=(List<Map<String,Object>>)FundCoach.card(holding,java.time.LocalDate.of(2026,12,11)).get("periods");
  var p5=periods.stream().filter(p->(int)p.get("years")==5).findFirst().orElseThrow();
  assertEquals(3,p5.get("no_longer_listed_count"));assertEquals(13,p5.get("existed_at_start_count"));
 }
}
