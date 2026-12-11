package com.trading.market;
import static org.junit.jupiter.api.Assertions.*;
import com.trading.market.FundGrowthLine.Obs;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;

class FundGrowthLineTest {
 static final LocalDate TODAY=LocalDate.of(2026,12,11);
 /** Daily NAV, growing 0.1% a day from 50 for the given number of days, ending today. */
 static List<Obs> daily(int days,double start){
  List<Obs> out=new ArrayList<>();double nav=start;
  for(int i=days;i>=0;i--){out.add(new Obs(TODAY.minusDays(i),nav));nav*=1.001;}
  return out;
 }
 static List<Obs> scaled(List<Obs> base,double factor,double drift){
  List<Obs> out=new ArrayList<>();double k=factor;
  for(Obs o:base){out.add(new Obs(o.date(),o.nav()*k));k*=1+drift;}
  return out;
 }
 @SuppressWarnings("unchecked") static List<Double> list(Map<String,Object> m,String k){return (List<Double>)m.get(k);}

 @Test void indexesToOneHundredAtTheStartOfTheLongestWindow(){
  var out=FundGrowthLine.build(daily(2000,50),Map.of(),TODAY);   // more than 5 years of rows
  assertEquals("AVAILABLE",out.get("status"));assertEquals("Past results only",out.get("label"));
  assertEquals(100.0,list(out,"fund").getFirst());
  assertEquals(TODAY.minusYears(5).toString(),out.get("start_date"));        // never longer than 5 years
  var full=daily(2000,50);double base=full.stream().filter(o->o.date().equals(TODAY.minusYears(5))).findFirst().get().nav();
  assertEquals(Math.round(full.getLast().nav()/base*10000)/100.0,list(out,"fund").getLast());
 }
 @Test void usesAllHistoryWhenShorterThanFiveYears(){
  var out=FundGrowthLine.build(daily(800,50),Map.of(),TODAY);
  assertEquals(TODAY.minusDays(800).toString(),out.get("start_date"));assertEquals(100.0,list(out,"fund").getFirst());
 }
 @Test void samplesOnePointAWeekAndEndsOnTheLatestNav(){
  var out=FundGrowthLine.build(daily(703,50),Map.of(),TODAY);
  var dates=(List<String>)out.get("dates");
  assertEquals(100+1+1,dates.size());                         // 100 weekly steps from the start, the start itself, and the last NAV date
  assertEquals(TODAY.toString(),dates.getLast());
  for(int i=1;i<dates.size()-1;i++)assertEquals(7,java.time.temporal.ChronoUnit.DAYS.between(LocalDate.parse(dates.get(i-1)),LocalDate.parse(dates.get(i))));
  assertEquals(dates.size(),list(out,"fund").size());
 }
 @Test void everyPointIsARealNavNeverAnEstimate(){
  var rows=daily(700,50);
  rows.removeIf(o->o.date().getDayOfWeek().getValue()>5);     // no weekend NAVs
  var out=FundGrowthLine.build(rows,Map.of(),TODAY);
  var navs=new HashSet<Double>();double base=rows.get(0).nav();
  for(Obs o:rows)navs.add(Math.round(o.nav()/rows.get(0).nav()*10000)/100.0);
  for(Double v:list(out,"fund"))assertTrue(navs.contains(v),"invented value "+v);
 }
 @Test void aGapOverFourteenDaysOrShortHistoryGivesNotEnoughHistory(){
  var gapped=daily(700,50);gapped.removeIf(o->o.date().isAfter(TODAY.minusDays(400))&&o.date().isBefore(TODAY.minusDays(384)));  // 16-day hole
  var out=FundGrowthLine.build(gapped,Map.of(),TODAY);
  assertEquals("NOT_ENOUGH_HISTORY",out.get("status"));assertEquals("Not enough history yet",out.get("text"));
  assertNull(out.get("fund"));
  var edge=daily(700,50);edge.removeIf(o->o.date().isAfter(TODAY.minusDays(400))&&o.date().isBefore(TODAY.minusDays(385)));       // 15-day step: over
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(edge,Map.of(),TODAY).get("status"));
  var ok=daily(700,50);ok.removeIf(o->o.date().isAfter(TODAY.minusDays(400))&&o.date().isBefore(TODAY.minusDays(386)));              // 14-day step: allowed
  assertEquals("AVAILABLE",FundGrowthLine.build(ok,Map.of(),TODAY).get("status"));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(daily(300,50),Map.of(),TODAY).get("status"));    // under a year
  assertEquals("AVAILABLE",FundGrowthLine.build(daily(365,50),Map.of(),TODAY).get("status"));
  assertEquals("AVAILABLE",FundGrowthLine.build(daily(364,50),Map.of(),TODAY).get("status"));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(daily(363,50),Map.of(),TODAY).get("status"));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(List.of(),Map.of(),TODAY).get("status"));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(null,null,TODAY).get("status"));
 }
 @Test void aStaleOrFutureSeriesIsRejected(){
  var stale=daily(700,50);stale.removeIf(o->o.date().isAfter(TODAY.minusDays(8)));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(stale,Map.of(),TODAY).get("status"));
  var future=new ArrayList<>(daily(700,50));future.add(new Obs(TODAY.plusDays(1),99));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(future,Map.of(),TODAY).get("status"));
  var bad=new ArrayList<>(daily(700,50));bad.set(100,new Obs(bad.get(100).date(),-1));
  assertEquals("NOT_ENOUGH_HISTORY",FundGrowthLine.build(bad,Map.of(),TODAY).get("status"));
 }
 @Test void similarMedianIsIndexedTheSameWayWhenFourOrMorePeersCoverTheWeeks(){
  var fund=daily(700,50);Map<Long,List<Obs>> peers=new HashMap<>();
  for(long c=1;c<=5;c++)peers.put(c,scaled(daily(700,20+c*10),1,0.0002*c));
  var out=FundGrowthLine.build(fund,peers,TODAY);
  assertEquals(5,out.get("similar_count"));assertNull(out.get("similar_median_note"));
  var m=list(out,"similar_median");assertEquals(100.0,m.getFirst());assertEquals(list(out,"fund").size(),m.size());
  // the middle peer by growth is c=3: growth 0.1% + 0.06% a day
  var mid=peers.get(3L);double expect=Math.round(mid.getLast().nav()/mid.getFirst().nav()*10000)/100.0;
  assertEquals(expect,m.getLast());
 }
 @Test void medianIsOmittedWithANoteWhenTooFewPeersOrPeersWithGaps(){
  Map<Long,List<Obs>> peers=new HashMap<>();
  for(long c=1;c<=3;c++)peers.put(c,daily(700,30));
  var out=FundGrowthLine.build(daily(700,50),peers,TODAY);
  assertEquals("AVAILABLE",out.get("status"));assertNull(out.get("similar_median"));assertNotNull(out.get("similar_median_note"));
  peers.put(4L,daily(700,30));
  assertNotNull(FundGrowthLine.build(daily(700,50),peers,TODAY).get("similar_median"));      // four similar funds are enough
  for(long c=5;c<=8;c++)peers.put(c,daily(700,30));
  assertEquals(8,FundGrowthLine.build(daily(700,50),peers,TODAY).get("similar_count"));
  var holed=daily(700,30);holed.removeIf(o->o.date().isAfter(TODAY.minusDays(300))&&o.date().isBefore(TODAY.minusDays(270)));
  for(long c=4;c<=8;c++)peers.put(c,holed);
  assertNull(FundGrowthLine.build(daily(700,50),peers,TODAY).get("similar_median"));       // five peers dropped, three left
  var young=daily(200,30);peers.put(4L,young);                                              // a peer that did not exist at the start
  assertFalse(FundGrowthLine.peerCovers(young,FundGrowthLine.grid(TODAY.minusDays(700),TODAY)));
 }
 @Test void aShortHistoryFundWithLongPeersUsesItsOwnStart(){
  Map<Long,List<Obs>> peers=new HashMap<>();for(long c=1;c<=5;c++)peers.put(c,daily(2000,30+c));
  var out=FundGrowthLine.build(daily(500,50),peers,TODAY);
  assertEquals(5,out.get("similar_count"));assertEquals(100.0,list(out,"similar_median").getFirst());
 }
 @Test void theSeriesCarriesPublicValuesOnly(){
  var out=FundGrowthLine.build(daily(700,50),Map.of(),TODAY);
  assertEquals(Set.of("status","label","start_date","end_date","years","dates","fund","similar_median_note"),out.keySet());
  String text=out.toString().toLowerCase();
  for(String banned:List.of("amount","units","invested","value_inr","quantity","weight","account","portfolio","pnl"))assertFalse(text.contains(banned),banned);
 }
 @Test void theCardCarriesTheLineAndOnlyWhenOneExists(){
  var holding=new HashMap<String,Object>();holding.put("fund_growth_line",FundGrowthLine.build(daily(700,50),Map.of(),TODAY));
  var card=FundCoach.card(holding,TODAY);
  assertEquals("AVAILABLE",((Map<?,?>)card.get("growth_line")).get("status"));
  assertFalse(FundCoach.card(new HashMap<>(),TODAY).containsKey("growth_line"));
 }
 @Test void theServiceReadsOnlyPublicRowsAndSaysNotEnoughHistoryForAShortFund(){
  var jdbc=org.mockito.Mockito.mock(org.springframework.jdbc.core.JdbcTemplate.class);
  var service=new FundHistoryResearchService(jdbc,org.mockito.Mockito.mock(AmfiFeedService.class));
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  var rows=new ArrayList<Map<String,Object>>();
  for(int i=100;i>=0;i--)rows.add(Map.of("nav_date",java.sql.Date.valueOf(today.minusDays(i)),"nav",java.math.BigDecimal.valueOf(10+i)));
  org.mockito.Mockito.when(jdbc.queryForList(org.mockito.ArgumentMatchers.contains("FROM mutual_fund_nav WHERE scheme_code=?"),org.mockito.ArgumentMatchers.<Object[]>any())).thenReturn(rows);
  assertEquals("NOT_ENOUGH_HISTORY",service.growthLine(1L).get("status"));
  org.mockito.Mockito.verify(jdbc,org.mockito.Mockito.never()).queryForList(org.mockito.ArgumentMatchers.contains("holding"),org.mockito.ArgumentMatchers.<Object[]>any());
 }
}
