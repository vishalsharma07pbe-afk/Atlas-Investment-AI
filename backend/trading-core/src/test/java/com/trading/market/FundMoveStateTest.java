package com.trading.market;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

/** Counter rules. T3 = 75 days between counted reviews, T4 = 220 days stale. Owner-approved defaults, 11 Dec 2026. */
class FundMoveStateTest {
 private final ObjectMapper json=new ObjectMapper();
 static final LocalDate TODAY=LocalDate.of(2026,12,11);
 private JsonNode prior(String code,Object count,Object counted,Object seen){
  var m=new LinkedHashMap<String,Object>();m.put("scheme_code",code);m.put("concern_reviews",count);m.put("last_counted_on",counted);m.put("last_seen_on",seen);m.put("last_health","CONCERN");
  return json.valueToTree(m);
 }
 private Map<String,Object> next(JsonNode p,boolean concern){return FundMoveState.next(p,"118955",concern,TODAY);}

 @Test void gapBoundaryAtSeventyFiveDays(){
  for(int[] row:new int[][]{{74,1},{75,2},{76,2}}){
   var counted=TODAY.minusDays(row[0]).toString();
   var out=next(prior("118955",1,counted,TODAY.minusDays(1).toString()),true);
   assertEquals(row[1],out.get("concern_reviews"),"gap "+row[0]);
   assertEquals(row[1]==2?TODAY.toString():counted,out.get("last_counted_on"),"gap "+row[0]);
  }
 }
 @Test void staleBoundaryAtTwoHundredTwentyDays(){
  for(int[] row:new int[][]{{219,2},{220,2},{221,1}}){
   var seen=TODAY.minusDays(row[0]).toString();
   var out=next(prior("118955",1,seen,seen),true);
   assertEquals(row[1],out.get("concern_reviews"),"previous snapshot "+row[0]+" days old");
   assertEquals(TODAY.toString(),out.get("last_counted_on"));
  }
 }
 @Test void aReviewThatIsNotWatchOrFadingResetsToZero(){
  var out=next(prior("118955",3,TODAY.minusDays(100).toString(),TODAY.minusDays(1).toString()),false);
  assertEquals(0,out.get("concern_reviews"));assertNull(out.get("last_counted_on"));assertEquals("OK",out.get("last_health"));
  assertEquals(TODAY.toString(),out.get("last_seen_on"));
 }
 @Test void resetThenConcernStartsAtOne(){
  var out=next(prior("118955",0,null,TODAY.minusDays(200).toString()),true);
  assertEquals(1,out.get("concern_reviews"));
 }
 @Test void missingOrForeignOrMalformedPriorFailsClosedToOne(){
  var good=TODAY.minusDays(100).toString();
  List<JsonNode> bad=new ArrayList<>();
  bad.add(null);bad.add(json.createObjectNode());bad.add(json.nullNode());
  bad.add(prior("999999",5,good,good));                 // another scheme
  bad.add(prior("118955",10,good,good));                // above the cap
  bad.add(prior("118955",-1,good,good));
  bad.add(prior("118955","3",good,good));               // text, not a number
  bad.add(prior("118955",2,"not-a-date",good));
  bad.add(prior("118955",2,good,TODAY.plusDays(1).toString()));   // seen in the future
  bad.add(prior("118955",2,TODAY.plusDays(1).toString(),TODAY.toString()));   // counted in the future
  bad.add(prior("118955",2,null,good));                 // count without a counted date
  for(var p:bad){
   var out=next(p,true);
   assertEquals(1,out.get("concern_reviews"),String.valueOf(p));
   assertEquals(TODAY.toString(),out.get("last_counted_on"));
  }
 }
 @Test void counterNeverPassesNine(){
  var out=next(prior("118955",9,TODAY.minusDays(80).toString(),TODAY.minusDays(1).toString()),true);
  assertEquals(9,out.get("concern_reviews"));
 }
 @Test void repeatedRefreshesOnTheSameDayNeverAddUp(){
  var seen=TODAY.toString();
  var out=next(prior("118955",1,seen,seen),true);
  assertEquals(1,out.get("concern_reviews"));
 }
 @Test void storesOnlyCountersDatesAndTheSchemeCode(){
  for(boolean concern:new boolean[]{true,false}){
   var out=next(null,concern);
   assertEquals(FundMoveState.KEYS,out.keySet());
   for(var v:out.values())assertTrue(v==null||v instanceof Integer||(v instanceof String s&&(s.matches("\\d{4}-\\d{2}-\\d{2}")||s.matches("[1-9][0-9]{5,8}")||s.equals("OK")||s.equals("CONCERN"))),String.valueOf(v));
  }
 }
}
