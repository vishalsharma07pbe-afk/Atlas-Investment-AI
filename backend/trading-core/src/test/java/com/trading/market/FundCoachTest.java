package com.trading.market;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class FundCoachTest {
 static final LocalDate TODAY=LocalDate.of(2026,12,11);

 static Map<String,Object> w(int years,String band,int cohort){
  return Map.of("years",years,"status","COMPARED","band",band,"cohort_size",cohort);
 }
 @SafeVarargs static Map<String,Object> holding(Map<String,Object>... windows){
  return Map.of("fund_similar_comparison",Map.of("windows",List.of(windows)));
 }
 @SuppressWarnings("unchecked") static String tag(Map<String,Object> card){return (String)((Map<String,Object>)card.get("health")).get("tag");}
 @SuppressWarnings("unchecked") static String move(Map<String,Object> card){return (String)((Map<String,Object>)card.get("next_move")).get("move");}

 @Test void strongWhenAheadOrInLineEverywhere(){
  var card=FundCoach.card(holding(w(1,"AHEAD_OF_SIMILAR",20),w(2,"AHEAD_OF_SIMILAR",20),w(3,"IN_LINE_WITH_SIMILAR",20)),TODAY);
  assertEquals("STRONG",tag(card));assertEquals("KEEP_GOING",move(card));
 }
 @Test void steadyWhenInLine(){
  var card=FundCoach.card(holding(w(1,"IN_LINE_WITH_SIMILAR",20),w(2,"IN_LINE_WITH_SIMILAR",20),w(3,"IN_LINE_WITH_SIMILAR",20)),TODAY);
  assertEquals("STEADY",tag(card));
 }
 @Test void watchWhenBehindOnTwoPeriodsButNeverSellOrSwitch(){
  var card=FundCoach.card(holding(w(1,"BEHIND_SIMILAR",20),w(2,"BEHIND_SIMILAR",20),w(3,"IN_LINE_WITH_SIMILAR",20)),TODAY);
  assertEquals("WATCH",tag(card));assertEquals("KEEP_AND_REVIEW",move(card));
  assertEquals("2027-03-11",((Map<?,?>)card.get("next_move")).get("review_on"));
 }
 @Test void everyPeriodBehindStillOnlyWatchWithoutDocumentedCause(){
  var card=FundCoach.card(holding(w(1,"BEHIND_SIMILAR",20),w(2,"BEHIND_SIMILAR",20),w(3,"BEHIND_SIMILAR",20),w(5,"BEHIND_SIMILAR",20)),TODAY);
  assertEquals("WATCH",tag(card));assertNotEquals("FADING",tag(card));
  assertEquals("NOT_IDENTIFIED",((Map<?,?>)card.get("root_cause")).get("status"));
 }
 @Test void recentSlowdownIsWatch(){
  var card=FundCoach.card(holding(w(1,"BEHIND_SIMILAR",20),w(3,"AHEAD_OF_SIMILAR",20),w(5,"AHEAD_OF_SIMILAR",20)),TODAY);
  assertEquals("WATCH",tag(card));
 }
 @Test void tooLittleEvidenceGivesNoVerdict(){
  assertEquals("TOO_EARLY",tag(FundCoach.card(Map.of(),TODAY)));
  assertEquals("TOO_EARLY",tag(FundCoach.card(holding(w(1,"BEHIND_SIMILAR",20)),TODAY)));
 }
 @Test void confidenceReflectsPeriodsAndGroupSize(){
  var high=FundCoach.card(holding(w(1,"IN_LINE_WITH_SIMILAR",12),w(2,"IN_LINE_WITH_SIMILAR",12),w(3,"IN_LINE_WITH_SIMILAR",12)),TODAY);
  assertEquals("HIGH",((Map<?,?>)((Map<?,?>)high.get("confidence")).get("facts")).get("level"));
  var low=FundCoach.card(holding(w(1,"IN_LINE_WITH_SIMILAR",6),w(2,"IN_LINE_WITH_SIMILAR",6),w(3,"IN_LINE_WITH_SIMILAR",6)),TODAY);
  assertEquals("MEDIUM",((Map<?,?>)((Map<?,?>)low.get("confidence")).get("facts")).get("level"));
 }
 @Test void cardNeverQualifiedAndCarriesNotice(){
  var card=FundCoach.card(Map.of(),TODAY);
  assertEquals(false,card.get("qualified"));assertTrue(((String)card.get("notice")).contains("not personalised investment advice"));
 }
}
