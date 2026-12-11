package com.trading.market;

import static org.junit.jupiter.api.Assertions.*;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;

class HeldStockBriefingTest {
  static final LocalDate DAY=LocalDate.of(2026,12,10);
  static HeldStockBriefing.Item item(long id,String kind,String sector){
    return new HeldStockBriefing.Item(id,"NSE:INE"+id,"S"+id,kind,"MATERIAL",sector,"changed "+id,"why","next");
  }
  @Test void twoHoldingsInOneSectorShareOneGroupButCompanyEventsNever(){
    var items=List.of(item(1,"TECHNICAL","IT"),item(2,"TECHNICAL","IT"),item(3,"TECHNICAL","BANK"),item(4,"FINANCIAL_STATEMENTS","IT"),item(5,"FINANCIAL_STATEMENTS","IT"));
    var g=HeldStockBriefing.groups(items,20,DAY);
    assertEquals(g.get(1L),g.get(2L));assertNotNull(g.get(1L));
    assertNull(g.get(3L));assertNull(g.get(4L));assertNull(g.get(5L));
    assertTrue(g.get(1L).startsWith("sector:"));
  }
  @Test void aMarketWideMoveNeedsThreeHoldingsAndAShareOfThePortfolio(){
    var items=new ArrayList<HeldStockBriefing.Item>();
    for(int i=1;i<=3;i++)items.add(item(i,"TECHNICAL","S"+i));          // different sectors
    assertEquals(3,HeldStockBriefing.groups(items,9,DAY).values().stream().filter(v->v.startsWith("market:")).count());
    assertTrue(HeldStockBriefing.groups(items,11,DAY).isEmpty());        // 3 of 11 is under 30%
    assertTrue(HeldStockBriefing.groups(items.subList(0,2),4,DAY).isEmpty());
  }
  @Test void urgentAndLostEvidenceAreNeverGrouped(){
    var urgent=new HeldStockBriefing.Item(1,"NSE:A","A","TECHNICAL","URGENT","IT","w","y","n");
    var urgent2=new HeldStockBriefing.Item(2,"NSE:B","B","TECHNICAL","URGENT","IT","w","y","n");
    assertTrue(HeldStockBriefing.groups(List.of(urgent,urgent2),2,DAY).isEmpty());
    assertTrue(HeldStockBriefing.groups(List.of(item(1,"EVIDENCE_LOST","IT"),item(2,"EVIDENCE_LOST","IT")),2,DAY).isEmpty());
  }
  @Test void linesPutGroupsOnceAndKeepOrdinaryEventsSeparate(){
    var items=List.of(item(1,"TECHNICAL","IT"),item(2,"TECHNICAL","IT"),item(4,"FINANCIAL_STATEMENTS","IT"));
    var lines=HeldStockBriefing.lines(items,HeldStockBriefing.groups(items,20,DAY));
    assertEquals(2,lines.size());
    var group=lines.stream().filter(l->"SECTOR".equals(l.get("scope"))).findFirst().get();
    assertEquals(List.of("S1","S2"),group.get("holdings"));assertEquals(List.of(1L,2L),group.get("event_ids"));
    assertTrue(((String)group.get("what_changed")).contains("2 holdings"));
    assertEquals("HOLDING",lines.stream().filter(l->!"SECTOR".equals(l.get("scope"))).findFirst().get().get("scope"));
  }
  @Test void messageIsBoundedAndSaysItIsNotAnInstruction(){
    var lines=new ArrayList<Map<String,Object>>();
    for(int i=0;i<20;i++)lines.add(Map.of("what_changed","S"+i+": "+"x".repeat(300)));
    String m=HeldStockBriefing.message(lines,"Monitoring recovered.");
    assertTrue(m.length()<=1800);assertTrue(m.contains("20 developments"));
    assertTrue(HeldStockBriefing.message(lines.subList(0,1),null).contains("Research only, not a trade instruction."));
    assertTrue(HeldStockBriefing.message(lines.subList(0,1),null).startsWith("1 development "));
  }
}
