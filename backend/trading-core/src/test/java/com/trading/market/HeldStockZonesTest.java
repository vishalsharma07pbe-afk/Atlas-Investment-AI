package com.trading.market;

import static com.trading.market.HeldStockZones.*;
import static org.junit.jupiter.api.Assertions.*;
import java.math.BigDecimal;
import java.time.*;
import org.junit.jupiter.api.Test;

class HeldStockZonesTest {
  static final Instant T0=Instant.parse("2026-12-10T05:00:00Z");
  static BigDecimal p(String v){return new BigDecimal(v);}
  static final Bounds ENTRY=new Bounds(p("95"),p("100")),TARGET=new Bounds(p("130"),p("140")),RISK=new Bounds(p("80"),p("80"));

  @Test void firstObservationRecordsASideAndNeverSignals(){
    var s=step(Zone.ENTRY,ENTRY,null,p("97"),T0);
    assertEquals(Side.INSIDE,s.next().side());assertFalse(s.crossing());
    assertEquals(Side.OUTSIDE,step(Zone.ENTRY,ENTRY,null,p("120"),T0).next().side());
  }
  @Test void enteringAZoneSignalsOnceAndStartsACooldown(){
    var out=new State(Side.OUTSIDE,null);
    var in=step(Zone.ENTRY,ENTRY,out,p("99.5"),T0);
    assertTrue(in.crossing());assertEquals(Side.INSIDE,in.next().side());assertEquals(T0.plus(COOLDOWN),in.next().cooldownUntil());
    var again=step(Zone.ENTRY,ENTRY,in.next(),p("98"),T0.plusSeconds(60));
    assertFalse(again.crossing());
  }
  @Test void hoveringAtTheEdgeDoesNotFlipBecauseOfHysteresis(){
    State s=new State(Side.INSIDE,T0.plus(COOLDOWN));
    // just above the 100 edge but inside the 0.5% margin: still inside
    var near=step(Zone.ENTRY,ENTRY,s,p("100.4"),T0.plusSeconds(60));
    assertEquals(Side.INSIDE,near.next().side());assertFalse(near.exited());
    // clearly beyond 100*1.005=100.5
    var gone=step(Zone.ENTRY,ENTRY,s,p("100.6"),T0.plusSeconds(120));
    assertEquals(Side.OUTSIDE,gone.next().side());assertTrue(gone.exited());
    // below the lower edge by less than the margin is still inside; beyond it leaves
    assertEquals(Side.INSIDE,step(Zone.ENTRY,ENTRY,s,p("94.6"),T0).next().side());
    assertEquals(Side.OUTSIDE,step(Zone.ENTRY,ENTRY,s,p("94.4"),T0).next().side());
  }
  @Test void aPriceFlickeringAroundTheEdgeSignalsOnceInADay(){
    State s=null;int signals=0;Instant t=T0;
    var prices=new String[]{"101","99","101","99","100.2","99","101.0","99.9","101"};
    for(String price:prices){var st=step(Zone.ENTRY,ENTRY,s,p(price),t);if(st.crossing())signals++;s=st.next();t=t.plusSeconds(600);}
    assertEquals(1,signals);
  }
  @Test void reEnteringInsideTheCooldownIsSuppressedAndAfterItSignalsAgain(){
    State s=new State(Side.OUTSIDE,T0.plus(COOLDOWN));
    var early=step(Zone.ENTRY,ENTRY,s,p("98"),T0.plusSeconds(3600));
    assertFalse(early.crossing());assertTrue(early.suppressedByCooldown());assertEquals(Side.INSIDE,early.next().side());
    var late=step(Zone.ENTRY,ENTRY,new State(Side.OUTSIDE,T0.plus(COOLDOWN)),p("98"),T0.plus(COOLDOWN).plusSeconds(1));
    assertTrue(late.crossing());
  }
  @Test void targetAndRiskUseTheirOwnDirections(){
    assertTrue(step(Zone.TARGET,TARGET,new State(Side.OUTSIDE,null),p("131"),T0).crossing());
    assertFalse(step(Zone.TARGET,TARGET,new State(Side.OUTSIDE,null),p("129.9"),T0).crossing());
    assertTrue(step(Zone.RISK,RISK,new State(Side.OUTSIDE,null),p("79.9"),T0).crossing());
    assertFalse(step(Zone.RISK,RISK,new State(Side.OUTSIDE,null),p("80.1"),T0).crossing());
    // risk recovery needs the price to clear the level by the margin
    assertEquals(Side.INSIDE,step(Zone.RISK,RISK,new State(Side.INSIDE,null),p("80.3"),T0).next().side());
    assertEquals(Side.OUTSIDE,step(Zone.RISK,RISK,new State(Side.INSIDE,null),p("80.5"),T0).next().side());
  }
  @Test void withheldOrInvalidZonesHaveNoBounds() throws Exception{
    var m=HeldStockPlans.JSON;
    assertNull(bounds(m.readTree("{}"),Zone.ENTRY));
    assertNull(bounds(m.readTree("{\"entry\":{\"lower_inr\":110,\"upper_inr\":100}}"),Zone.ENTRY));
    assertNull(bounds(m.readTree("{\"risk_review_inr\":0}"),Zone.RISK));
    assertNotNull(bounds(m.readTree("{\"risk_review_inr\":80}"),Zone.RISK));
    assertNotNull(bounds(m.readTree("{\"target\":{\"lower_inr\":\"130\",\"upper_inr\":\"140\"}}"),Zone.TARGET));
  }
  @Test void constantsAreTheOnesTheSpecNames(){
    assertEquals(new BigDecimal("0.005"),HYSTERESIS);assertEquals(Duration.ofHours(24),COOLDOWN);
  }
}
