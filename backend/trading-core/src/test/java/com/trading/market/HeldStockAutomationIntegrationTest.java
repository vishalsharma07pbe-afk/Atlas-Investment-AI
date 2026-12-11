package com.trading.market;

import static com.trading.market.HeldStockPlans.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.PlatformTransactionManager;
import org.testcontainers.containers.PostgreSQLContainer;

/** Batch 4 acceptance on a real database: unchanged portfolios stay silent across refreshes and restarts, genuine events
 * stay visible, stale evidence cannot act, and state survives a restart. Generic fixtures only. */
@SpringBootTest(properties={"ATLAS_JWT_SECRET=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=","atlas.market.freshness.enabled=false","atlas.alerts.scheduler.enabled=false"})
class HeldStockAutomationIntegrationTest {
  static final String EXTERNAL=System.getenv("TEST_DATABASE_URL");
  static final PostgreSQLContainer<?> PG=EXTERNAL==null?new PostgreSQLContainer<>("postgres:16-alpine").withInitScript("test-schema.sql"):null;
  static {if(PG!=null)PG.start();}
  @AfterAll static void stop(){if(PG!=null)PG.stop();}
  @DynamicPropertySource static void props(DynamicPropertyRegistry r){
    r.add("spring.datasource.url",()->EXTERNAL!=null?EXTERNAL:PG.getJdbcUrl());
    r.add("spring.datasource.username",()->EXTERNAL!=null?System.getenv("TEST_DATABASE_USERNAME"):PG.getUsername());
    r.add("spring.datasource.password",()->EXTERNAL!=null?System.getenv("TEST_DATABASE_PASSWORD"):PG.getPassword());
  }
  @Autowired JdbcTemplate db;
  @Autowired ObjectMapper json;
  @Autowired PlatformTransactionManager tm;

  /** Owners from earlier tests share this database; park them so each test only runs its own owners. */
  @BeforeEach void parkEarlierOwners(){db.update("UPDATE held_stock_automation_state SET next_attempt_at='2100-01-01'");}

  static final ZoneId IST=MarketCalendarService.IST;
  static Instant at(int day,int hour,int minute){return LocalDate.of(2026,12,day).atTime(hour,minute).atZone(IST).toInstant();}

  /** A restart is a new service object over the same database. Nothing is carried in memory. */
  HeldStockAutomationService restart(){return new HeldStockAutomationService(db,json,tm,18);}

  UUID owner(){
    UUID id=UUID.randomUUID();
    db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",id,id+"@example.test");
    return id;
  }
  long revision(UUID owner,ObjectNode plan,Instant generated,Instant checked){
    return db.queryForObject("""
      INSERT INTO held_stock_decision_revisions(user_id,methodology,owner_inputs,evidence_fingerprint,generated_at,checked_at,plan)
      VALUES(?,'HELD-STOCK-DECISION-2','inputs',?,?,?,?::jsonb) RETURNING id
      """,Long.class,owner,UUID.randomUUID().toString(),Timestamp.from(generated),Timestamp.from(checked),plan.toString());
  }
  long revision(UUID owner,ObjectNode plan,Instant now){return revision(owner,plan,now,now);}
  static List<H> thirty(){var l=new ArrayList<H>();for(long i=1;i<=30;i++)l.add(h(i).sector("SECTOR_"+(i%6)).entry("90","95").target("150","160").risk("70"));return l;}
  int notifications(UUID owner){return db.queryForObject("SELECT count(*) FROM user_notification_history WHERE user_id=? AND source_code='ATLAS_HELD_STOCK_AUTOMATION'",Integer.class,owner);}
  /** Change alerts and briefings only; the single portfolio-level status message is counted separately. */
  int alerts(UUID owner){return db.queryForObject("SELECT count(*) FROM user_notification_history WHERE user_id=? AND source_code='ATLAS_HELD_STOCK_AUTOMATION' AND dedupe_key NOT LIKE 'held-auto:health:%'",Integer.class,owner);}
  int events(UUID owner){return db.queryForObject("SELECT count(*) FROM held_stock_change_events WHERE user_id=?",Integer.class,owner);}
  int events(UUID owner,String where){return db.queryForObject("SELECT count(*) FROM held_stock_change_events WHERE user_id=? AND "+where,Integer.class,owner);}

  // ------------------------------------------------------------------------------------------------------------

  @Test void thirtyUnchangedHoldingsStaySilentAcrossManyRefreshesAndRestarts(){
    UUID owner=owner();
    var base=plan(thirty());
    Instant t=at(10,9,30);
    revision(owner,base,t);
    var service=restart();service.runDue(t);                 // baseline
    ObjectNode current=base;
    int restarts=0;
    for(int cycle=1;cycle<=240;cycle++){                       // four minutes apart, across three days and every briefing hour
      t=t.plus(Duration.ofMinutes(4)).plus(cycle%90==0?Duration.ofHours(6):Duration.ZERO);
      current=routine(current);                               // prices and timestamps move, nothing else
      if(cycle%3==0)revision(owner,current,t);                // the decision service writes a revision when marks change
      else db.update("UPDATE held_stock_decision_revisions SET checked_at=? WHERE id=(SELECT max(id) FROM held_stock_decision_revisions WHERE user_id=?)",Timestamp.from(t),owner);
      if(cycle%7==0){service=restart();restarts++;}
      service.runDue(t);
    }
    assertTrue(restarts>=30);
    assertEquals(0,events(owner),"no change events for unchanged holdings: "+db.queryForList("SELECT kind,severity,state,summary->>'what_changed' AS w FROM held_stock_change_events WHERE user_id=? LIMIT 2",owner));
    assertEquals(0,notifications(owner),"zero repetitive threshold notifications");
    assertEquals(0,db.queryForObject("SELECT count(*) FROM held_stock_briefings WHERE user_id=?",Integer.class,owner),"a quiet portfolio gets no briefing");
    assertEquals(0,db.queryForObject("SELECT count(*) FROM held_stock_zone_states WHERE user_id=? AND side='INSIDE'",Integer.class,owner));
  }

  @Test void repeatedMissingEvidenceAcrossHoldingsNeverAlerts(){
    UUID owner=owner();
    var rows=new ArrayList<H>();
    for(long i=1;i<=30;i++)rows.add(h(i).action("INSUFFICIENT_EVIDENCE").reliability("INSUFFICIENT_EVIDENCE").drop("quarterly"));
    Instant t=at(10,9,0);revision(owner,plan(rows),t);restart().runDue(t);
    for(int i=0;i<60;i++){t=t.plusSeconds(240);revision(owner,routine(plan(rows)),t);restart().runDue(t);}
    t=at(10,18,30);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(0,events(owner));assertEquals(0,notifications(owner));
  }

  @Test void aGenuineCompanyEventIsExplainedPersistedAndDeliveredOnceInTheBriefing(){
    UUID owner=owner();
    var rows=thirty();Instant t=at(10,9,30);
    long first=revision(owner,plan(rows),t);restart().runDue(t);
    rows.get(4).ref("quarterly","2026-12-31","c".repeat(64));
    t=at(10,10,0);long second=revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(1,events(owner,"state='OPEN' AND kind='FINANCIAL_STATEMENTS'"));
    var e=db.queryForMap("SELECT summary::text AS summary,signature,from_revision,to_revision FROM held_stock_change_events WHERE user_id=?",owner);
    var summary=decode((String)e.get("summary"));
    assertEquals(first,((Number)e.get("from_revision")).longValue());assertEquals(second,((Number)e.get("to_revision")).longValue());
    assertEquals("c".repeat(64),summary.at("/evidence_references/0/source_sha256").asText());
    assertEquals("2026-09-30",summary.at("/evidence_references/0/previous_as_of").asText());
    assertEquals("2026-12-31",summary.at("/evidence_references/0/as_of").asText());
    assertFalse(summary.path("why_it_matters").asText().isBlank());assertFalse(summary.path("review_next").asText().isBlank());
    assertEquals(0,notifications(owner),"material, not urgent: waits for the briefing");
    for(int i=0;i<18;i++){t=t.plus(Duration.ofMinutes(30));revision(owner,routine(plan(rows)),t);restart().runDue(t);}   // through 18:00 IST
    assertEquals(1,notifications(owner));
    assertEquals(1,db.queryForObject("SELECT count(*) FROM held_stock_briefings WHERE user_id=? AND kind='DAILY'",Integer.class,owner));
    var note=db.queryForMap("SELECT title,message,details::text AS details FROM user_notification_history WHERE user_id=?",owner);
    assertEquals("Daily portfolio briefing",note.get("title"));
    assertTrue(((String)note.get("message")).contains("STK5")&&((String)note.get("message")).contains("Research only"));
    var details=decode((String)note.get("details"));      // the existing inbox links to the stock and acknowledges these events
    assertEquals(1,details.path("event_ids").size());assertEquals("STK5",details.at("/symbols/0").asText());
    assertEquals(db.queryForObject("SELECT id FROM held_stock_change_events WHERE user_id=?",Long.class,owner),details.at("/event_ids/0").asLong());
    // another day, nothing new: no second briefing, restart or not
    for(int i=0;i<30;i++){t=t.plus(Duration.ofHours(1));revision(owner,routine(plan(rows)),t);restart().runDue(t);}
    assertEquals(1,notifications(owner));
  }

  @Test void crashBeforeTheCursorMovedReplaysWithoutDuplicatingEventsOrNotifications(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    rows.get(2).ref("governance","2026-12-02","d".repeat(64));
    t=at(10,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    int before=events(owner);assertEquals(1,before);
    long cursor=db.queryForObject("SELECT last_processed_revision FROM held_stock_automation_state WHERE user_id=?",Long.class,owner);
    db.update("UPDATE held_stock_automation_state SET last_processed_revision=? WHERE user_id=?",cursor-1,owner);   // as if the run died before saving
    restart().runDue(t.plusSeconds(60));
    assertEquals(before,events(owner));
    t=at(10,18,10);revision(owner,routine(plan(rows)),t);restart().runDue(t);
    db.update("UPDATE held_stock_automation_state SET last_processed_revision=? WHERE user_id=?",cursor-1,owner);
    restart().runDue(t.plusSeconds(60));
    assertEquals(1,notifications(owner));
  }

  @Test void oneSectorDevelopmentGroupsIntoOneLineAndADistinctCompanyEventStaysSeparate(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    for(H x:rows)if(x.id%6==0)x.timing("WEAK");                        // five holdings share SECTOR_0
    rows.get(0).ref("governance","2026-12-02","d".repeat(64));            // an unrelated company event in SECTOR_1
    t=at(10,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(6,events(owner),"every event stays recorded");
    assertEquals(5,events(owner,"kind='TECHNICAL' AND group_key LIKE 'sector:%'"));
    assertEquals(0,events(owner,"kind='GOVERNANCE' AND group_key IS NOT NULL"));
    t=at(10,18,5);revision(owner,routine(plan(rows)),t);restart().runDue(t);
    assertEquals(1,notifications(owner),"one briefing, not six alerts");
    var lines=decode(db.queryForObject("SELECT content::text FROM held_stock_briefings WHERE user_id=?",String.class,owner)).path("lines");
    assertEquals(2,lines.size());
    int sector=0,holding=0;for(var l:lines){if("SECTOR".equals(l.path("scope").asText())){sector++;assertEquals(5,l.path("holdings").size());}else holding++;}
    assertEquals(1,sector);assertEquals(1,holding);
  }

  @Test void aMarketWideMoveAcrossSectorsGroupsOnceAtThePortfolioLevel(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    for(H x:rows)if(x.id<=12)x.timing("WEAK");                          // 12 of 30, spread over all six sectors
    t=at(10,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(12,events(owner,"group_key LIKE 'market:%'"));
    t=at(10,18,5);revision(owner,routine(plan(rows)),t);restart().runDue(t);
    var lines=decode(db.queryForObject("SELECT content::text FROM held_stock_briefings WHERE user_id=?",String.class,owner)).path("lines");
    assertEquals(1,lines.size());assertEquals("MARKET",lines.get(0).path("scope").asText());assertEquals(12,lines.get(0).path("holdings").size());
  }

  @Test void anUrgentValidatedEventIsImmediateOnceAndRespectsPreferences(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    rows.get(7).action("EXIT_REVIEW").thesis("BROKEN").material(true).reliability("HIGH");
    t=at(10,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(1,notifications(owner));
    var note=db.queryForMap("SELECT title,message FROM user_notification_history WHERE user_id=?",owner);
    assertTrue(((String)note.get("title")).contains("STK8"));
    String message=((String)note.get("message")).toLowerCase();
    assertFalse(message.matches("(?s).*\\b(buy|sell now|sell it)\\b.*"));assertTrue(message.contains("not a trade instruction"));
    for(int i=0;i<20;i++){t=t.plusSeconds(240);revision(owner,routine(plan(rows)),t);restart().runDue(t);}
    assertEquals(1,notifications(owner),"not repeated on later refreshes");
    // another owner who turned immediate alerts off gets it in the briefing instead
    UUID quiet=owner();revision(quiet,plan(thirty()),at(11,9,30));restart().runDue(at(11,9,30));
    restart().setPreferences(quiet,false,true,false);
    var changed=thirty();changed.get(7).action("EXIT_REVIEW").thesis("BROKEN").material(true);
    revision(quiet,plan(changed),at(11,10,0));restart().runDue(at(11,10,0));
    assertEquals(0,notifications(quiet));
    revision(quiet,routine(plan(changed)),at(11,18,5));restart().runDue(at(11,18,5));
    assertEquals(1,notifications(quiet));
    assertEquals("Daily portfolio briefing",db.queryForObject("SELECT title FROM user_notification_history WHERE user_id=?",String.class,quiet));
    // and with every channel off nothing is delivered, though the event remains visible
    UUID none=owner();restart().setPreferences(none,false,false,false);revision(none,plan(thirty()),at(12,9,30));restart().runDue(at(12,9,30));
    revision(none,plan(changed),at(12,10,0));restart().runDue(at(12,10,0));revision(none,routine(plan(changed)),at(12,18,30));restart().runDue(at(12,18,30));
    assertEquals(0,notifications(none));assertEquals(1,events(none,"state='OPEN'"));
  }

  @Test void aSecondUrgentEventForTheSameHoldingInsideTheFlapWindowGoesToTheBriefing(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    rows.get(3).material(true);revision(owner,plan(rows),t);restart().runDue(t);
    rows.get(3).ref("governance","2026-12-01","d".repeat(64));
    t=at(10,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(1,alerts(owner));
    rows.get(3).ref("governance","2026-12-02","e".repeat(64));
    t=at(10,11,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(1,alerts(owner),"a second urgent item within six hours is not a second immediate alert");
    assertEquals(1,events(owner,"state='OPEN' AND notified_at IS NULL AND severity='URGENT'"));
    t=at(10,18,10);revision(owner,routine(plan(rows)),t);restart().runDue(t);
    assertEquals(2,alerts(owner),"it appears in the daily briefing");
    // after the window, a new distinct urgent event is immediate again
    rows.get(3).ref("governance","2026-12-05","f".repeat(64));
    t=at(11,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(3,alerts(owner));
  }

  @Test void evidenceThatFlipsBackAndForthDoesNotRepeatTheSameEvent(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    for(int round=0;round<4;round++){
      rows.get(6).ref("quarterly","2026-12-31","c".repeat(64));
      t=t.plusSeconds(600);revision(owner,plan(rows),t);restart().runDue(t);
      rows.get(6).ref("quarterly","2026-09-30","a".repeat(60)+"0007");        // back to the original record
      t=t.plusSeconds(600);revision(owner,plan(rows),t);restart().runDue(t);
    }
    assertEquals(2,events(owner,"kind='FINANCIAL_STATEMENTS'"),"each distinct record is reported once, however often a provider flips");
  }

  @Test void staleEvidenceCannotActAndRevalidationDecides(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    // the new plan was last checked two hours before the automation looks at it
    rows.get(1).action("EXIT_REVIEW").thesis("BROKEN").material(true);
    Instant generated=at(10,10,0);long id=revision(owner,plan(rows),generated,generated);
    restart().runDue(generated.plus(Duration.ofHours(2)));
    assertEquals(1,events(owner,"state='PENDING_REVALIDATION' AND severity='URGENT'"));
    assertEquals(0,alerts(owner),"a stale plan cannot raise an actionable alert (the single portfolio-level status is separate)");
    // a fresh revision that still shows the stance promotes it, then delivers once
    Instant later=generated.plus(Duration.ofHours(2).plusMinutes(5));revision(owner,routine(plan(rows)),later);restart().runDue(later);
    assertEquals(1,events(owner,"state='OPEN' AND severity='URGENT'"));assertEquals(1,alerts(owner));
    // a different case: stance reverts before revalidation, so the held-back event expires and nothing is sent
    UUID other=owner();var r2=thirty();revision(other,plan(r2),at(11,9,30));restart().runDue(at(11,9,30));
    r2.get(1).action("EXIT_REVIEW").thesis("BROKEN").material(true);
    revision(other,plan(r2),at(11,10,0));restart().runDue(at(11,12,30));
    assertEquals(1,events(other,"state='PENDING_REVALIDATION'"));
    revision(other,plan(thirty()),at(11,12,40));restart().runDue(at(11,12,41));
    assertEquals(0,events(other,"state='PENDING_REVALIDATION'"));assertEquals(1,events(other,"state='EXPIRED'"));assertEquals(0,alerts(other));
    // a stale price record also withholds
    UUID third=owner();var r3=thirty();revision(third,plan(r3),at(12,9,30));restart().runDue(at(12,9,30));
    r3.get(2).action("EXIT_REVIEW").thesis("BROKEN").material(true).priceStatus("STALE");
    revision(third,plan(r3),at(12,10,0));restart().runDue(at(12,10,1));
    assertEquals(1,events(third,"state='PENDING_REVALIDATION'"));assertEquals(0,alerts(third));
    // insufficient evidence reliability also withholds
    UUID fourth=owner();var r4=thirty();revision(fourth,plan(r4),at(12,9,30));restart().runDue(at(12,9,30));
    r4.get(3).action("REDUCE_EXPOSURE").material(true).reliability("LIMITED");
    revision(fourth,plan(r4),at(12,10,0));restart().runDue(at(12,10,1));
    assertEquals(0,alerts(fourth));
  }

  @Test void acknowledgementCooldownSupersessionAndRecoveryPersistAcrossRestarts(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    rows.get(4).ref("quarterly","2026-12-31","c".repeat(64));
    t=at(10,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    long first=db.queryForObject("SELECT id FROM held_stock_change_events WHERE user_id=?",Long.class,owner);
    assertTrue(restart().acknowledge(owner,first,t));
    assertEquals("ACKNOWLEDGED",db.queryForObject("SELECT state FROM held_stock_change_events WHERE id=?",String.class,first));
    assertFalse(restart().acknowledge(owner,first,t),"already acknowledged");
    assertNotNull(db.queryForObject("SELECT cooldown_until FROM held_stock_change_events WHERE id=?",Timestamp.class,first));
    // a different, later result is a different event, so it is visible even inside the acknowledgement window
    rows.get(4).ref("quarterly","2027-03-31","9".repeat(64));
    t=at(11,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(2,events(owner,"kind='FINANCIAL_STATEMENTS'"));assertEquals(1,events(owner,"kind='FINANCIAL_STATEMENTS' AND state='OPEN'"));
    // supersession: a third one replaces the open second one and keeps the history
    rows.get(4).ref("quarterly","2027-06-30","8".repeat(64));
    t=at(12,10,0);revision(owner,plan(rows),t);restart().runDue(t);
    assertEquals(1,events(owner,"state='SUPERSEDED'"));
    long open=db.queryForObject("SELECT id FROM held_stock_change_events WHERE user_id=? AND state='OPEN'",Long.class,owner);
    assertEquals(open,db.queryForObject("SELECT superseded_by FROM held_stock_change_events WHERE user_id=? AND state='SUPERSEDED'",Long.class,owner));
    // acknowledgement is owner-scoped
    UUID other=owner();assertFalse(restart().acknowledge(other,open,t));
    assertEquals("OPEN",db.queryForObject("SELECT state FROM held_stock_change_events WHERE id=?",String.class,open));
  }

  @Test void priceZoneCrossingUsesHysteresisCooldownFreshEvidenceAndNeverRecommendsATrade(){
    UUID owner=owner();
    var h1=h(1).entry("95","100").mark("120");
    Instant t=at(10,9,30);revision(owner,plan(h1),t);restart().runDue(t);
    assertEquals(0,events(owner));
    // enters the entry range: one observation event, revalidated against the current plan
    t=at(10,10,0);revision(owner,plan(h(1).entry("95","100").mark("98").priceDate("2026-12-10")),t);restart().runDue(t);
    assertEquals(1,events(owner,"kind='PRICE_ZONE_CROSSING' AND state='OPEN'"));
    var summary=decode(db.queryForObject("SELECT summary::text FROM held_stock_change_events WHERE user_id=?",String.class,owner));
    String words=(summary.path("what_changed").asText()+" "+summary.path("why_it_matters").asText()+" "+summary.path("review_next").asText()).toLowerCase();
    assertFalse(words.matches("(?s).*\\b(buy|sell|accumulate|average down|book profit)\\b.*"),words);
    assertTrue(words.contains("revalidated")&&words.contains("not an instruction to trade"));
    assertEquals(0,notifications(owner),"an observation never goes out immediately");
    // flicker around the edge for hours, across restarts: nothing more
    String[] marks={"100.3","99","101","100.2","99.5","100.4","98"};
    for(String m:marks){t=t.plus(Duration.ofMinutes(20));revision(owner,plan(h(1).entry("95","100").mark(m).priceDate("2026-12-10")),t);restart().runDue(t);}
    assertEquals(1,events(owner,"kind='PRICE_ZONE_CROSSING'"));
    // a stale quote cannot advance state or signal
    t=t.plus(Duration.ofMinutes(20));revision(owner,plan(h(1).entry("95","100").mark("120").priceStatus("STALE")),t);restart().runDue(t);
    assertEquals("INSIDE",db.queryForObject("SELECT side FROM held_stock_zone_states WHERE user_id=? AND zone='ENTRY'",String.class,owner));
    // clear exit beyond the margin recovers the observation
    t=t.plus(Duration.ofMinutes(20));revision(owner,plan(h(1).entry("95","100").mark("102").priceDate("2026-12-10")),t);restart().runDue(t);
    assertEquals(1,events(owner,"kind='PRICE_ZONE_CROSSING' AND state='RECOVERED'"));
    // re-entering inside the 24-hour cooldown is suppressed
    t=t.plus(Duration.ofMinutes(20));revision(owner,plan(h(1).entry("95","100").mark("97").priceDate("2026-12-11")),t);restart().runDue(t);
    assertEquals(1,events(owner,"kind='PRICE_ZONE_CROSSING'"));
    // after the cooldown, leaving and re-entering signals again
    t=t.plus(Duration.ofHours(25));revision(owner,plan(h(1).entry("95","100").mark("103").priceDate("2026-12-12")),t);restart().runDue(t);
    t=t.plus(Duration.ofMinutes(10));revision(owner,plan(h(1).entry("95","100").mark("97").priceDate("2026-12-12")),t);restart().runDue(t);
    assertEquals(2,events(owner,"kind='PRICE_ZONE_CROSSING'"));
  }

  @Test void aCrossingWithUnreliableEvidenceIsNotRecorded(){
    UUID owner=owner();Instant t=at(10,9,30);
    revision(owner,plan(h(1).entry("95","100").mark("120")),t);restart().runDue(t);
    t=at(10,10,0);revision(owner,plan(h(1).entry("95","100").mark("98").reliability("INSUFFICIENT_EVIDENCE")),t);restart().runDue(t);
    assertEquals(0,events(owner,"kind='PRICE_ZONE_CROSSING'"));
  }

  @Test void providerFailureBacksOffRecoversAndReportsOutageOnce(){
    UUID owner=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(owner,plan(rows),t);restart().runDue(t);
    var failing=org.mockito.Mockito.spy(restart());
    org.mockito.Mockito.doThrow(new IllegalStateException("provider down")).when(failing).process(org.mockito.ArgumentMatchers.eq(owner),org.mockito.ArgumentMatchers.any());
    t=at(10,10,0);failing.runDue(t);
    assertEquals(1,db.queryForObject("SELECT consecutive_failures FROM held_stock_automation_state WHERE user_id=?",Integer.class,owner));
    assertEquals("IllegalStateException",db.queryForObject("SELECT last_error_class FROM held_stock_automation_state WHERE user_id=?",String.class,owner));
    int calls=0;
    failing.runDue(t.plusSeconds(30));                      // inside the backoff: skipped, not retried
    assertEquals(1,db.queryForObject("SELECT consecutive_failures FROM held_stock_automation_state WHERE user_id=?",Integer.class,owner));
    for(int i=0;i<3;i++){t=t.plus(Duration.ofHours(7));failing.runDue(t);}
    assertTrue(db.queryForObject("SELECT consecutive_failures FROM held_stock_automation_state WHERE user_id=?",Integer.class,owner)>=3);
    assertEquals("OUTAGE",db.queryForObject("SELECT health FROM held_stock_automation_state WHERE user_id=?",String.class,owner));
    assertEquals(1,db.queryForObject("SELECT count(*) FROM user_notification_history WHERE user_id=? AND dedupe_key LIKE 'held-auto:health:%'",Integer.class,owner),"outage is reported once, not once per failure");
    // recovery: the real service runs again and clears the state without a message
    t=t.plus(Duration.ofHours(7));revision(owner,routine(plan(rows)),t);restart().runDue(t);
    assertEquals(0,db.queryForObject("SELECT consecutive_failures FROM held_stock_automation_state WHERE user_id=?",Integer.class,owner));
    assertEquals("OK",db.queryForObject("SELECT health FROM held_stock_automation_state WHERE user_id=?",String.class,owner));
    assertEquals(1,db.queryForObject("SELECT count(*) FROM user_notification_history WHERE user_id=? AND dedupe_key LIKE 'held-auto:health:%'",Integer.class,owner));
    assertEquals(0,events(owner),"an outage never invents changes");
  }

  @Test void aStalePortfolioIsReportedOnceAtPortfolioLevel(){
    UUID owner=owner();Instant t=at(10,9,30);
    revision(owner,plan(thirty()),t);restart().runDue(t);
    for(int i=0;i<10;i++){t=t.plus(Duration.ofHours(1));restart().runDue(t);}       // plans never refreshed
    assertEquals(1,db.queryForObject("SELECT count(*) FROM user_notification_history WHERE user_id=? AND dedupe_key LIKE 'held-auto:health:STALE:%'",Integer.class,owner));
    assertEquals(0,events(owner));
  }

  @Test void ownersAreIsolatedInEventsNotificationsPreferencesAndReads(){
    UUID a=owner(),b=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(a,plan(rows),t);revision(b,plan(thirty()),t);restart().runDue(t);
    rows.get(1).action("EXIT_REVIEW").thesis("BROKEN").material(true);
    t=at(10,10,0);revision(a,plan(rows),t);revision(b,routine(plan(thirty())),t);restart().runDue(t);
    assertEquals(1,notifications(a));assertEquals(0,notifications(b));assertEquals(0,events(b));
    restart().setPreferences(a,false,false,true);
    assertEquals(true,restart().preferences(b).get("immediate_enabled"));assertEquals(false,restart().preferences(a).get("immediate_enabled"));
    var overviewB=restart().overview(b);assertEquals(0,((List<?>)overviewB.get("events")).size());
    assertEquals(1,((List<?>)restart().overview(a).get("events")).size());
    assertThat(overviewB.toString()).doesNotContain("STK2");
  }

  @Test void theControllerServesOnlyTheSignedInOwnerAndRejectsAnonymousCalls(){
    UUID a=owner(),b=owner();var rows=thirty();Instant t=at(10,9,30);
    revision(a,plan(rows),t);revision(b,plan(thirty()),t);restart().runDue(t);
    rows.get(1).action("EXIT_REVIEW").thesis("BROKEN").material(true);
    t=at(10,10,0);revision(a,plan(rows),t);revision(b,routine(plan(thirty())),t);restart().runDue(t);
    var controller=new com.trading.api.HeldStockAutomationController(restart(),new HeldStockOutcomeService(db,json));
    var context=org.springframework.security.core.context.SecurityContextHolder.createEmptyContext();
    try{
      org.springframework.security.core.context.SecurityContextHolder.clearContext();
      var denied=assertThrows(org.springframework.web.server.ResponseStatusException.class,controller::overview);
      assertEquals(401,denied.getStatusCode().value());
      context.setAuthentication(new org.springframework.security.authentication.UsernamePasswordAuthenticationToken(b,null,List.of()));
      org.springframework.security.core.context.SecurityContextHolder.setContext(context);
      assertEquals(0,((List<?>)controller.overview().getBody().get("events")).size());
      long foreign=db.queryForObject("SELECT id FROM held_stock_change_events WHERE user_id=?",Long.class,a);
      var missing=assertThrows(org.springframework.web.server.ResponseStatusException.class,()->controller.acknowledge(foreign));
      assertEquals(404,missing.getStatusCode().value());
      assertEquals("OPEN",db.queryForObject("SELECT state FROM held_stock_change_events WHERE id=?",String.class,foreign));
      assertEquals("no-store",controller.overview().getHeaders().getCacheControl());
      assertEquals(0,controller.outcomes().getBody().get("matured_outcomes"));
      context.setAuthentication(new org.springframework.security.authentication.UsernamePasswordAuthenticationToken(a,null,List.of()));
      assertEquals(1,((List<?>)controller.overview().getBody().get("events")).size());
      assertEquals("ACKNOWLEDGED",controller.acknowledge(foreign).getBody().get("status"));
      var prefs=controller.preferences(new com.trading.api.HeldStockAutomationController.Preferences(false,true,true)).getBody();
      assertEquals(false,prefs.get("immediate_enabled"));assertEquals(true,prefs.get("weekly_summary_enabled"));
    }finally{org.springframework.security.core.context.SecurityContextHolder.clearContext();}
  }

  @Test void weeklySummaryIsOptionalAndOnlyWhenSomethingHappened(){
    UUID on=owner(),off=owner();Instant t=at(13,9,30);                                   // 13 Dec 2026 is a Sunday
    for(UUID u:List.of(on,off)){revision(u,plan(thirty()),t);restart().runDue(t);}
    restart().setPreferences(on,true,true,true);
    var rows=thirty();rows.get(4).ref("quarterly","2026-12-31","c".repeat(64));
    t=at(13,10,0);for(UUID u:List.of(on,off))revision(u,plan(rows),t);restart().runDue(t);
    t=at(13,18,30);for(UUID u:List.of(on,off))revision(u,routine(plan(rows)),t);restart().runDue(t);
    assertEquals(1,db.queryForObject("SELECT count(*) FROM held_stock_briefings WHERE user_id=? AND kind='WEEKLY'",Integer.class,on));
    assertEquals(0,db.queryForObject("SELECT count(*) FROM held_stock_briefings WHERE user_id=? AND kind='WEEKLY'",Integer.class,off));
    // a quiet owner with weekly on still gets nothing
    UUID quiet=owner();restart().setPreferences(quiet,true,true,true);revision(quiet,plan(thirty()),at(13,9,30));restart().runDue(at(13,9,30));
    revision(quiet,routine(plan(thirty())),at(13,18,30));restart().runDue(at(13,18,30));
    assertEquals(0,notifications(quiet));
  }

  @Test void historicalRevisionsAndOutcomesAreImmutable(){
    UUID owner=owner();long id=revision(owner,plan(thirty()),at(10,9,30));
    assertThrows(org.springframework.dao.DataAccessException.class,()->db.update("UPDATE held_stock_decision_revisions SET plan='{}'::jsonb WHERE id=?",id));
    assertThrows(org.springframework.dao.DataAccessException.class,()->db.update("UPDATE held_stock_decision_revisions SET generated_at=generated_at-interval '1 day' WHERE id=?",id));
    assertEquals(1,db.update("UPDATE held_stock_decision_revisions SET checked_at=checked_at+interval '4 minutes' WHERE id=?",id),"revalidation may advance checked_at");
    assertThrows(org.springframework.dao.DataAccessException.class,()->db.update("UPDATE held_stock_decision_revisions SET checked_at=checked_at-interval '1 day' WHERE id=?",id));
  }

  @Test void theExistingSchedulerRunsTheAutomationWithNoRequestNoBrowserAndNoUser(){
    UUID owner=owner();var rows=thirty();Instant t=Instant.now();
    ObjectNode base=plan(rows);revision(owner,base,t.minusSeconds(600));
    var automation=restart();var outcomes=new HeldStockOutcomeService(db,json);
    automation.runDue(t.minusSeconds(590));
    rows.get(4).ref("quarterly","2026-12-31","c".repeat(64));
    revision(owner,plan(rows),t);
    var scheduler=new PortfolioReviewScheduler(org.mockito.Mockito.mock(PortfolioReviewService.class),org.mockito.Mockito.mock(PortfolioRiskNotifications.class),
      org.mockito.Mockito.mock(HeldStockDecisionService.class),automation,outcomes);
    org.springframework.test.util.ReflectionTestUtils.setField(scheduler,"enabled",true);
    assertNull(org.springframework.security.core.context.SecurityContextHolder.getContext().getAuthentication(),"no signed-in session");
    org.springframework.web.context.request.RequestContextHolder.resetRequestAttributes();      // nothing from any browser request is in scope
    scheduler.scheduled();
    assertEquals(1,events(owner,"kind='FINANCIAL_STATEMENTS'"));
  }

  @Test void oneFailingLaneNeverStopsTheOthers(){
    var automation=org.mockito.Mockito.mock(HeldStockAutomationService.class);var outcomes=org.mockito.Mockito.mock(HeldStockOutcomeService.class);
    org.mockito.Mockito.when(automation.runDue()).thenThrow(new IllegalStateException("x"));
    var scheduler=new PortfolioReviewScheduler(org.mockito.Mockito.mock(PortfolioReviewService.class),org.mockito.Mockito.mock(PortfolioRiskNotifications.class),
      org.mockito.Mockito.mock(HeldStockDecisionService.class),automation,outcomes);
    org.springframework.test.util.ReflectionTestUtils.setField(scheduler,"enabled",true);
    scheduler.scheduled();
    org.mockito.Mockito.verify(outcomes).computeDue();
  }

  // --------------------------------------------------------------------------------------------------------- outcomes

  @Test void maturedDecisionsAreComparedWithTheUnchangedBaselineReproducibly() throws Exception {
    UUID owner=owner();
    long instrument=1001;
    db.update("INSERT INTO instruments(id,exchange_id,symbol,series,source) VALUES (?,(SELECT id FROM exchanges WHERE code='NSE'),'OUTCOMEX','EQ','MANUAL_CSV') ON CONFLICT DO NOTHING",instrument);
    LocalDate start=LocalDate.now(IST).minusDays(60);
    int written=0;
    LocalDate d=start;double price=100;
    while(written<30){                                                    // 30 weekday sessions
      if(d.getDayOfWeek().getValue()<=5){
        db.update("""
          INSERT INTO market_candles(instrument_id,timeframe,candle_time,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
          VALUES(?,'1d',?,?,?,?,?,1000,true,'PROVIDER_VALIDATED','ADJUSTED') ON CONFLICT DO NOTHING
          """,instrument,Timestamp.from(d.atTime(15,30).atZone(IST).toInstant()),price,price,price,price);
        price+=1;written++;
      }
      d=d.plusDays(1);
    }
    var rows=List.of(h(1).action("AVERAGE_GRADUALLY"),h(2).action("HOLD_MONITOR").mark("100"),h(3).action("INSUFFICIENT_EVIDENCE"));
    Instant decided=start.atTime(16,0).atZone(IST).toInstant();
    long rev=revision(owner,plan(rows),decided);
    var service=new HeldStockOutcomeService(db,json);
    int first=service.computeDue(Instant.now());
    assertEquals(1,first,"AVERAGE_GRADUALLY has price history; the others have none or no stance");   // only instrument 1001 has candles
    var row=db.queryForMap("SELECT * FROM held_stock_decision_outcomes WHERE revision_id=?",rev);
    assertEquals("MATURED",row.get("status"));assertEquals("ADD",row.get("direction"));assertEquals("CONSISTENT",row.get("consistency"));
    assertEquals(20,((Number)row.get("horizon_sessions")).intValue());
    var startClose=(java.math.BigDecimal)row.get("start_close");
    assertTrue(((java.sql.Date)row.get("start_date")).toLocalDate().isAfter(start),"the start is a session after the decision day, never one that could already have been known");
    assertEquals(0,startClose.add(new java.math.BigDecimal("20")).compareTo((java.math.BigDecimal)row.get("end_close")));   // +1 per session
    assertEquals("PRICE_ONLY",row.get("return_basis"));
    assertEquals("PRICE_ONLY",service.summary(owner).get("return_basis"));assertEquals(false,service.summary(owner).get("cost_adjusted"));
    assertTrue(((String)row.get("limitation")).contains("not evidence the method works"));
    assertEquals(0,service.computeDue(Instant.now()),"idempotent: no second row");
    assertThrows(org.springframework.dao.DataAccessException.class,()->db.update("UPDATE held_stock_decision_outcomes SET consistency='INCONSISTENT' WHERE revision_id=?",rev));
    var summary=service.summary(owner);
    assertEquals("INSUFFICIENT_SAMPLE",summary.get("verdict"));assertEquals(1,summary.get("matured_outcomes"));assertEquals("NONE_AUTOMATIC",summary.get("promotion"));
    // the original decision is unchanged by outcome tracking
    var stored=json.readTree(db.queryForObject("SELECT plan::text FROM held_stock_decision_revisions WHERE id=?",String.class,rev));
    assertEquals("AVERAGE_GRADUALLY",stored.at("/holdings/0/primary_action").asText());assertEquals(3,stored.path("holdings").size());
  }

  @Test void decisionsWithoutEnoughSessionsOrPriceEvidenceRecordNothing() throws Exception{
    UUID owner=owner();
    long instrument=1002;
    db.update("INSERT INTO instruments(id,exchange_id,symbol,series,source) VALUES (?,(SELECT id FROM exchanges WHERE code='NSE'),'OUTCOMEY','EQ','MANUAL_CSV') ON CONFLICT DO NOTHING",instrument);
    LocalDate d=LocalDate.now(IST).minusDays(60);int n=0;
    while(n<10){if(d.getDayOfWeek().getValue()<=5){db.update("""
      INSERT INTO market_candles(instrument_id,timeframe,candle_time,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
      VALUES(?,'1d',?,10,10,10,10,1,true,'PROVIDER_VALIDATED','ADJUSTED')""",instrument,Timestamp.from(d.atTime(15,30).atZone(IST).toInstant()));n++;}d=d.plusDays(1);}
    revision(owner,plan(h(2).action("EXIT_REVIEW")),LocalDate.now(IST).minusDays(60).atTime(16,0).atZone(IST).toInstant());
    assertEquals(0,new HeldStockOutcomeService(db,json).computeDue(Instant.now()));
    assertEquals(0,db.queryForObject("SELECT count(*) FROM held_stock_decision_outcomes WHERE user_id=?",Integer.class,owner));
  }

  void sessions(long instrument,String symbol,LocalDate from,int count,double first){
    db.update("INSERT INTO instruments(id,exchange_id,symbol,series,source) VALUES (?,(SELECT id FROM exchanges WHERE code='NSE'),?,'EQ','MANUAL_CSV') ON CONFLICT DO NOTHING",instrument,symbol);
    LocalDate d=from;double price=first;int n=0;
    while(n<count){if(d.getDayOfWeek().getValue()<=5){db.update("""
      INSERT INTO market_candles(instrument_id,timeframe,candle_time,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
      VALUES(?,'1d',?,?,?,?,?,1000,true,'PROVIDER_VALIDATED','ADJUSTED') ON CONFLICT DO NOTHING""",
      instrument,Timestamp.from(d.atTime(15,30).atZone(IST).toInstant()),price,price,price,price);price-=1;n++;}d=d.plusDays(1);}
  }

  @Test void pausingAdditionsIsNotReducingAndIsNotJudgedAgainstTheBaseline() throws Exception {
    UUID owner=owner();
    LocalDate start=LocalDate.now(IST).minusDays(60);
    sessions(1011,"PAUSEX",start,30,200);                                  // falling price
    sessions(1012,"REDUCEX",start,30,200);
    revision(owner,plan(List.of(h(11).action("PAUSE_ADDITIONAL_INVESTMENT"),h(12).action("REDUCE_EXPOSURE"))),start.atTime(16,0).atZone(IST).toInstant());
    var service=new HeldStockOutcomeService(db,json);
    assertEquals(2,service.computeDue(Instant.now()));
    var rows=db.queryForList("SELECT primary_action,direction,consistency FROM held_stock_decision_outcomes WHERE user_id=?",owner);
    for(var r:rows){
      if("PAUSE_ADDITIONAL_INVESTMENT".equals(r.get("primary_action"))){assertEquals("PAUSE_ADD",r.get("direction"));assertEquals("NOT_APPLICABLE",r.get("consistency"));}
      else{assertEquals("REDUCE",r.get("direction"));assertEquals("CONSISTENT",r.get("consistency"));}
    }
  }

  @Test void aPartiallyMaturedRevisionStillEvaluatesTheRemainingHoldingsLater() throws Exception {
    UUID owner=owner();
    LocalDate start=LocalDate.now(IST).minusDays(60);
    sessions(1021,"EARLYX",start,30,100);
    revision(owner,plan(List.of(h(21).action("EXIT_REVIEW"),h(22).action("EXIT_REVIEW"))),start.atTime(16,0).atZone(IST).toInstant());
    var service=new HeldStockOutcomeService(db,json);
    assertEquals(1,service.computeDue(Instant.now()),"only the holding with enough sessions");
    assertEquals(0,service.computeDue(Instant.now()));
    sessions(1022,"LATEX",start,30,100);                                      // the missing history arrives afterwards
    assertEquals(1,service.computeDue(Instant.now()),"the remaining holding is not blocked by the earlier one");
    assertEquals(2,db.queryForObject("SELECT count(*) FROM held_stock_decision_outcomes WHERE user_id=?",Integer.class,owner));
    assertEquals(0,service.computeDue(Instant.now()));
  }

  com.fasterxml.jackson.databind.JsonNode decode(String s){
    try{return json.readTree(s);}catch(com.fasterxml.jackson.core.JsonProcessingException e){throw new IllegalStateException(e);}
  }
}
