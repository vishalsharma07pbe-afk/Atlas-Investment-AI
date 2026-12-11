package com.trading.market;

import static com.trading.market.HeldStockPlans.*;
import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.*;
import org.junit.jupiter.api.Test;

class HeldStockChangeDetectorTest {
  private static List<HeldStockChangeDetector.Change> detect(ObjectNode a,ObjectNode b){return HeldStockChangeDetector.detect(a,b);}
  private static Set<String> kinds(List<HeldStockChangeDetector.Change> c){var s=new TreeSet<String>();c.forEach(x->s.add(x.kind()));return s;}

  @Test void priceMovesTimestampsAndRepeatedMissingEvidenceAreNotChanges(){
    var before=plan(h(1),h(2).action("INSUFFICIENT_EVIDENCE").reliability("INSUFFICIENT_EVIDENCE").drop("quarterly"));
    assertEquals(List.of(),detect(before,routine(before)));
    assertEquals(List.of(),detect(before,before.deepCopy()));
    // many sessions of the same missing evidence
    var next=before;for(int i=0;i<5;i++)next=routine(next);
    assertEquals(List.of(),detect(before,next));
  }
  @Test void anUnhashedRecordWhoseLookupDateAdvancesIsARefreshNotNews(){
    // Observed live: corporate_actions carried no source hash and its date rolled forward daily, producing a "material" event per holding.
    var a=plan(h(1).ref("corporate_actions","2026-12-10",null));
    assertEquals(List.of(),detect(a,plan(h(1).ref("corporate_actions","2026-12-11",null))));
    assertEquals(Set.of("CORPORATE_ACTION"),kinds(detect(a,plan(h(1).ref("corporate_actions","2026-12-11","e".repeat(64))))),"a source document appearing is news");
    var hashed=plan(h(1).ref("corporate_actions","2026-12-10","e".repeat(64)));
    assertEquals(Set.of("CORPORATE_ACTION"),kinds(detect(hashed,plan(h(1).ref("corporate_actions","2026-12-11","f".repeat(64))))));
    assertEquals(Set.of("CORPORATE_ACTION"),kinds(detect(hashed,plan(h(1).ref("corporate_actions","2026-12-11","e".repeat(64))))),"a re-dated hashed record is still a change");
  }
  @Test void technicalAndPriceDatesAreRoutineEvenWhenTheyAdvance(){
    var a=plan(h(1));
    var b=plan(h(1).ref("price","2026-12-11",null).ref("technical","2026-12-11","b".repeat(64)));
    assertEquals(List.of(),detect(a,b));
  }
  @Test void aDifferentStanceIsOneExplainedDecisionChangeWithReferences(){
    var a=plan(h(1));
    var b=plan(h(1).action("EXIT_REVIEW").thesis("BROKEN").material(true).ref("quarterly","2026-12-31","c".repeat(64)));
    var changes=detect(a,b);
    assertEquals(Set.of("DECISION_CHANGE","FINANCIAL_STATEMENTS"),kinds(changes));
    var d=changes.stream().filter(c->c.kind().equals("DECISION_CHANGE")).findFirst().get();
    assertEquals("URGENT",d.severity());
    assertTrue(d.what().contains("hold monitor")&&d.what().contains("exit review")&&d.what().contains("stable")&&d.what().contains("broken"),d.what());
    assertFalse(d.why().isBlank());assertTrue(d.next().contains("First check"),d.next());
    var f=changes.stream().filter(c->c.kind().equals("FINANCIAL_STATEMENTS")).findFirst().get();
    var ref=f.evidence().get(0);
    assertEquals("quarterly",ref.get("id"));assertEquals("2026-12-31",ref.get("as_of"));assertEquals("c".repeat(64),ref.get("source_sha256"));
    assertEquals("2026-09-30",ref.get("previous_as_of"));
    assertTrue(f.what().contains("quarterly")&&f.what().contains("2026-12-31"),f.what());
    assertEquals("MATERIAL",f.severity());
  }
  @Test void urgentNeedsAMaterialEventAndReliableEvidence(){
    var a=plan(h(1));
    assertEquals("MATERIAL",detect(a,plan(h(1).action("EXIT_REVIEW"))).get(0).severity());                       // no material event
    assertEquals("MATERIAL",detect(a,plan(h(1).action("EXIT_REVIEW").material(true).reliability("LIMITED"))).get(0).severity());
    assertEquals("URGENT",detect(a,plan(h(1).action("REDUCE_EXPOSURE").material(true).reliability("MODERATE"))).get(0).severity());
    assertEquals("INFO",detect(a,plan(h(1).action("INSUFFICIENT_EVIDENCE").reliability("INSUFFICIENT_EVIDENCE"))).get(0).severity());
  }
  @Test void thesisAloneIsAChangeButNotDuplicatedWithAStanceChange(){
    var a=plan(h(1));
    assertEquals(Set.of("THESIS_CHANGE"),kinds(detect(a,plan(h(1).thesis("WEAKENING")))));
    assertEquals(Set.of("DECISION_CHANGE"),kinds(detect(a,plan(h(1).thesis("WEAKENING").action("PAUSE_ADDITIONAL_INVESTMENT")))));
  }
  @Test void newOrReplacedEvidenceMapsToItsKindAndSameRecordsDoNotChange(){
    var a=plan(h(1));
    var b=plan(h(1).ref("governance","2026-12-01","d".repeat(64)).ref("valuation","2026-12-02","e".repeat(64)).ref("corporate_actions","2026-12-03","f".repeat(64)));
    assertEquals(Set.of("GOVERNANCE","VALUATION","CORPORATE_ACTION"),kinds(detect(a,b)));
    assertEquals(List.of(),detect(b,plan(h(1).ref("governance","2026-12-01","d".repeat(64)).ref("valuation","2026-12-02","e".repeat(64)).ref("corporate_actions","2026-12-03","f".repeat(64)))));
    assertEquals("URGENT",detect(a,plan(h(1).material(true).ref("governance","2026-12-01","d".repeat(64)))).stream().filter(c->c.kind().equals("GOVERNANCE")).findFirst().get().severity());
  }
  @Test void lostEvidenceIsInfoOnlyAndNeverActionable(){
    var changes=detect(plan(h(1)),plan(h(1).drop("quarterly")));
    assertEquals(Set.of("EVIDENCE_LOST"),kinds(changes));assertEquals("INFO",changes.get(0).severity());
  }
  @Test void exchangeAnnouncementsCountOnceAndBoardApprovalsBelongToResults(){
    var a=plan(h(1));
    var b=plan(h(1).event("EXCHANGE_ANNOUNCEMENT_PUBLICATION","2026-12-09","1".repeat(64)).event("ISSUER_RESULTS_BOARD_APPROVAL","2026-12-08","2".repeat(64)));
    var changes=detect(a,b);
    assertEquals(Set.of("COMPANY_ANNOUNCEMENT"),kinds(changes));
    assertEquals(1,changes.size());
    assertEquals(List.of(),detect(b,b.deepCopy()));
  }
  @Test void onlyTheTimingCategoryChangesNotTheLevels(){
    assertEquals(Set.of("TECHNICAL"),kinds(detect(plan(h(1).timing("LIMITED")),plan(h(1).timing("WEAK")))));
    assertEquals(List.of(),detect(plan(h(1).timing("INSUFFICIENT_EVIDENCE")),plan(h(1).timing("WEAK"))));
  }
  @Test void exposureAndCapitalStatusesAreChangesButAmountsAreNot(){
    assertEquals(Set.of("PORTFOLIO_EXPOSURE"),kinds(detect(plan(h(1)),plan(h(1).reduction("OWNER_EXPOSURE_REVIEW_REQUIRED")))));
    assertEquals(Set.of("OWNER_CAPITAL"),kinds(detect(plan(h(1)),plan(h(1).averaging("CONDITIONAL_SHARED_ALLOCATION")))));
  }
  @Test void newHoldingsAndRemovedHoldingsAreBaselinesNotChanges(){
    assertEquals(List.of(),detect(plan(h(1)),plan(h(1),h(2).action("EXIT_REVIEW"))));
    assertEquals(List.of(),detect(plan(h(1),h(2)),plan(h(1))));
  }
  @Test void signaturesAreStableAndDistinctForDistinctEvidence(){
    var a=plan(h(1));
    var one=detect(a,plan(h(1).ref("quarterly","2026-12-31","c".repeat(64)))).get(0);
    var again=detect(a,plan(h(1).ref("quarterly","2026-12-31","c".repeat(64)))).get(0);
    var other=detect(a,plan(h(1).ref("quarterly","2026-12-31","9".repeat(64)))).get(0);
    assertEquals(one.signature(),again.signature());assertNotEquals(one.signature(),other.signature());
    assertEquals(64,one.signature().length());
  }
  @Test void resultsCarryNothingPrivate(){
    var a=plan(h(1));
    var text=detect(a,plan(h(1).action("EXIT_REVIEW").material(true).ref("quarterly","2026-12-31","c".repeat(64)))).toString().toLowerCase();
    for(String banned:List.of("quantity","average","cost","verified_mark","pnl","profit and loss"))assertFalse(text.contains(banned),banned);
  }
}
