package com.trading;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import com.trading.api.*;
import com.trading.market.*;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;

@SpringBootTest(properties={"ATLAS_JWT_SECRET=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=","atlas.market.freshness.enabled=false","atlas.alerts.scheduler.enabled=false","atlas.broker.holdings.enabled=false","atlas.broker.executions.initial-ms=36000000"})
@AutoConfigureMockMvc(addFilters=false)
class LiveFeedsDatabaseIntegrationTest {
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
 @Autowired UpstoxFeedService stocks;
 @Autowired PortfolioRefreshService portfolioRefresh;
 @Autowired BrokerHoldingsSyncService autoSync;
 @Autowired BrokerExecutionSyncService executionSync;
 @Autowired AmfiFeedService funds;
 @Autowired FundHistoryResearchService fundResearch;
 @Autowired DiscoveryHistoryScheduler discovery;
 @Autowired HistoryRecoveryController historyRecovery;
 @Autowired DiscoveryQuoteScheduler quoteScreen;
 @Autowired ExchangeCalendarSync exchangeCalendar;
 @Autowired MockMvc mvc;
 @Autowired com.fasterxml.jackson.databind.ObjectMapper mapper;
 @MockitoBean FeedHttp http;
 @MockitoBean VersionedVaultReader vault;
 @AfterEach void clear(){
  SecurityContextHolder.clearContext();reset(http,vault);
  var market=org.springframework.test.util.AopTestUtils.getUltimateTargetObject(stocks);
  org.springframework.test.util.ReflectionTestUtils.setField(market,"analyticsToken","");
  org.springframework.test.util.ReflectionTestUtils.setField(market,"marketRights",false);
  org.springframework.test.util.ReflectionTestUtils.setField(market,"marketEntitlement",false);
 }
 private void authorizeSyntheticMarketData(){
  var market=org.springframework.test.util.AopTestUtils.getUltimateTargetObject(stocks);
  org.springframework.test.util.ReflectionTestUtils.setField(market,"analyticsToken","synthetic-analytics-token");
  org.springframework.test.util.ReflectionTestUtils.setField(market,"marketRights",true);
  org.springframework.test.util.ReflectionTestUtils.setField(market,"marketEntitlement",true);
 }
 private void user(UUID id){
  SecurityContextHolder.getContext().setAuthentication(new UsernamePasswordAuthenticationToken(id,null,List.of()));
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void ownerAcceptanceRunsInTheSignedInScopeAndReturnsOnlyRedactedChecks() throws Exception {
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test'),(?,?,'test')",
      owner,owner+"@example.test",other,other+"@example.test");
  db.update("INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost) VALUES (?,'PRIVATE_ACCEPTANCE_SYMBOL','EQUITY',1,987654)",owner);
  user(owner);
  mvc.perform(post("/api/v1/portfolio/holdings").contentType("application/json")
      .content("{\"symbol\":\"TESTEQ\",\"assetType\":\"EQUITY\",\"quantity\":2,\"averageCost\":100,\"lastPrice\":120}"))
      .andExpect(status().isOk());
  mvc.perform(get("/api/v1/portfolio/analysis"))
      .andExpect(status().isOk())
      .andExpect(jsonPath("$.holdingCount").value(2))
      .andExpect(jsonPath("$.pricedUnrealizedPnl").value(40))
      .andExpect(jsonPath("$.unpricedHoldings").value(1))
      .andExpect(jsonPath("$.valuationComplete").value(false));
  var mine=mvc.perform(post("/api/v1/portfolio/acceptance")).andExpect(status().isOk())
      .andExpect(header().string("Cache-Control",org.hamcrest.Matchers.containsString("no-store")))
      .andReturn().getResponse().getContentAsString();
  assertThat(mine).contains("OWNER_LOCAL_ACCEPTANCE_V2","\"operating_mode\":\"MANUAL_HOLDINGS\"",
      "DEFERRED_OWNER_AUTHORIZATION","\"status\":\"BLOCKED\"")
      .doesNotContain("PRIVATE_ACCEPTANCE_SYMBOL","987654",owner.toString());
  user(other);
  var theirs=mvc.perform(post("/api/v1/portfolio/acceptance")).andExpect(status().isOk())
      .andReturn().getResponse().getContentAsString();
  assertThat(theirs).contains("\"recorded_holdings\":\"NO_ACTION\"")
      .doesNotContain("PRIVATE_ACCEPTANCE_SYMBOL","987654",owner.toString());
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void ownerResearchMandateIsIsolatedVersionedAndRevocable() throws Exception {
  UUID owner=UUID.randomUUID(), other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test'),(?,?,'test')",
      owner,owner+"@example.test",other,other+"@example.test");
  String endpoint="/api/v1/portfolio/capital-plan";
  LocalDate day=LocalDate.now(MarketCalendarService.IST);
  String request="""
    {"revision":0,"mandate":{"goal":"Retirement reserve","risk":"MODERATE","horizonMonths":60,
    "cash":100000,"reserve":20000,"maxPositionPercent":25,"maxStopRiskBps":50,
    "assets":["MUTUAL_FUND"],"exclusions":[],"consent":true,"cashDate":"%s","validThrough":"%s"}}
    """.formatted(day,day.plusMonths(3));
  user(owner);
  mvc.perform(put(endpoint).contentType("application/json").content(request))
    .andExpect(status().isOk()).andExpect(jsonPath("$.revision").value(1)).andExpect(jsonPath("$.active").value(true))
    .andExpect(jsonPath("$.plan.planned").value(0));
  mvc.perform(put(endpoint).contentType("application/json").content(request)).andExpect(status().isConflict());
  user(other);
  mvc.perform(get(endpoint)).andExpect(status().isOk()).andExpect(jsonPath("$.revision").value(0))
    .andExpect(jsonPath("$.mandate").doesNotExist());
  mvc.perform(delete(endpoint).param("revision","1")).andExpect(status().isConflict());
  user(owner);
  mvc.perform(delete(endpoint).param("revision","1")).andExpect(status().isOk())
    .andExpect(jsonPath("$.revision").value(2)).andExpect(jsonPath("$.active").value(false))
    .andExpect(jsonPath("$.plan.status").value("MANDATE_REVOKED"));
 }
 @Test
 void backgroundPlanPersistsAndWithholdsAfterHoldingsChange() throws Exception {
  UUID owner=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",owner,owner+"@example.test");
  var server=com.sun.net.httpserver.HttpServer.create(new java.net.InetSocketAddress("127.0.0.1",0),0);
  var reviews=mock(PortfolioReviewService.class);
  LocalDate day=LocalDate.now(MarketCalendarService.IST);
  Instant now=Instant.now();
  String emptyJournal="d41d8cd98f00b204e9800998ecf8427e";
  var manualChoices=Map.of("methodology","MANUAL-PORTFOLIO-CHOICES-1",
      "scope","OWNER_LOCAL_RESEARCH_ONLY","status","BASELINE_ONLY",
      "sipCoverageStatus","NO_ACTIVE_RECORDED_SIPS","sipExpectedCount",0,
      "choices",List.of(Map.of("kind","MAINTAIN_RECORDED_HOLDINGS","qualification","RESEARCH_ONLY")));
  when(reviews.current(owner)).thenReturn(Map.of("generated_at",now.toString(),"holdings",List.of(),
      "holding_count",0,"journal_revision",emptyJournal,"sip_revision",emptyJournal,"investment_analysis",Map.of("scope","OWNER_LOCAL"),
      "manual_choices",manualChoices));
  String overview="""
    {"investment_analyst":{"research_date":"%s","capital_eligibility":{"status":"EVALUATED",
     "methodology":"CAPITAL-ELIGIBILITY-1","issued_at":"%s","expires_at":"%s","eligible":["F:123456"]},
     "funds":[{"category":"LARGE_CAP","items":[{"identifier":"123456","name":"Test fund","nav_date":"%s",
     "action":"COMPARE_FOR_SIP","relative_risk":"AT_OR_BELOW_PEER_MEDIAN_DOWNSIDE"}]}]}}
    """.formatted(day,now.minusSeconds(15),now.plusSeconds(300),day);
  byte[] body=overview.getBytes(java.nio.charset.StandardCharsets.UTF_8);
  var requests = new java.util.concurrent.CountDownLatch(2);
  var workers = java.util.concurrent.Executors.newFixedThreadPool(2);
  server.setExecutor(workers);
  server.createContext("/api/v1/intelligence/research/overview",exchange->{
    try(exchange){
      requests.countDown();
      try {
        if (!requests.await(3,java.util.concurrent.TimeUnit.SECONDS)) {
          exchange.sendResponseHeaders(503,-1);
          return;
        }
      } catch (InterruptedException ex) {
        Thread.currentThread().interrupt();
        return;
      }
      exchange.sendResponseHeaders(200,body.length);
      exchange.getResponseBody().write(body);
    }
  });
  server.start();
  try {
    var actions=new OwnerResearchActions(db);
    var service=new OwnerCapitalService(db,mapper,reviews,actions,"http://127.0.0.1:"+server.getAddress().getPort(),true);
    service.save(owner,0,new CapitalMandate("Long-term research","MODERATE",60,100000,20000,25,75,
        Set.of("MUTUAL_FUND"),Set.of(),day.minusDays(1),day.plusMonths(3),true));
    try (var schedulers = java.util.concurrent.Executors.newFixedThreadPool(2)) {
      var first = schedulers.submit(service::refreshDue);
      var second = schedulers.submit(service::refreshDue);
      first.get(12,java.util.concurrent.TimeUnit.SECONDS);
      second.get(12,java.util.concurrent.TimeUnit.SECONDS);
    }
    verify(reviews,times(1)).current(owner);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/planned").asInt()).isEqualTo(20000);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/remainingCashAfterCharges").asInt()).isEqualTo(79940);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/afterCostComparisons/1/cashAtHigherCosts").asInt()).isEqualTo(79800);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/manual_choices/choices/0/kind").asText())
        .isEqualTo("MAINTAIN_RECORDED_HOLDINGS");
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/contribution_funding/status").asText())
        .isEqualTo("CONDITIONAL_CASH_RUNWAY_AVAILABLE");
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/contribution_funding/scenarios/0/months").asInt())
        .isEqualTo(6);
    service.refreshDue();
    assertThat(db.queryForObject("SELECT count(*) FROM portfolio_capital_plans WHERE user_id=?",Integer.class,owner)).isEqualTo(1);
    long expiredPlan=((Number)service.current(owner).get("planId")).longValue();
    db.update("UPDATE portfolio_capital_plans SET expires_at=clock_timestamp()-interval '1 second' WHERE user_id=?",owner);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/planned").asInt()).isZero();
    assertThatThrownBy(()->service.acknowledge(owner,expiredPlan,"F:123456")).hasMessageContaining("expired");
    db.update("UPDATE portfolio_research_mandates SET last_planned_at=clock_timestamp()-interval '3 minutes' WHERE user_id=?",owner);
    service.refreshDue();
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/planned").asInt()).isEqualTo(20000);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/research_actions/0/rank").asInt()).isEqualTo(1);
    long reviewedPlan=((Number)service.current(owner).get("planId")).longValue();
    assertThatThrownBy(()->service.acknowledge(owner,reviewedPlan,"F:123457")).hasMessageContaining("unavailable");
    service.acknowledge(owner,reviewedPlan,"F:123456");
    service.acknowledge(owner,reviewedPlan,"F:123456");
    assertThat(mapper.valueToTree(service.current(owner)).at("/acknowledgedActions").size()).isEqualTo(1);
    db.update("""
      INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,cash_amount)
      VALUES(?,'CASH','CASH','WITHDRAWAL',?,10000)
      """,owner,day);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/planned").asInt()).isZero();
    db.update("UPDATE portfolio_research_mandates SET last_planned_at=clock_timestamp()-interval '3 minutes' WHERE user_id=?",owner);
    service.refreshDue();
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/planned").asInt()).isEqualTo(17500);
    db.update("""
      INSERT INTO mutual_fund_sip_plans(user_id,scheme_code,scheme_name,monthly_amount,start_date,next_installment_date,active)
      VALUES (?,970002,'Synthetic commitment',20000,?,?,true)
      """,owner,day.minusMonths(1),day.plusDays(3));
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/status").asText()).isEqualTo("AWAITING_CURRENT_PLAN");
    db.update("DELETE FROM mutual_fund_sip_plans WHERE user_id=?",owner);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/planned").asInt()).isEqualTo(17500);
    db.update("UPDATE portfolio_transactions SET cash_amount=11000 WHERE user_id=? AND transaction_type='WITHDRAWAL'",owner);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/status").asText()).isEqualTo("AWAITING_CURRENT_PLAN");
    db.update("UPDATE portfolio_transactions SET cash_amount=10000 WHERE user_id=? AND transaction_type='WITHDRAWAL'",owner);
    assertThat(db.queryForObject("SELECT count(*) FROM user_notification_history WHERE user_id=? AND event_type='CAPITAL_RESEARCH_PLAN'",
        Integer.class,owner)).isEqualTo(1);
    db.update("INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost) VALUES (?,'FEEDTEST','EQUITY',1,100)",owner);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/status").asText()).isEqualTo("AWAITING_CURRENT_PLAN");
    service.revoke(owner,1);
    assertThat(mapper.valueToTree(service.current(owner)).at("/plan/status").asText()).isEqualTo("MANDATE_REVOKED");
    UUID exact=recordFundPurchase(owner,day,"123456");
    UUID wrong=recordFundPurchase(owner,day,"123457");
    db.update("""
      INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount)
      VALUES(?,'123456','MUTUAL_FUND','BUY',?,2,50,200)
      """,owner,day);
    assertThat(actions.journalOptions(owner,reviewedPlan,"F:123456")).singleElement()
        .satisfies(row->assertThat(row.get("id")).isEqualTo(exact));
    assertThatThrownBy(()->actions.linkJournal(owner,reviewedPlan,"F:123456",wrong)).hasMessageContaining("does not match");
    String journalRoute="/api/v1/portfolio/capital-plan/"+reviewedPlan+"/actions/F:123456/journal";
    user(UUID.randomUUID());
    mvc.perform(get(journalRoute)).andExpect(status().isNotFound());
    user(owner);
    mvc.perform(put(journalRoute).contentType("application/json").content("{\"transactionId\":\""+exact+"\"}"))
        .andExpect(status().isOk()).andExpect(jsonPath("$.acknowledgedActions[0].status").value("OWNER_JOURNAL_LINKED"))
        .andExpect(jsonPath("$.acknowledgedActions[0].journal_transaction_id").value(exact.toString()))
        .andExpect(jsonPath("$.acknowledgedActions[0].fill_count").value(1))
        .andExpect(jsonPath("$.acknowledgedActions[0].journal_amount_status").value("PARTIAL_RECORDED_AMOUNT"));
    actions.linkJournal(owner,reviewedPlan,"F:123456",exact);
    UUID remaining=db.queryForObject("""
        INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount)
        VALUES(?,'123456','MUTUAL_FUND','BUY',?,398,50,19900) RETURNING id
        """,UUID.class,owner,day);
    assertThat(actions.journalOptions(owner,reviewedPlan,"F:123456")).singleElement()
        .satisfies(row->assertThat(row.get("id")).isEqualTo(remaining));
    mvc.perform(put(journalRoute).contentType("application/json").content("{\"transactionId\":\""+remaining+"\"}"))
        .andExpect(status().isOk()).andExpect(jsonPath("$.acknowledgedActions[0].fill_count").value(2))
        .andExpect(jsonPath("$.acknowledgedActions[0].journal_amount_status").value("MATCHED_RESEARCH_AMOUNT"));
    assertThat(actions.journalOptions(owner,reviewedPlan,"F:123456")).isEmpty();
    db.update("UPDATE portfolio_transactions SET cash_amount=cash_amount+1 WHERE id=?",remaining);
    assertThat(mapper.valueToTree(service.current(owner)).at("/acknowledgedActions/0/status").asText()).isEqualTo("JOURNAL_AMOUNT_UNRECONCILED");
    db.update("UPDATE portfolio_transactions SET cash_amount=cash_amount-1 WHERE id=?",remaining);
    db.update("DELETE FROM portfolio_transactions WHERE id=?",exact);
    assertThat(mapper.valueToTree(service.current(owner)).at("/acknowledgedActions/0/status").asText()).isEqualTo("JOURNAL_PARTIAL_REMOVAL");
    assertThat(mapper.valueToTree(service.current(owner)).at("/acknowledgedActions/0/cash_amount").isNull()).isTrue();
    db.update("DELETE FROM portfolio_transactions WHERE id=?",remaining);
    assertThat(mapper.valueToTree(service.current(owner)).at("/acknowledgedActions/0/status").asText()).isEqualTo("JOURNAL_ENTRY_REMOVED");
  } finally {
    server.stop(0);
    workers.shutdownNow();
    db.update("DELETE FROM personal_holdings WHERE user_id=?",owner);
    db.update("DELETE FROM atlas_users WHERE id=?",owner);
  }
 }
 private UUID recordFundPurchase(UUID owner,LocalDate day,String scheme){
  return db.queryForObject("""
    INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount)
    VALUES(?,?,'MUTUAL_FUND','BUY',?,2,50,100) RETURNING id
    """,UUID.class,owner,scheme,day);
 }
 private long seedStock(){
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'FEEDTEST','EQ','MANUAL_CSV','INE000A01001','EQ') ON CONFLICT DO NOTHING");
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,isin,instrument_type) VALUES ('NSE_EQ|INE000A01001','NSE','FEEDTEST','INE000A01001','EQ') ON CONFLICT DO NOTHING");
  return db.queryForObject("SELECT id FROM instruments WHERE symbol='FEEDTEST'",Long.class);
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void intradayScenarioPublicationCannotBeReplacedOrRewritten(){
  long id=seedStock();
  LocalDate day=LocalDate.of(2026,11,25);
  var published=java.sql.Timestamp.from(day.atTime(11,0).atZone(MarketCalendarService.IST).toInstant());
  var expiry=java.sql.Timestamp.from(published.toInstant().plusSeconds(3600));
  String insert="""
    INSERT INTO intraday_scenario_watch(session_date,isin,instrument_id,exchange,symbol,published_at,expiry,evidence)
    VALUES (?,'INE000A01001',?,'NSE','FEEDTEST',?,?,CAST(? AS jsonb))
    ON CONFLICT(session_date,isin) DO NOTHING
    """;
  assertThat(db.update(insert,day,id,published,expiry,"{\"score\":1}")).isEqualTo(1);
  assertThat(db.update(insert,day,id,published,expiry,"{\"score\":9}")).isZero();
  assertThat(db.queryForObject("SELECT evidence->>'score' FROM intraday_scenario_watch WHERE session_date=? AND isin='INE000A01001'",String.class,day)).isEqualTo("1");
  assertThat(db.update("UPDATE intraday_scenario_watch SET status='OBSERVED_CASES',outcome='{}'::jsonb WHERE session_date=? AND isin='INE000A01001'",day)).isEqualTo(1);
  assertThatThrownBy(()->db.update("UPDATE intraday_scenario_watch SET outcome='{\"changed\":true}'::jsonb WHERE session_date=? AND isin='INE000A01001'",day)).isInstanceOf(org.springframework.dao.DataAccessException.class);
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void dateSpecificCalendarPersistsWithoutOverwritingExistingSessions()throws Exception{
  LocalDate day=LocalDate.of(2024,7,17);
  db.update("DELETE FROM market_sessions WHERE session_date=?",day);
  db.update("DELETE FROM exchange_holidays WHERE holiday_date=?",day);
  long open=day.atTime(9,15).atZone(MarketCalendarService.IST).toInstant().toEpochMilli();
  long close=day.atTime(15,30).atZone(MarketCalendarService.IST).toInstant().toEpochMilli();
  db.update("UPDATE data_sources SET enabled=true WHERE source_code='UPSTOX'");
  when(http.text(contains("/market/timings/"+day),eq("test-operator"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":[{\"exchange\":\"NSE\",\"start_time\":"+open+",\"end_time\":"+close+"},{\"exchange\":\"BSE\",\"start_time\":"+open+",\"end_time\":"+close+"}]}");
  when(http.text(contains("/market/holidays/"+day),eq("test-operator"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":[]}");
  db.update("""
    INSERT INTO market_sessions(exchange_id,session_date,session_type,is_trading_day)
    VALUES ((SELECT id FROM exchanges WHERE code='BSE'),?,'REGULAR',false)
    """,day);
  var rows=exchangeCalendar.fetch(day,"test-operator");
  assertThat(exchangeCalendar.store(rows)).isEqualTo(1);
  assertThat(exchangeCalendar.store(rows)).isZero();
  assertThat(db.queryForObject("""
    SELECT count(*) FROM market_sessions s JOIN exchanges e ON e.id=s.exchange_id
    JOIN data_sources ds ON ds.id=s.source_id WHERE s.session_date=? AND e.code='NSE'
      AND s.is_trading_day AND ds.source_code='UPSTOX'
    """,Integer.class,day)).isEqualTo(1);
  assertThat(db.queryForObject("""
    SELECT s.is_trading_day FROM market_sessions s JOIN exchanges e ON e.id=s.exchange_id
    WHERE s.session_date=? AND e.code='BSE'
    """,Boolean.class,day)).isFalse();
  assertThat(new MarketCalendarService(db).isTradingDay("NSE",day)).isTrue();
 }
 @Test void benchmarkHistoryUsesStoredSessionClosesAndNeverReplacesManualSource()throws Exception{
  var service=new BenchmarkHistoryService(db,http,new org.springframework.transaction.support.TransactionTemplate(
    new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  LocalDate date=LocalDate.of(2025,1,6);
  long index=0;
  boolean previouslyEnabled=Boolean.TRUE.equals(db.queryForObject("SELECT enabled FROM data_sources WHERE source_code='UPSTOX'",Boolean.class));
  try{
   db.update("UPDATE data_sources SET enabled=true WHERE source_code='UPSTOX'");
   db.update("""
     INSERT INTO instruments(exchange_id,symbol,series,source,instrument_type,exchange_token,listing_status,active)
     VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'NIFTY50','INDEX','UPSTOX','INDEX','NSE_INDEX|Nifty 50','ACTIVE',true)
     ON CONFLICT DO NOTHING
     """);
   index=db.queryForObject("SELECT id FROM instruments WHERE exchange_token='NSE_INDEX|Nifty 50' AND instrument_type='INDEX'",Long.class);
   // Choose an isolated stored session if no preexisting row has been supplied.
   var open=java.sql.Timestamp.from(date.atTime(9,15).atZone(MarketCalendarService.IST).toInstant());
   var close=java.sql.Timestamp.from(date.atTime(15,30).atZone(MarketCalendarService.IST).toInstant());
   db.update("""
     INSERT INTO market_sessions(exchange_id,session_date,session_type,open_time,close_time,is_trading_day)
     VALUES ((SELECT id FROM exchanges WHERE code='NSE'),?,'REGULAR',?,?,true)
     ON CONFLICT DO NOTHING
     """,date,open,close);
   when(http.text(contains("NSE_INDEX%7CNifty%2050/days/1"),eq("test-operator"),anyInt())).thenReturn("""
     {"status":"success","data":{"candles":[["2025-01-06T00:00:00+05:30",100,110,90,105,0,0]]}}
     """);
   assertThat(service.refresh(index,"test-operator",date,date)).isEqualTo(1);
   assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(service,"targetPresent",index,date)).isTrue();
   assertThat(db.queryForObject("SELECT close FROM market_candles WHERE instrument_id=? AND candle_time=?",BigDecimal.class,index,close)).isEqualByComparingTo("105");
   Integer revision=db.queryForObject("SELECT revision FROM market_candles WHERE instrument_id=? AND candle_time=?",Integer.class,index,close);
   assertThat(service.refresh(index,"test-operator",date,date)).isEqualTo(1);
   assertThat(db.queryForObject("SELECT revision FROM market_candles WHERE instrument_id=? AND candle_time=?",Integer.class,index,close)).isEqualTo(revision);
   when(http.text(contains("NSE_INDEX%7CNifty%2050/days/1"),eq("test-operator"),anyInt())).thenReturn("""
     {"status":"success","data":{"candles":[["2025-01-06T00:00:00+05:30",100,110,90,106,0,0]]}}
     """);
   assertThat(service.refresh(index,"test-operator",date,date)).isEqualTo(1);
   assertThat(db.queryForObject("SELECT revision FROM market_candles WHERE instrument_id=? AND candle_time=?",Integer.class,index,close)).isEqualTo(revision+1);
   db.update("UPDATE market_candles SET source_id=(SELECT id FROM data_sources WHERE source_code='MANUAL_CSV'),close=99 WHERE instrument_id=? AND candle_time=?",index,close);
   assertThat(service.refresh(index,"test-operator",date,date)).isZero();
   assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(service,"targetPresent",index,date)).isFalse();
   assertThat(db.queryForObject("SELECT close FROM market_candles WHERE instrument_id=? AND candle_time=?",BigDecimal.class,index,close)).isEqualByComparingTo("99");
  }finally{
   if(index!=0)db.update("DELETE FROM market_candles WHERE instrument_id=? AND (candle_time AT TIME ZONE 'Asia/Kolkata')::date=?",index,date);
   db.update("UPDATE data_sources SET enabled=? WHERE source_code='UPSTOX'",previouslyEnabled);
  }
 }

 @Test void dailyAndIntradayUpsertsDeduplicateTimestamps()throws Exception{
  long instrument=seedStock();UUID owner=UUID.randomUUID();
  authorizeSyntheticMarketData();
  when(http.text(contains("historical-candle"),eq("synthetic-analytics-token"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\"2026-11-13T09:15:00+05:30\",100,105,99,102,200]]}}");
  LocalDate day=LocalDate.of(2026,11,13);
  for(int i=0;i<2;i++)stocks.dailyCandles(owner,"NSE_EQ|INE000A01001",day,day);
  LocalDate recent=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  when(http.text(contains("historical-candle"),eq("synthetic-analytics-token"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\""+recent+"T09:15:00+05:30\",100,105,99,102,200]]}}");
  for(String tf:List.of("1minute","15minute"))for(int i=0;i<2;i++)
   stocks.intradayCandles(owner,"NSE_EQ|INE000A01001",tf,recent,recent);
  assertThat(db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=?",Long.class,instrument)).isEqualTo(3);
  assertThat(db.queryForObject("SELECT count(DISTINCT timeframe) FROM market_candles WHERE instrument_id=?",Long.class,instrument)).isEqualTo(3);
  assertThat(db.queryForObject("SELECT count(*) FROM instrument_source_freshness WHERE instrument_id=?",Long.class,instrument)).isEqualTo(1);
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void unchangedHistoryPreservesCutoffAndChangedHistoryAdvancesRevision()throws Exception{
  long instrument=seedStock();UUID owner=UUID.randomUUID();
  authorizeSyntheticMarketData();
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(4);
  var stamp=java.sql.Timestamp.from(day.atStartOfDay(MarketCalendarService.IST).toInstant());
  db.update("DELETE FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND candle_time=?",instrument,stamp);
  String original="{\"status\":\"success\",\"data\":{\"candles\":[[\""+day+"T00:00:00+05:30\",100,105,99,102,200]]}}";
  when(http.text(contains("historical-candle"),eq("synthetic-analytics-token"),anyInt())).thenReturn(original);
  assertThat(stocks.dailyCandles(owner,"NSE_EQ|INE000A01001",day,day)).isEqualTo(1);
  var old=java.sql.Timestamp.from(Instant.parse("2020-01-01T00:00:00Z"));
  db.update("UPDATE market_candles SET received_at=? WHERE instrument_id=? AND timeframe='1d' AND candle_time=?",old,instrument,stamp);
  int revision=db.queryForObject("SELECT revision FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND candle_time=?",Integer.class,instrument,stamp);
  assertThat(stocks.dailyCandles(owner,"NSE_EQ|INE000A01001",day,day)).isEqualTo(1);
  assertThat(db.queryForObject("SELECT received_at=? AND revision=? FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND candle_time=?",Boolean.class,old,revision,instrument,stamp)).isTrue();
  when(http.text(contains("historical-candle"),eq("synthetic-analytics-token"),anyInt())).thenReturn(original.replace(",102,200",",103,200"));
  assertThat(stocks.dailyCandles(owner,"NSE_EQ|INE000A01001",day,day)).isEqualTo(1);
  assertThat(db.queryForObject("SELECT received_at>? AND revision=? FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND candle_time=?",Boolean.class,old,revision+1,instrument,stamp)).isTrue();
 }

 @Test void invalidProviderCandlesAreRejectedAndAudited()throws Exception{
  long instrument=seedStock();UUID owner=UUID.randomUUID();
  authorizeSyntheticMarketData();
  when(http.text(contains("historical-candle"),eq("synthetic-analytics-token"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\"2026-11-13T09:15:00+05:30\",100,90,99,102,-1]]}}");
  LocalDate day=LocalDate.of(2026,11,13);
  long before=db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=?",Long.class,instrument);

  assertThatThrownBy(()->stocks.dailyCandles(owner,"NSE_EQ|INE000A01001",day,day))
   .isInstanceOf(IllegalStateException.class)
   .hasMessage("Provider returned no valid candles");
  assertThat(db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=?",Long.class,instrument)).isEqualTo(before);
  assertThat(db.queryForObject("SELECT count(*) FROM data_quality_events WHERE instrument_id=? AND event_type='PROVIDER_CANDLE_REJECTED'",Long.class,instrument)).isGreaterThanOrEqualTo(1);
  Map<String,Object> run=db.queryForMap("SELECT status,records_seen,records_written,failure_count FROM ingestion_runs WHERE source_revision=? ORDER BY started_at DESC LIMIT 1","UPSTOX_API:NSE_EQ|INE000A01001:1d:2026-11-13:2026-11-13");
  assertThat(run).containsEntry("status","FAILED");
  assertThat(((Number)run.get("records_seen")).longValue()).isEqualTo(1);
  assertThat(((Number)run.get("records_written")).longValue()).isZero();
  assertThat(((Number)run.get("failure_count")).longValue()).isEqualTo(1);
 }
 private void seedIdentity(String symbol,String isin){
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='NSE'),?,'EQ','UPSTOX',?,'EQ')",symbol,isin);
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,isin,instrument_type) VALUES (?,'NSE',?,?,'EQ')","NSE_EQ|"+isin,symbol,isin);
 }
 private static String holdingRow(String symbol,String isin,int qty,int price){
  return "{\"trading_symbol\":\""+symbol+"\",\"isin\":\""+isin+"\",\"exchange\":\"NSE\",\"instrument_token\":\"NSE_EQ|"+isin+"\",\"quantity\":"+qty+",\"average_price\":"+price+"}";
 }
 @Test void brokerExecutionComparisonUsesOwnerTokenAndExactAggregatedJournal()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'fills-a@example.test','test'),(?,'fills-b@example.test','test')",owner,other);
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(3);
  String isin="INE002A01018";
  for(UUID id:List.of(owner,other))db.update("""
    INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount)
    VALUES (?,?,'EQUITY','BUY',?,3,11,33)
    """,id,isin,day);
  var fill=Map.of("exchange","NSE","segment","EQ","transaction_type","BUY","isin",isin,
     "instrument_token","NSE_EQ|"+isin,"trade_date",day.toString(),"quantity",1,"price",9,"amount",9,"trade_id","one");
  var second=new HashMap<String,Object>(fill);
  second.putAll(Map.of("quantity",2,"price",12,"amount",24,"trade_id","two"));
  var meta=Map.of("page",Map.of("page_number",1,"total_pages",1,"page_size",500,"total_records",2));
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("synthetic-fills");
  when(http.text(contains("/charges/historical-trades?segment=EQ&start_date="+day+"&end_date="+day),eq("synthetic-fills"),anyInt()))
     .thenReturn(mapper.writeValueAsString(Map.of("status","success","data",List.of(fill,second),"meta_data",meta)),
                 mapper.writeValueAsString(Map.of("status","success","data",List.of(fill,fill),"meta_data",meta)),
                 mapper.writeValueAsString(Map.of("status","success","data",List.of(fill),"meta_data",meta)));
  user(owner);
  mvc.perform(post("/api/v1/portfolio/reconcile/upstox/equity-fills").param("day",day.toString()))
     .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("GROSS_TOTALS_MATCH"))
     .andExpect(jsonPath("$.execution_count").value(2)).andExpect(jsonPath("$.matched_groups").value(1));
  assertThatThrownBy(()->stocks.compareHistoricalFills(owner,day)).isInstanceOf(IllegalStateException.class);
  assertThatThrownBy(()->stocks.compareHistoricalFills(owner,day)).isInstanceOf(IllegalStateException.class);
  verify(vault,never()).decrypt(other,"UPSTOX");
 }
 @Test void reportedEquityChargesAreOwnerScopedAndCannotCertifySettlement()throws Exception{
  UUID owner=UUID.randomUUID();
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(3);
  int year=day.getYear()-(day.getMonthValue()<4?1:0);
  String scope="financial_year="+String.format(Locale.ROOT,"%02d%02d",year%100,(year+1)%100)
      +"&from_date="+day.format(java.time.format.DateTimeFormatter.ofPattern("dd-MM-uuuu"));
  String report="""
    {"status":"success","data":{"charges_breakdown":{"total":154.23,"brokerage":97.23,
     "taxes":{"gst":20.93,"stt":15,"stamp_duty":2},
     "charges":{"transaction":0.56,"clearing":0,"ipft":null,"others":0,"sebi_turnover":0.01,"demat_transaction":18.50}}}}
    """;
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("synthetic-equity-charge-token");
  when(http.text(contains("/v2/trade/profit-loss/charges?segment=EQ&"+scope),
       eq("synthetic-equity-charge-token"),eq(65_536))).thenReturn(report,report.replace("154.23","154.99"));
  user(owner);
  mvc.perform(post("/api/v1/portfolio/reconcile/upstox/equity-charges").param("day",day.toString()))
     .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("BROKER_EQ_CHARGES_REPORTED"))
     .andExpect(jsonPath("$.total").value(154.23)).andExpect(jsonPath("$.settlement_verified").value(false));
  assertThatThrownBy(()->stocks.reportEquityCharges(owner,day))
     .isInstanceOf(IllegalStateException.class).hasMessage("Broker charge components do not reconcile");
  assertThatThrownBy(()->stocks.reportEquityCharges(UUID.randomUUID(),day))
     .isInstanceOf(IllegalStateException.class).hasMessage("Upstox credential unavailable");
 }
 @Test void reportedBrokerCashTreatsTradableSaleCreditAndWithdrawalSeparately()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("synthetic-owner-cash");
  when(http.text(eq("https://api.upstox.com/v3/user/get-funds-and-margin"),eq("synthetic-owner-cash"),eq(65_536)))
      .thenReturn("""
        {"status":"success","data":{"available_to_trade":{"total":3100,"cash_available_to_trade":
          {"total":1500,"cash":{"amount_from_stock_sale":400}}}}}
        """);
  when(http.text(eq("https://api.upstox.com/v2/user/payments/payout/modes"),eq("synthetic-owner-cash"),eq(65_536)))
      .thenReturn("""
        {"status":"success","data":{"neft":{"status":"ENABLED","eligible":true,"currency":"INR",
          "min_amount":100,"max_amount":2000,"eligible_amount":1100}}}
        """);
  user(owner);
  mvc.perform(post("/api/v1/portfolio/reconcile/upstox/broker-cash")).andExpect(status().isOk())
      .andExpect(jsonPath("$.cash_available_to_trade").value(1500))
      .andExpect(jsonPath("$.stock_sale_credit").value(400))
      .andExpect(jsonPath("$.withdrawable_amount").value(1100))
      .andExpect(jsonPath("$.settlement_verified").value(false));
  assertThatThrownBy(()->stocks.reportBrokerCash(other)).hasMessage("Upstox credential unavailable");
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void portfolioDoctorRefreshesRecordedSipChoicesForTheOwnerWithoutHoldings()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test'),(?,?,'test')",
      owner,owner+"@example.test",other,other+"@example.test");
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  db.update("""
      INSERT INTO mutual_fund_sip_plans(user_id,scheme_code,scheme_name,monthly_amount,start_date,next_installment_date,active)
      VALUES (?,970002,'Owner-only plan',2200,?,?,true)
      """,owner,today.minusMonths(1),today.plusDays(3));
  String url="/api/v1/portfolio/review";
  user(owner);
  mvc.perform(get(url)).andExpect(status().isOk()).andExpect(jsonPath("$.sip_comparison.items[0].twelve_installments").value(26400))
      .andExpect(jsonPath("$.sip_comparison.items[0].status").value("NO_MATCHED_OFFICIAL_REDIRECT_REPLAY"));
  user(other);
  mvc.perform(get(url)).andExpect(status().isOk()).andExpect(jsonPath("$.sip_comparison.status").value("NO_ACTIVE_RECORDED_SIPS"));
  db.update("UPDATE mutual_fund_sip_plans SET active=false WHERE user_id=?",owner);
  user(owner);
  mvc.perform(get(url)).andExpect(status().isOk()).andExpect(jsonPath("$.sip_comparison.status").value("NO_ACTIVE_RECORDED_SIPS"));
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void fundFolioReviewChecksExactIdentityAndSeparatesDatedCostAvailability()throws Exception{
  UUID owner=UUID.randomUUID();
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  String isin="INF200K01T51";
  db.update("""
      INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,isin_growth,amfi_plan,amfi_option,amfi_metadata_date)
      VALUES (970001,'Example Growth',?,'DIRECT','GROWTH',?)
      """,isin,today.minusDays(1));
  String folio="synthetic/1234";
  String holdings=mapper.writeValueAsString(Map.of("status","success","data",List.of(Map.of("instrument_key",isin,
      "folio",folio,"quantity",6,"average_price",new BigDecimal("106.67")))));
  var orders=new ArrayList<Map<String,Object>>();
  for(int i=0;i<3;i++){
    String date=today.minusDays(10-i).toString();
    orders.add(new HashMap<>(Map.of("instrument_key",isin,"folio",folio,"status","COMPLETED","order_id","order-"+i,
        "transaction_type",i==2?"SELL":"BUY","purchase_type",i==0?"FRESH":"ADDITIONAL",
        "quantity",i==0?3:i==1?4:1,"average_price",100+i*10,
        "order_timestamp",date+" 13:00:00","exchange_timestamp",date+" 14:00:00")));
  }
  var meta=Map.of("page",Map.of("total_pages",1,"total_records",3,"page_number",1,"records",30));
  String ordered=mapper.writeValueAsString(Map.of("status","success","data",orders,"meta_data",meta));
  orders.getLast().put("exchange_timestamp",null);
  String missingTimestamp=mapper.writeValueAsString(Map.of("status","success","data",orders,"meta_data",meta));
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("synthetic-owner-folios");
  when(http.text(eq("https://api.upstox.com/v2/mf/holdings"),eq("synthetic-owner-folios"),anyInt())).thenReturn(holdings);
  when(http.text(eq("https://api.upstox.com/v2/mf/orders?status=COMPLETED&records=30&page_number=1"),
      eq("synthetic-owner-folios"),anyInt())).thenReturn(ordered,missingTimestamp);
  user(owner);
  String url="/api/v1/portfolio/reconcile/upstox/fund-folios";
  mvc.perform(post(url)).andExpect(status().isOk())
      .andExpect(jsonPath("$.status").value("BROKER_FOLIO_GROSS_COSTS_MATCH"))
      .andExpect(jsonPath("$.quantity_matches").value(1)).andExpect(jsonPath("$.gross_cost_matches").value(1))
      .andExpect(jsonPath("$.tax_lots_verified").value(false))
      .andExpect(content().string(org.hamcrest.Matchers.not(org.hamcrest.Matchers.containsString(folio))));
  mvc.perform(post(url)).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("BROKER_FOLIO_UNITS_MATCH"))
      .andExpect(jsonPath("$.gross_cost_matches").value(0));
  db.update("UPDATE mutual_fund_schemes SET amfi_plan=NULL WHERE scheme_code=970001");
  mvc.perform(post(url)).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("BROKER_FOLIOS_UNRECONCILED"));
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void brokerExecutionImportBindsAccountAndRevalidatesMultipleActionLinks()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test'),(?,?,'test')",
      owner,owner+"@example.test",other,other+"@example.test");
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(3);
  String isin="INE002A01018",action="S:"+isin;
  db.update("INSERT INTO portfolio_research_mandates(user_id,active,mandate) VALUES (?,false,'{}')",owner);
  long plan=db.queryForObject("""
      INSERT INTO portfolio_capital_plans(user_id,mandate_revision,holdings_revision,input_hash,
        generated_at,expires_at,inputs,plan)
      VALUES (?,1,'test','fills',now()-interval '5 days',now()-interval '1 day','{}',CAST(? AS jsonb)) RETURNING id
      """,Long.class,owner,mapper.writeValueAsString(Map.of("research_actions",List.of(Map.of(
          "identity",action,"label","Example equity","amount",33)))));
  db.update("""
      INSERT INTO portfolio_research_action_acknowledgements(plan_id,identity,acknowledged_at)
      VALUES(?,?,now()-interval '5 days')
      """,plan,action);
  String journalRoute="/api/v1/portfolio/capital-plan/"+plan+"/actions/"+action+"/journal";
  user(owner);
  for(int[] row:List.of(new int[]{1,9},new int[]{2,12})){
   UUID entry=db.queryForObject("""
       INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount)
       VALUES (?,?,'EQUITY','BUY',?,?,?,?) RETURNING id
       """,UUID.class,owner,isin,day,row[0],row[1],row[0]*row[1]);
   mvc.perform(put(journalRoute).contentType("application/json").content("{\"transactionId\":\""+entry+"\"}"))
       .andExpect(status().isOk()).andExpect(jsonPath("$.acknowledgedActions[0].broker_execution_status").value("GROSS_EXECUTIONS_UNVERIFIED"));
  }
  var first=Map.of("exchange","NSE","segment","EQ","transaction_type","BUY","isin",isin,
      "instrument_token","NSE_EQ|"+isin,"trade_date",day.toString(),"quantity",1,"price",9,"amount",9,"trade_id","one");
  var second=new HashMap<String,Object>(first);
  second.putAll(Map.of("quantity",2,"price",12,"amount",24,"trade_id","two"));
  var changed=new HashMap<String,Object>(second);
  changed.putAll(Map.of("price",13,"amount",26));
  var meta=Map.of("page",Map.of("page_number",1,"total_pages",1,"page_size",500,"total_records",2));
  String report=mapper.writeValueAsString(Map.of("status","success","data",List.of(first,second),"meta_data",meta));
  String reordered=mapper.writeValueAsString(Map.of("status","success","data",List.of(second,first),"meta_data",meta));
  String amended=mapper.writeValueAsString(Map.of("status","success","data",List.of(first,changed),"meta_data",meta));
  String profile="{\"status\":\"success\",\"data\":{\"broker\":\"UPSTOX\",\"user_id\":\"synthetic-account\"}}";
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("synthetic-private-fills");
  when(http.text(endsWith("/v2/user/profile"),eq("synthetic-private-fills"),eq(65_536)))
      .thenReturn(profile,profile,profile.replace("synthetic-account","other-account"),profile,profile);
  when(http.text(contains("/charges/historical-trades?segment=EQ&start_date="+day),eq("synthetic-private-fills"),anyInt()))
      .thenReturn(report,reordered,report,amended,report);
  String route="/api/v1/portfolio/reconcile/upstox/equity-executions";
  mvc.perform(post(route).param("day",day.toString())).andExpect(status().isOk())
      .andExpect(jsonPath("$.status").value("BROKER_EXECUTIONS_IMPORTED"))
      .andExpect(jsonPath("$.execution_count").value(2)).andExpect(jsonPath("$.settlement_verified").value(false));
  mvc.perform(get("/api/v1/portfolio/capital-plan")).andExpect(status().isOk())
      .andExpect(jsonPath("$.acknowledgedActions[0].broker_execution_status").value("GROSS_EXECUTIONS_MATCH"));
  mvc.perform(post(route).param("day",day.toString())).andExpect(status().isOk())
      .andExpect(jsonPath("$.status").value("BROKER_EXECUTIONS_CURRENT"));
  mvc.perform(post(route).param("day",day.toString())).andExpect(status().isOk())
      .andExpect(jsonPath("$.status").value("BROKER_ACCOUNT_MISMATCH"));
  mvc.perform(post(route).param("day",day.toString())).andExpect(status().isOk())
      .andExpect(jsonPath("$.status").value("BROKER_STATEMENT_CONFLICT"));
  mvc.perform(post(route).param("day",day.toString())).andExpect(status().isOk())
      .andExpect(jsonPath("$.status").value("BROKER_STATEMENT_CONFLICT"));
  mvc.perform(get("/api/v1/portfolio/capital-plan")).andExpect(status().isOk())
      .andExpect(jsonPath("$.acknowledgedActions[0].broker_execution_status").value("GROSS_EXECUTIONS_UNVERIFIED"));
  assertThat(db.queryForObject("SELECT count(*) FROM portfolio_broker_equity_executions WHERE user_id=?",Integer.class,owner)).isEqualTo(2);
  assertThat(db.queryForObject("SELECT count(*) FROM portfolio_broker_equity_executions WHERE user_id=?",Integer.class,other)).isZero();
  assertThat(db.queryForObject("SELECT count(*) FROM portfolio_transactions WHERE user_id=?",Integer.class,owner)).isEqualTo(2);
  user(other);
  mvc.perform(get(journalRoute)).andExpect(status().isNotFound());
  mvc.perform(get("/api/v1/portfolio/capital-plan")).andExpect(status().isOk())
      .andExpect(jsonPath("$.acknowledgedActions").doesNotExist());
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void automaticExecutionVerificationIsOptInFencedAndUsesOnlyLinkedDates()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(2);
  String isin="INE002A01018",action="S:"+isin;
  for(UUID id:List.of(owner,other)){
   db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",id,id+"@example.test");
   db.update("""
       INSERT INTO broker_credentials(user_id,broker_name,encrypted_access_token,iv_nonce,token_expires_at,key_version)
       VALUES (?,'UPSTOX',decode('01','hex'),decode(repeat('00',12),'hex'),now()+interval '1 hour',1)
       """,id);
  }
  String route="/api/v1/broker/upstox/equity-execution-sync";
  user(owner);
  mvc.perform(get(route)).andExpect(status().isOk()).andExpect(jsonPath("$.enabled").value(false));
  assertThat(executionSync.runOne()).isFalse();
  mvc.perform(put(route).contentType("application/json").content("{\"enabled\":true}"))
      .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("NO_PENDING_LINKED_DATES"));
  assertThat(executionSync.runOne()).isFalse();
  verifyNoInteractions(http);
  db.update("INSERT INTO portfolio_research_mandates(user_id,active,mandate) VALUES (?,false,'{}')",owner);
  long plan=db.queryForObject("""
      INSERT INTO portfolio_capital_plans(user_id,mandate_revision,holdings_revision,input_hash,
        generated_at,expires_at,inputs,plan)
      VALUES (?,1,'test','auto-fills',now()-interval '5 days',now()-interval '1 day','{}',?::jsonb) RETURNING id
      """,Long.class,owner,mapper.writeValueAsString(Map.of("research_actions",List.of(Map.of(
          "identity",action,"label","Example equity","amount",9)))));
  db.update("""
      INSERT INTO portfolio_research_action_acknowledgements(plan_id,identity,acknowledged_at)
      VALUES(?,?,now()-interval '5 days')
      """,plan,action);
  UUID entry=db.queryForObject("""
      INSERT INTO portfolio_transactions(user_id,symbol,asset_type,transaction_type,transaction_date,quantity,unit_price,cash_amount)
      VALUES (?,?,'EQUITY','BUY',?,1,9,9) RETURNING id
      """,UUID.class,owner,isin,day);
  mvc.perform(put("/api/v1/portfolio/capital-plan/"+plan+"/actions/"+action+"/journal")
      .contentType("application/json").content("{\"transactionId\":\""+entry+"\"}")).andExpect(status().isOk());
  String profile="{\"status\":\"success\",\"data\":{\"broker\":\"UPSTOX\",\"user_id\":\"synthetic-auto-account\"}}";
  String report=mapper.writeValueAsString(Map.of("status","success","data",List.of(Map.of(
      "exchange","NSE","segment","EQ","transaction_type","BUY","isin",isin,"instrument_token","NSE_EQ|"+isin,
      "trade_date",day.toString(),"quantity",1,"price",9,"amount",9,"trade_id","only")),
      "meta_data",Map.of("page",Map.of("page_number",1,"total_pages",1,"page_size",500,"total_records",1))));
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("synthetic-executions-token");
  when(http.text(endsWith("/v2/user/profile"),eq("synthetic-executions-token"),anyInt()))
      .thenThrow(new FeedHttp.ProviderHttpException(429,1200)).thenReturn(profile);
  when(http.text(contains("/charges/historical-trades?segment=EQ&start_date="+day),eq("synthetic-executions-token"),anyInt()))
      .thenAnswer(call->{executionSync.preference(owner,false);return report;}).thenReturn(report);
  assertThat(executionSync.runOne()).isTrue();
  assertThat(executionSync.status(owner)).containsEntry("status","PUBLISHER_COOLDOWN");
  executionSync.preference(owner,false);
  executionSync.preference(owner,true);
  assertThat(executionSync.runOne()).isFalse();
  db.update("UPDATE portfolio_broker_execution_sync SET publisher_retry_at=now()-interval '1 second' WHERE user_id=?",owner);
  assertThat(executionSync.runOne()).isTrue();
  assertThat(executionSync.status(owner)).containsEntry("status","DISABLED");
  assertThat(db.queryForObject("SELECT count(*) FROM portfolio_broker_execution_days WHERE user_id=?",Integer.class,owner)).isZero();
  executionSync.preference(owner,true);
  SecurityContextHolder.clearContext();
  assertThat(executionSync.runOne()).isTrue();
  assertThat(executionSync.runOne()).isFalse();
  user(owner);
  mvc.perform(get("/api/v1/portfolio/capital-plan")).andExpect(status().isOk())
      .andExpect(jsonPath("$.acknowledgedActions[0].broker_execution_status").value("GROSS_EXECUTIONS_MATCH"));
  user(other);
  mvc.perform(get(route)).andExpect(status().isOk()).andExpect(jsonPath("$.enabled").value(false));
  verify(vault,never()).decrypt(other,"UPSTOX");
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void brokerRealisedEquityReconcilesCompletePagesWithExactSavedGrossSales()throws Exception{
  UUID owner=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",owner,owner+"@example.test");
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(2);
  var dates=java.time.format.DateTimeFormatter.ofPattern("dd-MM-uuuu",Locale.ROOT);
  String isin="INE002A01018",sold=day.format(dates),credential="synthetic-realised-token";
  when(vault.decrypt(owner,"UPSTOX")).thenReturn(credential);
  when(http.text(endsWith("/v2/user/profile"),eq(credential),anyInt()))
      .thenReturn("{\"status\":\"success\",\"data\":{\"broker\":\"UPSTOX\",\"user_id\":\"synthetic-realised\"}}");
  var executed=Map.of("exchange","NSE","segment","EQ","transaction_type","SELL","isin",isin,
      "instrument_token","NSE_EQ|"+isin,"trade_date",day.toString(),"quantity",3,"price",120,"amount",360,"trade_id","sale");
  when(http.text(contains("/charges/historical-trades?segment=EQ&start_date="+day),eq(credential),anyInt()))
      .thenReturn(mapper.writeValueAsString(Map.of("status","success","data",List.of(executed),"meta_data",Map.of("page",
          Map.of("page_number",1,"total_pages",1,"page_size",500,"total_records",1)))));
  String metadata="{\"status\":\"success\",\"data\":{\"trades_count\":2,\"page_size_limit\":1}}";
  when(http.text(contains("/trade/profit-loss/metadata?segment=EQ&"),eq(credential),anyInt())).thenReturn(metadata);
  for(int page=1;page<=2;page++){
   var pnl=Map.of("isin",isin,"trade_type","EQ","quantity",page,"sell_date",sold,
       "buy_date",day.minusDays(page+40L).format(dates),"buy_average",100,"sell_average",120,
       "buy_amount",page*100,"sell_amount",page*120);
   when(http.text(endsWith("&page_number="+page+"&page_size=1"),eq(credential),anyInt()))
       .thenReturn(mapper.writeValueAsString(Map.of("status","success","data",List.of(pnl),"metadata",
           Map.of("page",Map.of("page_number",page,"page_size",1)))));
  }
  user(owner);
  String root="/api/v1/portfolio/reconcile/upstox/equity-";
  mvc.perform(post(root+"executions").param("day",day.toString())).andExpect(status().isOk());
  mvc.perform(post(root+"realised").param("day",day.toString())).andExpect(status().isOk())
      .andExpect(jsonPath("$.reported_gross_gain").value(60)).andExpect(jsonPath("$.reported_rows").value(2))
      .andExpect(jsonPath("$.execution_comparison").value("GROSS_EXECUTION_SALES_MATCH"))
      .andExpect(jsonPath("$.matched_sale_groups").value(1))
      .andExpect(jsonPath("$.settlement_verified").value(false)).andExpect(jsonPath("$.tax_basis_verified").value(false));
  assertThat(db.queryForObject("SELECT count(*) FROM portfolio_transactions WHERE user_id=?",Integer.class,owner)).isZero();
  when(http.text(contains("/trade/profit-loss/metadata?segment=EQ&"),eq(credential),anyInt()))
      .thenReturn(metadata,metadata.replace("\"trades_count\":2","\"trades_count\":1"));
  assertThatThrownBy(()->mvc.perform(post(root+"realised").param("day",day.toString())))
      .hasRootCauseInstanceOf(IllegalStateException.class);
 }
 @Test void postHoldingsSyncIsScopedToAuthenticatedOwner()throws Exception{
  UUID a=UUID.randomUUID(),b=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'feed-owner-a@example.test','test'),(?,'feed-owner-b@example.test','test') ON CONFLICT DO NOTHING",a,b);
  seedIdentity("OWNERTEST","INE000A01005");
  when(vault.decrypt(a,"UPSTOX")).thenReturn("owner-a-secret");
  when(http.text(contains("long-term-holdings"),eq("owner-a-secret"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":["+holdingRow("OWNERTEST","INE000A01005",3,120)+"]}");
  user(a);
  mvc.perform(post("/api/v1/portfolio/sync/upstox")).andExpect(status().isOk()).andExpect(jsonPath("$.synced").value(1));
  assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=? AND symbol='OWNERTEST'",Long.class,a)).isEqualTo(1);
  user(b);
  mvc.perform(get("/api/v1/portfolio/holdings")).andExpect(status().isOk()).andExpect(content().json("[]"));
  assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=? AND symbol='OWNERTEST'",Long.class,b)).isZero();
 }
 @Test void holdingsSyncRemovesOnlyStaleBrokerPositions()throws Exception{
  UUID owner=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'reconcile-owner@example.test','test')",owner);
  db.update("INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost,notes) VALUES (?,'KEEP','EQUITY',1,10,'UPSTOX_SYNC'),(?,'STALE','EQUITY',2,20,'UPSTOX_SYNC'),(?,'MANUAL','EQUITY',3,30,'user note')",owner,owner,owner);
  seedIdentity("KEEP","INE000A01006");
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("owner-secret");
  when(http.text(contains("long-term-holdings"),eq("owner-secret"),anyInt()))
   .thenReturn("{\"status\":\"success\",\"data\":["+holdingRow("KEEP","INE000A01006",5,11)+"]}");

  assertThat(stocks.syncHoldings(owner)).isEqualTo(1);
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=? AND symbol='KEEP'",BigDecimal.class,owner)).isEqualByComparingTo("5");
  assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=? AND symbol='STALE'",Long.class,owner)).isZero();
  assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=? AND symbol='MANUAL'",Long.class,owner)).isEqualTo(1);
 }
 @Test void malformedHoldingsAndManualConflictsPreserveEntirePortfolio()throws Exception{
  UUID owner=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'safe-sync-owner@example.test','test')",owner);
  seedIdentity("SAFEKEEP","INE000A01007");seedIdentity("SAFEMANUAL","INE000A01008");
  db.update("INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost,notes) VALUES (?,'SAFEKEEP','EQUITY',1,10,'UPSTOX_SYNC'),(?,'SAFESTALE','EQUITY',2,20,'UPSTOX_SYNC'),(?,'SAFEMANUAL','EQUITY',3,30,'user note')",owner,owner,owner);
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("safe-test-token");
  String valid=holdingRow("SAFEKEEP","INE000A01007",5,11);
  for(String payload:List.of("{\"status\":\"error\",\"data\":[]}",
    "{\"status\":\"success\",\"data\":["+valid+",{\"trading_symbol\":\"INVALID\"}]}",
    "{\"status\":\"success\",\"data\":["+valid+","+valid+"]}",
    "{\"status\":\"success\",\"data\":["+valid+","+holdingRow("SAFEMANUAL","INE000A01008",5,11)+"]}")){
   when(http.text(contains("long-term-holdings"),eq("safe-test-token"),anyInt())).thenReturn(payload);
   assertThatThrownBy(()->stocks.syncHoldings(owner)).isInstanceOf(IllegalStateException.class);
   assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=? AND symbol='SAFEKEEP'",BigDecimal.class,owner)).isEqualByComparingTo("1");
   assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=?",Long.class,owner)).isEqualTo(3L);
  }
  when(http.text(contains("long-term-holdings"),eq("safe-test-token"),anyInt())).thenReturn("{\"status\":\"success\",\"data\":[]}");
  assertThat(stocks.syncHoldings(owner)).isZero();
  assertThat(db.queryForList("SELECT symbol FROM personal_holdings WHERE user_id=?",String.class,owner)).containsExactly("SAFEMANUAL");
 }
 @Test void exactHistoryMappingRejectsWrongIsinBeforeProviderRequest()throws Exception{
  authorizeSyntheticMarketData();
  seedIdentity("WRONGIDENTITY","INE000A01009");
  db.update("UPDATE upstox_instrument_map SET isin='INE000A01010' WHERE instrument_key='NSE_EQ|INE000A01009'");
  UUID owner=UUID.randomUUID();
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  assertThatThrownBy(()->stocks.dailyCandles(owner,"NSE_EQ|INE000A01009",day,day)).isInstanceOf(IllegalArgumentException.class);
  verifyNoInteractions(http);
 }
 @Test void optedInHoldingsSyncPausesOnRejectedTokenAndResumesOnReplacement()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'auto-sync-owner@example.test','test'),(?,'auto-sync-other@example.test','test')",owner,other);
  seedIdentity("AUTOSYNC","INE000A01011");
  for(UUID id:List.of(owner,other))db.update("""
    INSERT INTO broker_credentials(user_id,broker_name,encrypted_access_token,iv_nonce,token_expires_at,key_version)
    VALUES (?,'UPSTOX',decode('01','hex'),decode(repeat('00',12),'hex'),now()+interval '1 hour',1)
    """,id);
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("owner-test-token");
  when(http.text(contains("long-term-holdings"),eq("owner-test-token"),anyInt()))
    .thenThrow(new FeedHttp.ProviderHttpException(401));
  assertThat(autoSync.status(owner)).containsEntry("enabled",false).containsEntry("status","DISABLED");
  assertThat(autoSync.runOne()).isFalse();
  try{
   user(owner);
   mvc.perform(put("/api/v1/broker/upstox/holdings-sync").contentType("application/json").content("{\"enabled\":true}"))
     .andExpect(status().isOk()).andExpect(jsonPath("$.enabled").value(true));
   assertThat(autoSync.runOne()).isTrue();
   assertThat(autoSync.status(owner)).containsEntry("status","REAUTH_REQUIRED");
   assertThat(autoSync.runOne()).isFalse();
   verify(http,times(1)).text(contains("long-term-holdings"),eq("owner-test-token"),anyInt());
   user(other);
   mvc.perform(get("/api/v1/broker/upstox/holdings-sync")).andExpect(status().isOk()).andExpect(jsonPath("$.enabled").value(false));
   db.update("UPDATE broker_credentials SET updated_at=updated_at+interval '1 second' WHERE user_id=?",owner);
   when(vault.decrypt(owner,"UPSTOX")).thenReturn("replacement-test-token");
   when(http.text(contains("long-term-holdings"),eq("replacement-test-token"),anyInt()))
     .thenReturn("{\"status\":\"success\",\"data\":["+holdingRow("AUTOSYNC","INE000A01011",2,100)+"]}");
   assertThat(autoSync.runOne()).isTrue();
   assertThat(autoSync.status(owner)).containsEntry("status","SUCCESS");
   assertThat(autoSync.status(owner).get("last_success_at")).isNotNull();
   assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=? AND symbol='AUTOSYNC'",Long.class,owner)).isEqualTo(1L);
   assertThat(db.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=?",Long.class,other)).isZero();
   assertThat(autoSync.runOne()).isFalse();
   db.update("UPDATE broker_credentials SET token_expires_at=now()-interval '1 second' WHERE user_id=?",owner);
   assertThat(autoSync.status(owner)).containsEntry("status","TOKEN_EXPIRED");
   assertThat(autoSync.runOne()).isFalse();
   verify(vault,never()).decrypt(other,"UPSTOX");
  }finally{autoSync.preference(owner,false);}
 }

 @Test void automaticSyncRecoversExpiredClaimAndRetainsRetryBackoff()throws Exception{
  UUID owner=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'sync-lease-owner@example.test','test')",owner);
  db.update("""
    INSERT INTO broker_credentials(user_id,broker_name,encrypted_access_token,iv_nonce,token_expires_at,key_version)
    VALUES (?,'UPSTOX',decode('01','hex'),decode(repeat('00',12),'hex'),now()+interval '1 hour',1)
    """,owner);
  when(vault.decrypt(owner,"UPSTOX")).thenReturn("lease-test-token");
  when(http.text(contains("long-term-holdings"),eq("lease-test-token"),anyInt()))
    .thenThrow(new FeedHttp.ProviderHttpException(429));
  try{
   autoSync.preference(owner,true);
   db.update("""
     UPDATE broker_holdings_sync s SET status='RUNNING',claim_id=?,lease_until=now()-interval '1 second',
       next_attempt_at=now()-interval '1 second',credential_updated_at=b.updated_at
     FROM broker_credentials b WHERE s.user_id=? AND b.user_id=s.user_id
     """,UUID.randomUUID(),owner);
   assertThat(autoSync.status(owner)).containsEntry("status","RECOVERY_PENDING");
   assertThat(autoSync.runOne()).isTrue();
   assertThat(autoSync.status(owner)).containsEntry("status","RETRY").containsEntry("error_code","PROVIDER_RATE_LIMITED");
   assertThat(autoSync.runOne()).isFalse();
   assertThat(db.queryForObject("SELECT next_attempt_at>now() FROM broker_holdings_sync WHERE user_id=?",Boolean.class,owner)).isTrue();
   verify(http,times(1)).text(contains("long-term-holdings"),eq("lease-test-token"),anyInt());
  }finally{autoSync.preference(owner,false);}
 }
 @Test void staleOrRevokedHoldingsSyncClaimCannotAccessBroker()throws Exception{
  UUID owner=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,'revoked-sync-owner@example.test','test')",owner);
  autoSync.preference(owner,false);
  assertThatThrownBy(()->stocks.syncClaimedHoldings(owner,UUID.randomUUID())).isInstanceOf(IllegalStateException.class);
  verifyNoInteractions(http,vault);
 }
 @Test void historicalNavCalculatesCagrRollingAndDrawdown()throws Exception{
  long code=987654321L;
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name) VALUES (?,'Historical Test Fund') ON CONFLICT DO NOTHING",code);
  StringBuilder payload=new StringBuilder("{\"meta\":{\"scheme_code\":"+code+"},\"data\":[");
  LocalDate start=LocalDate.of(2020,1,1);
  for(int i=0;i<=72;i++){
   LocalDate date=start.plusMonths(i);
   double value=100*Math.pow(1.10,i/12.0)*(i==30?0.75:1.0);
   if(i>0)payload.append(',');
   payload.append("{\"date\":\"").append(date.format(java.time.format.DateTimeFormatter.ofPattern("dd-MM-yyyy"))).append("\",\"nav\":\"").append(String.format(Locale.ROOT,"%.6f",value)).append("\"}");
  }
  payload.append("]}");
  when(http.text(contains("api.mfapi.in/mf/"),isNull(),anyInt())).thenReturn(payload.toString());
  assertThat(funds.history(code)).isEqualTo(73);
  Map<String,Object> metrics=funds.performance(code);
  for(String key:List.of("cagr1Y","cagr3Y","cagr5Y"))
   assertThat((Double)metrics.get(key)).isBetween(0.08,0.12);
  assertThat((List<?>)metrics.get("rolling1Y")).isNotEmpty();
  assertThat((List<?>)metrics.get("rolling3Y")).isNotEmpty();
  assertThat(((BigDecimal)metrics.get("maxDrawdown")).doubleValue()).isLessThan(-0.20);
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void discoverySessionRolloverAndExpiredClaimAreFenced(){
  long id=seedStock();
  db.update("DELETE FROM discovery_history_attempts WHERE instrument_id=?",id);
  LocalDate old=LocalDate.of(2026,11,25),next=old.plusDays(1);
  UUID first=UUID.randomUUID(),second=UUID.randomUUID(),third=UUID.randomUUID();
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,old,first)).isEqualTo(1);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next,second)).isZero();
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"finishAttempt",id,first,true,1,720)).isEqualTo(1);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,old,second)).isZero();
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next,second)).isEqualTo(1);
  db.update("UPDATE discovery_history_attempts SET next_attempt_at=now()-interval '1 second' WHERE instrument_id=?",id);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next,third)).isEqualTo(1);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"finishAttempt",id,second,true,1,720)).isZero();
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"finishAttempt",id,third,false,1,360)).isEqualTo(1);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next.plusDays(1),first)).isZero();
  assertThat(db.queryForMap("SELECT status,rows_written,target_session FROM discovery_history_attempts WHERE instrument_id=?",id))
    .containsEntry("status","FAILED").containsEntry("rows_written",1);
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"targetPresent",id,LocalDate.of(1999,1,1))).isFalse();
  // Missing publication is tied to its old target, not provider denial.
  db.update("UPDATE discovery_history_attempts SET adjusted_failure_code='RAW_MISSING_TARGET_SESSION' WHERE instrument_id=?",id);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next,first)).isZero();
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next.plusDays(1),first)).isEqualTo(1);
  db.update("UPDATE discovery_history_attempts SET status='FAILED',adjusted_failure_code='RAW_PROVIDER_RATE_LIMITED' WHERE instrument_id=?",id);
  assertThat((Integer)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"claimAttempt",id,next.plusDays(2),second)).isZero();
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void discoverySchedulerRollsOverSuccessButDoesNotRetryPartialResponseInSameSession()throws Exception{
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='NSE')");
  long id=seedStock();
  db.update("UPDATE instruments SET active=true WHERE id=?",id);
  db.update("DELETE FROM discovery_history_attempts WHERE instrument_id=?",id);
  db.update("DELETE FROM market_candles WHERE instrument_id=?",id);
  LocalDate end=LocalDate.now(MarketCalendarService.IST).minusDays(1),old=end.minusDays(1),partial=old.minusDays(1);
  String token="rollover-test-token";
  String key="NSE_EQ%7CINE000A01001";
  // Simulate an already completed prior-session attempt with an unexpired cooldown.
  db.update("""
    INSERT INTO discovery_history_attempts(instrument_id,attempted_at,next_attempt_at,status,rows_written,target_session)
    VALUES (?,now(),now()+interval '12 hours','SUCCESS',1,?)
    """,id,old);
  db.update("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    VALUES (?,'1d',(?::date::timestamp+interval '9 hours 15 minutes') AT TIME ZONE 'Asia/Kolkata',
      (SELECT id FROM data_sources WHERE source_code='UPSTOX'),100,105,99,102,200,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
    """,id,old);
  when(http.text(contains(key),eq(token),anyInt())).thenReturn(
    "{\"status\":\"success\",\"data\":{\"candles\":[[\""+partial+"T09:15:00+05:30\",100,105,99,102,200]]}}");
  Object oldGap=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"requestGapMs");
  Object oldToken=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"analyticsToken");
  Object oldRights=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketRights");
  Object oldEntitlement=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketEntitlement");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",token);
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",true);
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",true);
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken",token);
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"requestGapMs",0L);
  try{
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","NSE",end);
    verify(http,times(1)).text(contains(key),eq(token),anyInt());
    assertThat(db.queryForMap("SELECT status,rows_written FROM discovery_history_attempts WHERE instrument_id=?",id))
      .containsEntry("status","FAILED").containsEntry("rows_written",1);
    assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"targetPresent",id,end)).isFalse();
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","NSE",end);
    verify(http,times(1)).text(contains(key),eq(token),anyInt());
    db.update("UPDATE discovery_history_attempts SET next_attempt_at=now()-interval '1 second' WHERE instrument_id=?",id);
    when(http.text(contains(key),eq(token),anyInt())).thenReturn(
      "{\"status\":\"success\",\"data\":{\"candles\":[[\""+end+"T09:15:00+05:30\",100,105,99,102,200]]}}");
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","NSE",end);
    verify(http,times(2)).text(contains(key),eq(token),anyInt());
    assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"targetPresent",id,end)).isTrue();
    assertThat(db.queryForMap("SELECT status,rows_written FROM discovery_history_attempts WHERE instrument_id=?",id))
      .containsEntry("status","SUCCESS").containsEntry("rows_written",1);
    verifyNoInteractions(vault);
  }finally{
    org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken","");
    org.springframework.test.util.ReflectionTestUtils.setField(discovery,"requestGapMs",oldGap);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",oldToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",oldRights);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",oldEntitlement);
  }
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void historyRecoveryReportsKnownTargetAndUnknownCalendarWithoutPrivateData(){
  LocalDate target=LocalDate.of(2026,11,27),today=target.plusDays(1);
  db.update("UPDATE instruments SET active=false WHERE exchange_id IN (SELECT id FROM exchanges WHERE code IN ('NSE','BSE'))");
  long id=seedStock();
  db.update("UPDATE instruments SET active=true WHERE id=?",id);
  db.update("DELETE FROM discovery_history_attempts WHERE instrument_id=?",id);
  db.update("DELETE FROM market_candles WHERE instrument_id=?",id);
  db.update("DELETE FROM market_sessions WHERE session_date=?",target);
  db.update("DELETE FROM exchange_holidays WHERE holiday_date=?",target);
  db.update("""
    INSERT INTO market_sessions(exchange_id,session_date,session_type,is_trading_day,open_time,close_time)
    VALUES ((SELECT id FROM exchanges WHERE code='NSE'),?,'REGULAR',true,?,?)
    """,target,java.sql.Timestamp.from(target.atTime(9,15).atZone(MarketCalendarService.IST).toInstant()),
    java.sql.Timestamp.from(target.atTime(15,30).atZone(MarketCalendarService.IST).toInstant()));
  @SuppressWarnings("unchecked")
  Map<String,Object> snapshot=org.springframework.test.util.ReflectionTestUtils.invokeMethod(historyRecovery,"progress",today);
  @SuppressWarnings("unchecked")
  List<Map<String,Object>> rows=(List<Map<String,Object>>)snapshot.get("exchanges");
  assertThat(snapshot).containsEntry("distinct_mapped_companies",1L);
  assertThat(rows.getFirst()).containsEntry("exchange","NSE").containsEntry("target_session",target.toString())
    .containsEntry("mapped_listings",1L).containsEntry("current_listings",0L).containsEntry("due_missing",1L);
  assertThat(rows.getLast()).containsEntry("exchange","BSE").containsEntry("target_session",null)
    .containsEntry("current_listings",null).containsEntry("due_missing",null);
  db.update("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    VALUES (?,'1d',(?::date::timestamp+interval '9 hours 15 minutes') AT TIME ZONE 'Asia/Kolkata',
      (SELECT id FROM data_sources WHERE source_code='UPSTOX'),100,105,99,102,200,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
    """,id,target);
  snapshot=org.springframework.test.util.ReflectionTestUtils.invokeMethod(historyRecovery,"progress",today);
  rows=(List<Map<String,Object>>)snapshot.get("exchanges");
  assertThat(rows.getFirst()).containsEntry("current_listings",1L).containsEntry("due_missing",0L)
    .containsEntry("adjusted_depth_listings",0L);
  assertThat(rows.getFirst()).doesNotContainKeys("instrument_key","isin","claim_token","access_token");
  verifyNoInteractions(http,vault);
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void adjustedRecoveryConvertsOnlyRefetchedProviderRowsUsingRealDatabase()throws Exception{
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='NSE')");
  long id=seedStock();
  db.update("UPDATE instruments SET active=true WHERE id=?",id);
  db.update("DELETE FROM discovery_history_attempts WHERE instrument_id=?",id);
  db.update("DELETE FROM market_candles WHERE instrument_id=?",id);
  db.update("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    VALUES (?,'1d',?::date::timestamp AT TIME ZONE 'Asia/Kolkata',
      (SELECT id FROM data_sources WHERE source_code='UPSTOX'),200,210,198,204,100,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
    """,id,day);
  var token=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"analyticsToken");
  var rights=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketRights");
  var entitlement=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketEntitlement");
  var adjustment=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"adjustedNse");
  var schedulerToken=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"accessToken");
  var gap=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"requestGapMs");
  try{
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken","adjusted-test-token");
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",true);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",true);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"adjustedNse",true);
    org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken","adjusted-test-token");
    org.springframework.test.util.ReflectionTestUtils.setField(discovery,"requestGapMs",0L);
    when(http.text(contains("NSE_EQ%7CINE000A01001"),eq("adjusted-test-token"),anyInt()))
      .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\""+day+"T00:00:00+05:30\",100,105,99,102,200]]}}");
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","NSE",day);
    assertThat(db.queryForMap("SELECT adjustment_status,source_revision FROM market_candles WHERE instrument_id=?",id))
      .containsEntry("adjustment_status","ADJUSTED").containsEntry("source_revision","UPSTOX_V3_PRICE_ADJUSTED_V1");
    assertThat(db.queryForObject("SELECT close FROM market_candles WHERE instrument_id=?",BigDecimal.class,id)).isEqualByComparingTo("102");
    assertThat(db.queryForMap("SELECT status,rows_written FROM discovery_history_attempts WHERE instrument_id=?",id))
      .containsEntry("status","SUCCESS").containsEntry("rows_written",1);
    verifyNoInteractions(vault);
  }finally{
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",token);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",rights);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",entitlement);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"adjustedNse",adjustment);
    org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken",schedulerToken);
    org.springframework.test.util.ReflectionTestUtils.setField(discovery,"requestGapMs",gap);
  }
 }

 @Test void discoveryBackfillsMappedEquityWithoutBorrowingOwnerToken()throws Exception{
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='BSE'),'DISCOVERYTEST','EQ','UPSTOX','INE000A01002','EQ')");
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,instrument_type,isin) VALUES ('BSE_EQ|INE000A01002','BSE','DISCOVERYTEST','EQ','INE000A01002')");
  long instrument=db.queryForObject("SELECT id FROM instruments WHERE symbol='DISCOVERYTEST'",Long.class);
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  when(http.text(contains("BSE_EQ%7CINE000A01002"),eq("discovery-test-token"),anyInt()))
    .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\""+day+"T09:15:00+05:30\",100,105,99,102,200]]}}");
  var priorToken=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"analyticsToken");
  var priorRights=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketRights");
  var priorEntitlement=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketEntitlement");
  var priorSchedulerToken=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"accessToken");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken","discovery-test-token");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",true);
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",true);
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken","discovery-test-token");
  try{
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","BSE",day);
    assertThat(db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=?",Long.class,instrument)).isEqualTo(1);
    assertThat(db.queryForMap("SELECT status,rows_written FROM discovery_history_attempts WHERE instrument_id=?",instrument))
      .containsEntry("status","SUCCESS").containsEntry("rows_written",1);
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","BSE",day);
    verify(http,times(1)).text(contains("BSE_EQ%7CINE000A01002"),eq("discovery-test-token"),anyInt());
    verifyNoInteractions(vault);
  }finally{org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken",priorSchedulerToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",priorToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",priorRights);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",priorEntitlement);}
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void discoveryBalancesExistingCoverageAndExpansion()throws Exception{
  LocalDate end=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='BSE')");
  // Nine overdue established histories and three new instruments: prove that
  // the actual database query enforces both reserved budgets and their order.
  String[] isins=new String[12];
  for(int i=0;i<isins.length;i++){
   String symbol="COVERAGE"+i;
   isins[i]=String.format(java.util.Locale.ROOT,"INE000A%05d",19701+i);
   db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type,active) VALUES ((SELECT id FROM exchanges WHERE code='BSE'),?,'EQ','UPSTOX',?,'EQ',true)",symbol,isins[i]);
   db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,instrument_type,isin) VALUES (?,'BSE',?,'EQ',?)","BSE_EQ|"+isins[i],symbol,isins[i]);
   if(i<9)db.update("""
     INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
     SELECT (SELECT id FROM instruments WHERE symbol=?),'1d',(?::date-g)::timestamp AT TIME ZONE 'Asia/Kolkata',
       (SELECT id FROM data_sources WHERE source_code='MANUAL_CSV'),100,105,99,102,200,true,'VALIDATED_MANUAL','RAW_UNADJUSTED'
     FROM generate_series(1,?) g
     """,symbol,end,i==0?260:50);
   when(http.text(contains("BSE_EQ%7C"+isins[i]),eq("coverage-test-token"),anyInt()))
     .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\""+end+"T09:15:00+05:30\",100,105,99,102,200]]}}");
  }
  Object oldGap=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"requestGapMs");
  var priorToken=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"analyticsToken");
  var priorRights=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketRights");
  var priorEntitlement=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketEntitlement");
  var priorSchedulerToken=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"accessToken");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken","coverage-test-token");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",true);
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",true);
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken","coverage-test-token");
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"requestGapMs",0L);
  try{
   org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","BSE",end);
   var ordered=inOrder(http);
   for(int i=0;i<8;i++)
     ordered.verify(http).text(contains("BSE_EQ%7C"+isins[i]),eq("coverage-test-token"),anyInt());
   for(int i=9;i<11;i++)
     ordered.verify(http).text(contains("BSE_EQ%7C"+isins[i]),eq("coverage-test-token"),anyInt());
   verify(http,never()).text(contains("BSE_EQ%7C"+isins[8]),eq("coverage-test-token"),anyInt());
   verify(http,never()).text(contains("BSE_EQ%7C"+isins[11]),eq("coverage-test-token"),anyInt());
   verify(http,times(10)).text(anyString(),eq("coverage-test-token"),anyInt());
  }finally{
   org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken",priorSchedulerToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",priorToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",priorRights);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",priorEntitlement);
   org.springframework.test.util.ReflectionTestUtils.setField(discovery,"requestGapMs",oldGap);
  }
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void discoveryRepairsKnownInteriorSessionDespiteCurrentLatestDate()throws Exception{
  LocalDate end=LocalDate.of(2026,11,20),missing=LocalDate.of(2026,11,18);
  String isin="INE000A01904";
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='BSE')");
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type,active) VALUES ((SELECT id FROM exchanges WHERE code='BSE'),'GAPREPAIR','EQ','UPSTOX',?,'EQ',true)",isin);
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,instrument_type,isin) VALUES (?,'BSE','GAPREPAIR','EQ',?)","BSE_EQ|"+isin,isin);
  long id=db.queryForObject("SELECT id FROM instruments WHERE symbol='GAPREPAIR'",Long.class);
  db.update("DELETE FROM market_sessions WHERE exchange_id=(SELECT id FROM exchanges WHERE code='BSE') AND session_date BETWEEN ? AND ?",end.minusMonths(15),end);
  for(LocalDate day:List.of(missing,end)){
    db.update("""
      INSERT INTO market_sessions(exchange_id,session_date,session_type,is_trading_day,open_time,close_time)
      VALUES ((SELECT id FROM exchanges WHERE code='BSE'),?,'REGULAR',true,?,?)
      """,day,java.sql.Timestamp.from(day.atTime(9,15).atZone(MarketCalendarService.IST).toInstant()),
      java.sql.Timestamp.from(day.atTime(15,30).atZone(MarketCalendarService.IST).toInstant()));
  }
  db.update("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    SELECT ?,'1d',((?::date-g)::timestamp+interval '9 hours 15 minutes') AT TIME ZONE 'Asia/Kolkata',
      (SELECT id FROM data_sources WHERE source_code='UPSTOX'),100,105,99,102,200,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED'
    FROM generate_series(0,260) g WHERE g<>2
    """,id,end);
  when(http.text(contains("/"+end+"/"+missing),eq("gap-test-token"),anyInt()))
    .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\""+missing+"T09:15:00+05:30\",100,105,99,102,200]]}}");
  var priorToken=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"analyticsToken");
  var priorRights=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketRights");
  var priorEntitlement=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketEntitlement");
  var priorSchedulerToken=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"accessToken");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken","gap-test-token");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",true);
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",true);
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken","gap-test-token");
  try{
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","BSE",end);
    verify(http).text(contains("/"+end+"/"+missing),eq("gap-test-token"),anyInt());
    assertThat(db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=? AND (candle_time AT TIME ZONE 'Asia/Kolkata')::date=?",Long.class,id,missing)).isEqualTo(1);
    db.update("UPDATE discovery_history_attempts SET next_attempt_at=now()-interval '1 second' WHERE instrument_id=?",id);
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","BSE",end);
    verify(http,times(1)).text(contains("BSE_EQ%7C"+isin),eq("gap-test-token"),anyInt());
    verifyNoInteractions(vault);
  }finally{org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken",priorSchedulerToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",priorToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",priorRights);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",priorEntitlement);}
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void operatorHistoryCooldownPersistsAndBlocksOtherVenue()throws Exception{
  db.update("DELETE FROM operator_feed_cooldown");
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='NSE')");
  String isin="INE000A01905";
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type,active) VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'COOLDOWNTEST','EQ','UPSTOX',?,'EQ',true)",isin);
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,instrument_type,isin) VALUES (?,'NSE','COOLDOWNTEST','EQ',?)","NSE_EQ|"+isin,isin);
  LocalDate end=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  when(http.text(contains("NSE_EQ%7C"+isin),eq("cooldown-test-token"),anyInt()))
    .thenThrow(new FeedHttp.ProviderHttpException(429,600));
  var priorToken=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"analyticsToken");
  var priorRights=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketRights");
  var priorEntitlement=org.springframework.test.util.ReflectionTestUtils.getField(stocks,"marketEntitlement");
  var priorSchedulerToken=org.springframework.test.util.ReflectionTestUtils.getField(discovery,"accessToken");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken","cooldown-test-token");
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",true);
  org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",true);
  org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken","cooldown-test-token");
  try{
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","NSE",end);
    assertThat(db.queryForMap("SELECT failure_code,failure_count,blocked_until>now() AS blocked FROM operator_feed_cooldown"))
      .containsEntry("failure_code","PROVIDER_RATE_LIMITED").containsEntry("failure_count",1).containsEntry("blocked",true);
    org.springframework.test.util.ReflectionTestUtils.invokeMethod(discovery,"refreshExchange","BSE",end);
    verify(http,times(1)).text(anyString(),eq("cooldown-test-token"),anyInt());
    verifyNoInteractions(vault);
  }finally{org.springframework.test.util.ReflectionTestUtils.setField(discovery,"accessToken",priorSchedulerToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"analyticsToken",priorToken);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketRights",priorRights);
    org.springframework.test.util.ReflectionTestUtils.setField(stocks,"marketEntitlement",priorEntitlement);}
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void registryRawMappingsAloneDoNotSatisfyAutomaticRefresh()throws Exception{
  // Test fixture schema has no pre-existing public registry; other tests may
  // seed mapping rows, so temporarily make their display names current and
  // remove BSE join eligibility without deleting potentially referenced keys.
  db.update("UPDATE upstox_instrument_map SET display_name=coalesce(display_name,'fixture'),updated_at=now()");
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='BSE')");
  db.update("""
    INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type,active,listing_status)
    VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'REGISTRYNSE','EQ','UPSTOX','INE000A01101','EQ',true,'ACTIVE')
    ON CONFLICT DO NOTHING
    """);
  db.update("""
    INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,isin,instrument_type,display_name)
    VALUES ('NSE_EQ|INE000A01101','NSE','REGISTRYNSE','INE000A01101','EQ','NSE fixture'),
           ('BSE_EQ|INE000A01102','BSE','REGISTRYBSE','INE000A01102','EQ','BSE fixture')
    """);
  var scheduler=new FeedRefreshScheduler(db,mock(UpstoxFeedService.class),mock(AmfiFeedService.class),mock(MarketCalendarService.class),
    new org.springframework.transaction.support.TransactionTemplate(
      new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"masterNeedsRefresh")).isTrue();
  var diagnostics=(List<?>)new DataHealthController(db).summary().get("registryReconciliation");
  assertThat(diagnostics).hasSize(2);
  var bse=(Map<?,?>)diagnostics.getFirst();
  assertThat(bse.get("exchange")).isEqualTo("BSE");
  assertThat(((Number)bse.get("exact_mapped_equities")).longValue()).isZero();
  db.update("""
    INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type,active,listing_status)
    VALUES ((SELECT id FROM exchanges WHERE code='BSE'),'REGISTRYBSE','EQ','UPSTOX','INE000A01102','EQ',true,'ACTIVE')
    ON CONFLICT DO NOTHING
    """);
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"masterNeedsRefresh")).isFalse();
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void freshNavWithLegacyMetadataTriggersBoundedOfficialRefresh()throws Exception{
  long code=987650459L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  db.update("UPDATE public_feed_schedule SET status='IDLE',attempts=0,claim_id=NULL,lease_until=NULL,next_attempt_at=now(),last_success_at=NULL WHERE provider='AMFI'");
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,category,isin_growth) VALUES (?,'Example Direct Plan Growth','Open Ended Schemes(Equity Scheme - Large Cap Fund)','INF000A01003')",code);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,100,'AMFI')",code,today);
  var fundMock=mock(AmfiFeedService.class);
  var scheduler=new FeedRefreshScheduler(db,mock(UpstoxFeedService.class),fundMock,mock(MarketCalendarService.class),
    new org.springframework.transaction.support.TransactionTemplate(
      new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  org.springframework.test.util.ReflectionTestUtils.setField(scheduler,"enabled",true);
  String raw="Open Ended Schemes(Equity Scheme - Large Cap Fund)\nExample Mutual Fund\n"
    +code+";INF000A01003;-;Example Fund;Direct Plan;Growth Option;100;"
    +today.format(java.time.format.DateTimeFormatter.ofPattern("dd-MMM-uuuu",Locale.ENGLISH));
  when(fundMock.refresh()).thenAnswer(invocation->funds.importNav(raw));
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"navMetadataNeedsRefresh")).isTrue();
  scheduler.ensureNav();
  verify(fundMock,times(1)).refresh();
  assertThat(db.queryForMap("SELECT status,error_code FROM public_feed_schedule WHERE provider='AMFI'"))
    .containsEntry("status","SUCCESS").containsEntry("error_code",null);
  assertThat(db.queryForMap("SELECT amfi_plan,amfi_option FROM mutual_fund_schemes WHERE scheme_code=?",code))
    .containsEntry("amfi_plan","DIRECT").containsEntry("amfi_option","GROWTH");
  assertThat(db.queryForObject("SELECT amfi_metadata_date::text FROM mutual_fund_schemes WHERE scheme_code=?",String.class,code))
    .isEqualTo(today.toString());
  assertThat(db.queryForObject("SELECT status FROM public_feed_schedule WHERE provider='AMFI'",String.class)).isEqualTo("SUCCESS");
  db.update("UPDATE public_feed_schedule SET next_attempt_at=now()-interval '1 second' WHERE provider='AMFI'");
  scheduler.ensureNav();
  verify(fundMock,times(1)).refresh();
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void latePublisherTriggersBoundedNavCatchUpWithoutBlockingOthers()throws Exception{
  long early=987650461L,late=987650462L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  db.update("UPDATE public_feed_schedule SET status='SUCCESS',attempts=0,claim_id=NULL,lease_until=NULL,next_attempt_at=now(),last_success_at=now()-interval '3 hours' WHERE provider='AMFI'");
  for(long code:new long[]{early,late})
   db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,category,isin_growth,amfi_plan,amfi_option,amfi_metadata_date) VALUES (?,'Example Direct Plan Growth','Open Ended Schemes(Equity Scheme - Large Cap Fund)',?,'DIRECT','GROWTH',?)",code,"INF000A0"+code%10000,today);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,100,'AMFI'),(?,?,100,'AMFI'),(?,?,101,'AMFI')",early,today,late,today.minusDays(1),early,today.minusDays(1));
  var scheduler=new FeedRefreshScheduler(db,mock(UpstoxFeedService.class),mock(AmfiFeedService.class),mock(MarketCalendarService.class),
    new org.springframework.transaction.support.TransactionTemplate(
      new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"navLaggardsNeedCatchUp")).isTrue();
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,102,'AMFI')",late,today);
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"navLaggardsNeedCatchUp")).isFalse();
  db.update("DELETE FROM mutual_fund_nav WHERE scheme_code=? AND nav_date=?",late,today);
  db.update("UPDATE public_feed_schedule SET last_success_at=now()-interval '10 minutes' WHERE provider='AMFI'");
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"navLaggardsNeedCatchUp")).isFalse();
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void dueSipInstallmentsUpdateHoldingsOnceAtOfficialNavAndCanBeReversed()throws Exception{
  UUID owner=UUID.randomUUID();long code=987650471L;
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",owner,owner+"@example.test");
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,category,isin_growth) VALUES (?,'SIP Example Direct Growth','Open Ended Schemes(Equity Scheme - Large Cap Fund)','INF000A01077')",code);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) SELECT ?,d::date,50,'AMFI' FROM generate_series(current_date-60,current_date,interval '1 day') d",code);
  db.update("INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost,updated_at,units_changed_at) VALUES (?,?,'MUTUAL_FUND',100,10,now(),now()-interval '60 days')",owner,Long.toString(code));
  db.update("INSERT INTO mutual_fund_sip_plans(user_id,scheme_code,scheme_name,monthly_amount,start_date,next_installment_date,updated_at) VALUES (?,?,'SIP Example',5000,current_date-45,current_date-45,now()-interval '60 days')",owner,code);
  var service=new SipInstallmentService(db,new org.springframework.transaction.support.TransactionTemplate(
    new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  assertThat(service.applyDue()).isGreaterThanOrEqualTo(2);
  assertThat(service.applyDue()).isZero();
  var h=db.queryForMap("SELECT quantity,average_cost FROM personal_holdings WHERE user_id=? AND symbol=?",owner,Long.toString(code));
  assertThat(db.queryForObject("SELECT count(*) FROM mutual_fund_sip_installments WHERE user_id=? AND status='APPLIED'",Integer.class,owner)).isEqualTo(2);
  assertThat((BigDecimal)h.get("quantity")).isEqualByComparingTo("300");
  assertThat((BigDecimal)h.get("average_cost")).isEqualByComparingTo("36.666667");
  assertThat(db.queryForObject("SELECT next_installment_date>current_date FROM mutual_fund_sip_plans WHERE user_id=?",Boolean.class,owner)).isTrue();
  UUID last=db.queryForObject("SELECT id FROM mutual_fund_sip_installments WHERE user_id=? ORDER BY due_date DESC LIMIT 1",UUID.class,owner);
  assertThat(service.reverse(owner,last)).isTrue();
  assertThat(service.reverse(owner,last)).isFalse();
  h=db.queryForMap("SELECT quantity,average_cost FROM personal_holdings WHERE user_id=? AND symbol=?",owner,Long.toString(code));
  assertThat((BigDecimal)h.get("quantity")).isEqualByComparingTo("200");
  assertThat((BigDecimal)h.get("average_cost")).isEqualByComparingTo("30");
  // A holding the owner edited after the due date already contains that installment.
  db.update("UPDATE mutual_fund_sip_plans SET next_installment_date=current_date-3,updated_at=now()-interval '60 days' WHERE user_id=?",owner);
  db.update("DELETE FROM mutual_fund_sip_installments WHERE user_id=?",owner);
  db.update("UPDATE personal_holdings SET units_changed_at=now() WHERE user_id=?",owner);
  service.applyDue();
  assertThat(db.queryForObject("SELECT status FROM mutual_fund_sip_installments WHERE user_id=?",String.class,owner)).isEqualTo("SKIPPED_ALREADY_RECORDED");
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo("200");
  UUID skipped=db.queryForObject("SELECT id FROM mutual_fund_sip_installments WHERE user_id=?",UUID.class,owner);
  var nextBefore=db.queryForObject("SELECT next_installment_date FROM mutual_fund_sip_plans WHERE user_id=?",java.sql.Date.class,owner);
  assertThat(service.applySkipped(owner,skipped)).isTrue();
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo("300");
  assertThat(db.queryForObject("SELECT next_installment_date FROM mutual_fund_sip_plans WHERE user_id=?",java.sql.Date.class,owner)).isEqualTo(nextBefore);
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void sipStartDateBuildsHoldingFromHistoricalNavsAndKeepsExistingUnlessReplaced()throws Exception{
  UUID owner=UUID.randomUUID();long code=987650481L;
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",owner,owner+"@example.test");
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,category,isin_growth) VALUES (?,'SIP History Direct Growth','Open Ended Schemes(Equity Scheme - Large Cap Fund)','INF000A01088')",code);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) SELECT ?,d::date,CASE WHEN d::date<current_date-35 THEN 50 ELSE 100 END,'AMFI' FROM generate_series(current_date-100,current_date,interval '1 day') d",code);
  db.update("INSERT INTO mutual_fund_sip_plans(user_id,scheme_code,scheme_name,monthly_amount,start_date,next_installment_date) VALUES (?,?,'SIP History',5000,current_date-75,current_date-75)",owner,code);
  UUID plan=db.queryForObject("SELECT id FROM mutual_fund_sip_plans WHERE user_id=?",UUID.class,owner);
  var service=new SipInstallmentService(db,new org.springframework.transaction.support.TransactionTemplate(
    new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  db.update("INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost) VALUES (?,?,'MUTUAL_FUND',7,7)",owner,Long.toString(code));
  var kept=service.backfill(owner,plan,false,null);
  assertThat(kept).containsEntry("status","HOLDING_KEPT");
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo("7");
  assertThat(db.queryForObject("SELECT count(*) FROM mutual_fund_sip_installments WHERE user_id=?",Integer.class,owner)).isZero();
  var built=service.backfill(owner,plan,true,null);
  assertThat(built).containsEntry("status","BUILT");
  int n=((Number)built.get("installments")).intValue();
  assertThat(n).isBetween(3,4);
  assertThat(db.queryForObject("SELECT count(*) FROM mutual_fund_sip_installments WHERE user_id=? AND status='APPLIED'",Integer.class,owner)).isEqualTo(n);
  BigDecimal units=db.queryForObject("SELECT sum(units) FROM mutual_fund_sip_installments WHERE user_id=?",BigDecimal.class,owner);
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo(units);
  BigDecimal invested=db.queryForObject("SELECT sum(amount) FROM mutual_fund_sip_installments WHERE user_id=?",BigDecimal.class,owner);
  assertThat(db.queryForObject("SELECT average_cost*quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isBetween(invested.subtract(new BigDecimal("1")),invested.add(new BigDecimal("1")));
  assertThat(db.queryForObject("SELECT next_installment_date>current_date FROM mutual_fund_sip_plans WHERE id=?",Boolean.class,plan)).isTrue();
  assertThat(service.applyDue()).isZero();
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo(units);
 }

 @Test
 void sipStartIsDerivedFromInstallmentCountAndDay(){
  assertThat(SipInstallmentService.startFromCount(6,8,LocalDate.of(2026,12,12))).isEqualTo(LocalDate.of(2026,7,8));
  assertThat(SipInstallmentService.startFromCount(1,8,LocalDate.of(2026,12,5))).isEqualTo(LocalDate.of(2026,11,8));
  assertThat(SipInstallmentService.startFromCount(3,31,LocalDate.of(2026,3,31))).isEqualTo(LocalDate.of(2026,1,31));
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void sipReviewHonoursSkipsStepUpsAndLaterEdits()throws Exception{
  UUID owner=UUID.randomUUID();long code=987650491L;
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?,'test')",owner,owner+"@example.test");
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,category,isin_growth) VALUES (?,'SIP Edit Direct Growth','Open Ended Schemes(Equity Scheme - Large Cap Fund)','INF000A01099')",code);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) SELECT ?,d::date,50,'AMFI' FROM generate_series(current_date-200,current_date,interval '1 day') d",code);
  var service=new SipInstallmentService(db,new org.springframework.transaction.support.TransactionTemplate(
    new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  LocalDate start=SipInstallmentService.startFromCount(5,8,today);
  LocalDate second=start.plusMonths(1),third=start.plusMonths(2);
  var preview=service.schedule(code,new BigDecimal("5000"),start,List.of(
    new SipInstallmentService.Adjustment(second,null,true),new SipInstallmentService.Adjustment(third,new BigDecimal("7500"),false)),today);
  assertThat(preview.rows()).hasSize(5);
  assertThat(preview.rows().get(1).skipped()).isTrue();
  assertThat(preview.units()).isEqualByComparingTo("550"); // 100 + skip + 150 + 150 + 150: the step-up carries forward
  assertThat(preview.currentAmount()).isEqualByComparingTo("7500");
  db.update("INSERT INTO mutual_fund_sip_plans(user_id,scheme_code,scheme_name,monthly_amount,start_date,next_installment_date) VALUES (?,?,'SIP Edit',5000,?,?)",owner,code,start,start);
  UUID plan=db.queryForObject("SELECT id FROM mutual_fund_sip_plans WHERE user_id=?",UUID.class,owner);
  var saved=service.backfill(owner,plan,true,List.of(new SipInstallmentService.Adjustment(second,null,true),new SipInstallmentService.Adjustment(third,new BigDecimal("7500"),false)));
  assertThat(saved).containsEntry("status","BUILT").containsEntry("skipped",1L);
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo("550");
  assertThat(db.queryForObject("SELECT monthly_amount FROM mutual_fund_sip_plans WHERE id=?",BigDecimal.class,plan)).isEqualByComparingTo("7500");
  assertThat(db.queryForObject("SELECT count(*) FROM mutual_fund_sip_installments WHERE user_id=? AND status='SKIPPED_BY_OWNER'",Integer.class,owner)).isEqualTo(1);
  assertThat(service.applyDue()).isZero(); // the skipped month is never added later
  UUID first=db.queryForObject("SELECT id FROM mutual_fund_sip_installments WHERE user_id=? AND status='APPLIED' ORDER BY due_date LIMIT 1",UUID.class,owner);
  assertThat(service.editInstallment(owner,first,new BigDecimal("10000"))).isTrue(); // 200 units instead of 100
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo("650");
  assertThat(db.queryForObject("SELECT average_cost FROM personal_holdings WHERE user_id=?",BigDecimal.class,owner)).isEqualByComparingTo("50");
  LocalDate next=db.queryForObject("SELECT next_installment_date FROM mutual_fund_sip_plans WHERE id=?",java.sql.Date.class,plan).toLocalDate();
  assertThat(service.skipNext(owner,plan)).isTrue();
  assertThat(db.queryForObject("SELECT next_installment_date FROM mutual_fund_sip_plans WHERE id=?",java.sql.Date.class,plan).toLocalDate()).isAfter(next);
  assertThat(service.skipNext(owner,plan)).isTrue();
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void publicCatalogJobsDeduplicateRecoverAndIsolateProviders()throws Exception{
  db.update("UPDATE public_feed_schedule SET status='IDLE',attempts=0,claim_id=NULL,lease_until=NULL,next_attempt_at=now(),error_code=NULL");
  var stockMock=mock(UpstoxFeedService.class);
  var fundMock=mock(AmfiFeedService.class);
  var scheduler=new FeedRefreshScheduler(db,stockMock,fundMock,mock(MarketCalendarService.class),
    new org.springframework.transaction.support.TransactionTemplate(
      new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  when(stockMock.syncMaster()).thenThrow(new FeedHttp.ProviderHttpException(429,600)).thenReturn(3);
  when(fundMock.refresh()).thenReturn(5);
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"attempt","UPSTOX","MASTER",false)).isTrue();
  assertThat(db.queryForMap("SELECT status,attempts,error_code FROM public_feed_schedule WHERE provider='UPSTOX'"))
    .containsEntry("status","RETRY").containsEntry("attempts",1).containsEntry("error_code","PROVIDER_RATE_LIMITED");
  assertThat(db.queryForObject("SELECT next_attempt_at>=now()+interval '599 seconds' FROM public_feed_schedule WHERE provider='UPSTOX'",Boolean.class)).isTrue();
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"attempt","UPSTOX","MASTER_AUTO",false)).isFalse();
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"attempt","AMFI","NAV",false)).isTrue();
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"attempt","AMFI","NAV_AUTO",false)).isFalse();
  // Simulate an interrupted persisted run, then recover it through the retry path.
  UUID old=UUID.randomUUID();
  db.update("UPDATE public_feed_schedule SET status='RUNNING',claim_id=?,lease_until=now()-interval '1 second',next_attempt_at=now()-interval '1 second' WHERE provider='UPSTOX'",old);
  db.update("INSERT INTO market_provider_runs(provider,job_name,status,claim_id) VALUES ('UPSTOX','MASTER_RETRY','RUNNING',?)",old);
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"attempt","UPSTOX","MASTER_RETRY",true)).isTrue();
  assertThat(db.queryForMap("SELECT status,attempts,interruptions FROM public_feed_schedule WHERE provider='UPSTOX'"))
    .containsEntry("status","SUCCESS").containsEntry("attempts",2);
  assertThat(db.queryForObject("SELECT status FROM market_provider_runs WHERE claim_id=?",String.class,old)).isEqualTo("FAILED");
  assertThat((Boolean)org.springframework.test.util.ReflectionTestUtils.invokeMethod(scheduler,"attempt","UPSTOX","MASTER_RETRY",true)).isFalse();
  verify(stockMock,times(2)).syncMaster();
  verify(fundMock,times(1)).refresh();
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void exhaustedCatalogRetriesRecoverAtPersistedDeadlineWithoutNewBurst()throws Exception{
  db.update("UPDATE public_feed_schedule SET status='IDLE',attempts=0,claim_id=NULL,lease_until=NULL,next_attempt_at=now(),error_code=NULL");
  db.update("UPDATE public_feed_schedule SET status='FAILED',attempts=5,next_attempt_at=now()+interval '10 minutes',error_code='FEED_VALIDATION_OR_STORAGE_FAILED' WHERE provider='UPSTOX'");
  var stockMock=mock(UpstoxFeedService.class);
  var fundMock=mock(AmfiFeedService.class);
  var scheduler=new FeedRefreshScheduler(db,stockMock,fundMock,mock(MarketCalendarService.class),
    new org.springframework.transaction.support.TransactionTemplate(
      new org.springframework.jdbc.datasource.DataSourceTransactionManager(Objects.requireNonNull(db.getDataSource()))));
  org.springframework.test.util.ReflectionTestUtils.setField(scheduler,"enabled",true);
  // FeedHttp bounds provider Retry-After to 3600 seconds, including a
  // larger supplied value. The exhausted job must keep that full cooldown.
  var limited=new FeedHttp.ProviderHttpException(429,7200);
  assertThat(limited.retryAfterSeconds()).isEqualTo(3600L);
  when(stockMock.syncMaster()).thenThrow(limited).thenReturn(3);
  scheduler.retry();
  verifyNoInteractions(stockMock,fundMock);
  db.update("UPDATE public_feed_schedule SET next_attempt_at=now()-interval '1 second' WHERE provider='UPSTOX'");
  scheduler.retry();
  assertThat(db.queryForMap("SELECT status,attempts,error_code FROM public_feed_schedule WHERE provider='UPSTOX'"))
    .containsEntry("status","FAILED").containsEntry("attempts",5).containsEntry("error_code","PROVIDER_RATE_LIMITED");
  assertThat(db.queryForObject("SELECT next_attempt_at>=now()+interval '3599 seconds' FROM public_feed_schedule WHERE provider='UPSTOX'",Boolean.class)).isTrue();
  scheduler.retry();
  verify(stockMock,times(1)).syncMaster();
  db.update("UPDATE public_feed_schedule SET next_attempt_at=now()-interval '1 second' WHERE provider='UPSTOX'");
  scheduler.retry();
  assertThat(db.queryForMap("SELECT status,attempts,error_code FROM public_feed_schedule WHERE provider='UPSTOX'"))
    .containsEntry("status","SUCCESS").containsEntry("attempts",5).containsEntry("error_code",null);
  scheduler.retry();
  verify(stockMock,times(2)).syncMaster();
  verifyNoInteractions(fundMock);
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void masterRenamesSameIsinWithoutLosingHistoryAndSkipsAmbiguousIdentities()throws Exception{
  authorizeSyntheticMarketData();
  db.update("""
    INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type)
    VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'UMIYA-MRO','EQ','MANUAL_CSV','INE398B01018','EQ'),
           ((SELECT id FROM exchanges WHERE code='NSE'),'RENAMEOLD','EQ','MANUAL_CSV','INE000A01901','EQ'),
           ((SELECT id FROM exchanges WHERE code='NSE'),'RENAMEOCCUPIED','EQ','MANUAL_CSV','INE000A01902','EQ'),
           ((SELECT id FROM exchanges WHERE code='NSE'),'RENAMEOTHEROLD','BE','MANUAL_CSV','INE000A01903','EQ')
    """);
  long id=db.queryForObject("SELECT id FROM instruments WHERE symbol='UMIYA-MRO'",Long.class);
  db.update("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    VALUES (?,'1d','2025-01-06T10:00:00Z',(SELECT id FROM data_sources WHERE source_code='MANUAL_CSV'),100,110,95,105,200,true,'VALIDATED_MANUAL','ADJUSTED')
    """,id);
  db.update("""
    INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,isin,instrument_type)
    VALUES ('NSE_EQ|INE398B01018','NSE','UMIYA-MRO','INE398B01018','EQ')
    """);
  when(http.get(contains("NSE.json.gz"),isNull(),anyInt())).thenReturn("""
    [{"instrument_key":"NSE_EQ|INE398B01018","exchange":"NSE","segment":"NSE_EQ","tick_size":5.0,
      "instrument_type":"EQ","trading_symbol":"MROTEK","isin":"INE398B01018","name":"MROTEK"},
     {"instrument_key":"NSE_EQ|INE000A01901","exchange":"NSE","instrument_type":"EQ",
      "trading_symbol":"RENAMEOCCUPIED","isin":"INE000A01901","name":"RENAMEOCCUPIED"},
     {"instrument_key":"NSE_EQ|INE000A01903","exchange":"NSE","instrument_type":"EQ",
      "trading_symbol":"RENAMEOTHER","isin":"INE000A01903","name":"RENAMEOTHER"},
     {"instrument_key":"NSE_EQ|INE000A0190X","exchange":"NSE","instrument_type":"EQ",
      "trading_symbol":"BADISIN","isin":"INE000A0190X","name":"BADISIN"}]
    """.getBytes());
  when(http.get(contains("BSE.json.gz"),isNull(),anyInt())).thenReturn("[{\"instrument_key\":\"BSE_EQ|INE000A01904\",\"exchange\":\"BSE\",\"instrument_type\":\"EQ\",\"trading_symbol\":\"REGRECONBSE\",\"isin\":\"INE000A01904\",\"name\":\"REGRECONBSE\"}]".getBytes());
  assertThat(stocks.syncMaster()).isEqualTo(2);
  assertThat(stocks.syncMaster()).isEqualTo(2);
  assertThat(db.queryForObject("SELECT id FROM instruments WHERE symbol='MROTEK'",Long.class)).isEqualTo(id);
  assertThat(db.queryForObject("SELECT tick_size FROM instruments WHERE id=?",BigDecimal.class,id)).isEqualByComparingTo("0.05");
  assertThat(db.queryForObject("SELECT close FROM market_candles WHERE instrument_id=?",BigDecimal.class,id)).isEqualByComparingTo("105");
  assertThat(db.queryForObject("SELECT trading_symbol FROM upstox_instrument_map WHERE instrument_key='NSE_EQ|INE398B01018'",String.class)).isEqualTo("MROTEK");
  assertThat(db.queryForObject("SELECT isin FROM instruments WHERE symbol='RENAMEOCCUPIED'",String.class)).isEqualTo("INE000A01902");
  assertThat(db.queryForObject("SELECT count(*) FROM instruments WHERE symbol IN ('RENAMEOLD','RENAMEOTHEROLD','REGRECONBSE')",Integer.class)).isEqualTo(3);
  assertThat(db.queryForObject("SELECT count(*) FROM instruments WHERE symbol IN ('UMIYA-MRO','RENAMEOTHER','BADISIN')",Integer.class)).isZero();
  assertThat(db.queryForObject("SELECT count(*) FROM upstox_instrument_map WHERE trading_symbol IN ('RENAMEOCCUPIED','RENAMEOTHER','BADISIN')",Integer.class)).isZero();
 }

 @Test void providerHistoryDoesNotOverwriteAdjustedManualCandle()throws Exception{
  authorizeSyntheticMarketData();
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='NSE'),'ADJUSTEDTEST','EQ','MANUAL_CSV','INE000A01003','EQ')");
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,instrument_type,isin) VALUES ('NSE_EQ|INE000A01003','NSE','ADJUSTEDTEST','EQ','INE000A01003')");
  long instrument=db.queryForObject("SELECT id FROM instruments WHERE symbol='ADJUSTEDTEST'",Long.class);
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  var stamp=java.sql.Timestamp.from(day.atTime(9,15).atZone(MarketCalendarService.IST).toInstant());
  db.update("INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status) VALUES (?,'1d',?,(SELECT id FROM data_sources WHERE source_code='MANUAL_CSV'),100,110,95,105,200,true,'VALIDATED_MANUAL','ADJUSTED')",instrument,stamp);
  UUID owner=UUID.randomUUID();
  when(http.text(contains("NSE_EQ%7CINE000A01003"),eq("synthetic-analytics-token"),anyInt()))
    .thenReturn("{\"status\":\"success\",\"data\":{\"candles\":[[\""+day+"T09:15:00+05:30\",200,210,190,205,300]]}}");
  assertThatThrownBy(()->stocks.dailyCandles(owner,"NSE_EQ|INE000A01003",day,day)).isInstanceOf(IllegalStateException.class);
  assertThat(db.queryForMap("SELECT close,adjustment_status FROM market_candles WHERE instrument_id=?",instrument))
    .containsEntry("adjustment_status","ADJUSTED");
  assertThat(db.queryForObject("SELECT close FROM market_candles WHERE instrument_id=?",BigDecimal.class,instrument)).isEqualByComparingTo("105");
 }


 @Test
 @org.springframework.transaction.annotation.Transactional
 void amfiPreservesSchemeIdentityAndRejectsConflictingHistory()throws Exception{
  long code=987650456L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  var fmt=java.time.format.DateTimeFormatter.ofPattern("dd-MMM-uuuu",Locale.ENGLISH);
  String prefix="Open Ended Schemes(Equity Scheme - Large Cap Fund)\nExample Mutual Fund\n";
  String row=code+";INF000A01001;-;Example Fund;Direct Plan;Growth Option;125.50;"+today.format(fmt);
  assertThat(funds.importNav(prefix+row)).isEqualTo(1);
  var scheme=db.queryForMap("SELECT amfi_plan,amfi_option,amfi_metadata_date,category,amc_name FROM mutual_fund_schemes WHERE scheme_code=?",code);
  assertThat(scheme).containsEntry("amfi_plan","DIRECT").containsEntry("amfi_option","GROWTH").containsEntry("category","Open Ended Schemes(Equity Scheme - Large Cap Fund)").containsEntry("amc_name","Example Mutual Fund");
  assertThatThrownBy(()->funds.importNav(prefix+row.replace("INF000A01001","INF000A01002"))).isInstanceOf(IllegalStateException.class);
  assertThat(db.queryForObject("SELECT isin_growth FROM mutual_fund_schemes WHERE scheme_code=?",String.class,code)).isEqualTo("INF000A01001");
 }
 @Test void historicalNavRequiresDeclaredIdentityAndUniqueDates()throws Exception{
  long code=987650457L;
  LocalDate day=LocalDate.now(MarketCalendarService.IST).minusDays(1);
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name) VALUES (?,'History Identity Test')",code);
  String formatted=day.format(java.time.format.DateTimeFormatter.ofPattern("dd-MM-yyyy"));
  String item="{\"date\":\""+formatted+"\",\"nav\":\"100\"}";
  for(String payload:List.of("{\"data\":["+item+"]}",
     "{\"meta\":{\"scheme_code\":1},\"data\":["+item+"]}",
     "{\"meta\":{\"scheme_code\":"+code+"},\"data\":["+item+","+item.replace("100","200")+"]}")){
   when(http.text(contains("api.mfapi.in/mf/"+code),isNull(),anyInt())).thenReturn(payload);
   assertThatThrownBy(()->funds.history(code)).isInstanceOf(IllegalStateException.class);
   assertThat(db.queryForObject("SELECT count(*) FROM mutual_fund_nav WHERE scheme_code=?",Long.class,code)).isZero();
  }
  when(http.text(contains("api.mfapi.in/mf/"+code),isNull(),anyInt()))
    .thenReturn("{\"meta\":{\"scheme_code\":"+code+"},\"data\":["+item+","+item+"]}");
  assertThat(funds.history(code)).isEqualTo(1);
  assertThat(db.queryForObject("SELECT count(*) FROM mutual_fund_nav WHERE scheme_code=?",Long.class,code)).isEqualTo(1L);
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void fundHistoryWatchUsesOfficialCategoryAndPreservesAmfiNav()throws Exception{
  long code=987650123L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST),official=today.minusDays(1);
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name,category) VALUES (?,'Example Direct Plan Growth','Open Ended Schemes(Equity Scheme - Large Cap Fund)')",code);
  db.update("""
    INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code)
    SELECT ?,?::date-g,120-g*0.01,CASE WHEN g=0 THEN 'AMFI' ELSE 'MFAPI' END
    FROM generate_series(0,1100) g
    """,code,official);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,999,'MFAPI')",code,today);
  var watch=fundResearch.watch("LARGE_CAP");
  assertThat(watch).containsEntry("status","HISTORICAL_WATCH_ONLY").containsEntry("comparison_date",official.toString());
  assertThat(((Map<?,?>)watch.get("history_gate_counts")).get("ELIGIBLE")).isEqualTo(1);
  assertThat(fundResearch.holdingEvidence(code)).containsEntry("nav_date",official.toString()).containsEntry("nav",120.0);
  assertThat((List<?>)watch.get("items")).hasSize(1);
  assertThat(((List<?>)watch.get("items")).getFirst()).isInstanceOf(Map.class);
  assertThat(((Map<?,?>)((List<?>)watch.get("items")).getFirst()).get("scheme_code")).isEqualTo(code);
  assertThat((List<?>)fundResearch.watch("SMALL_CAP").get("items")).isEmpty();
  String day=official.format(java.time.format.DateTimeFormatter.ofPattern("dd-MM-yyyy"));
  when(http.text(contains("api.mfapi.in/mf/"+code),isNull(),anyInt()))
    .thenReturn("{\"meta\":{\"scheme_code\":"+code+"},\"data\":[{\"date\":\""+day+"\",\"nav\":\"999\"}]}");
  funds.history(code);
  assertThat(db.queryForObject("SELECT nav FROM mutual_fund_nav WHERE scheme_code=? AND nav_date=?",BigDecimal.class,code,official)).isEqualByComparingTo("120");
  assertThat(db.queryForObject("SELECT nav FROM mutual_fund_nav WHERE scheme_code=? AND nav_date=?",BigDecimal.class,code,today)).isEqualByComparingTo("999");
 }


 @Test void healthReportsStoredUpstoxAndAmfiEvidenceWithoutClaimingLiveConnection(){
  seedStock();
  long code=987654111L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name) VALUES (?,'Health Test Direct Growth')",code);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,100,'AMFI')",code,today);
  var health=new DataHealthController(db).summary();
  assertThat(health).containsEntry("providerMode","UPSTOX_DATA_PRESENT").containsEntry("liveMarketDataConnected",false);
  assertThat(((Number)((Map<?,?>)health.get("officialAmfiNav")).get("records")).longValue()).isGreaterThanOrEqualTo(1);
  assertThat(((Number)((Map<?,?>)health.get("upstoxRegistry")).get("records")).longValue()).isGreaterThanOrEqualTo(1);
 }

 @Test void currentSessionIngestionExcludesFormingBars()throws Exception{
  String symbol="INTRADAYTEST",key="NSE_EQ|INE000A01004";
  db.update("INSERT INTO instruments(exchange_id,symbol,series,source,isin,instrument_type) VALUES ((SELECT id FROM exchanges WHERE code='NSE'),?,'EQ','TEST','INE000A01004','EQ')",symbol);
  db.update("INSERT INTO upstox_instrument_map(instrument_key,exchange_code,trading_symbol,isin,instrument_type) VALUES (?,'NSE',?,'INE000A01004','EQ')",key,symbol);
  LocalDate day=LocalDate.now(MarketCalendarService.IST);
  Instant cutoff=day.atTime(9,50).atZone(MarketCalendarService.IST).toInstant();
  String payload="{\"status\":\"success\",\"data\":{\"candles\":["
    +"[\""+day+"T09:45:00+05:30\",100,102,99,101,300],"
    +"[\""+day+"T09:30:00+05:30\",100,102,99,101,200],"
    +"[\""+day+"T09:15:00+05:30\",100,102,99,101,100]]}}";
  when(http.text(contains("/intraday/"),eq("test-only"),anyInt())).thenReturn(payload);
  Integer written=org.springframework.test.util.ReflectionTestUtils.invokeMethod(stocks,"discoveryIntradayCandles","test-only",key,cutoff);
  assertThat(written).isEqualTo(2);
  long instrument=db.queryForObject("SELECT id FROM instruments WHERE symbol=?",Long.class,symbol);
  assertThat(db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=? AND timeframe='15minute' AND is_complete",Long.class,instrument)).isEqualTo(2L);
  assertThat(db.queryForObject("SELECT count(*) FROM market_candles WHERE instrument_id=? AND (candle_time AT TIME ZONE 'Asia/Kolkata')::time='09:45:00'",Long.class,instrument)).isZero();
  verifyNoInteractions(vault);
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void bulkDiscoveryQuoteUsesExactMappingAndStoresOnlyObservedEvidence()throws Exception{
  long id=seedStock();
  db.update("UPDATE instruments SET active=false WHERE exchange_id=(SELECT id FROM exchanges WHERE code='NSE') AND id<>?",id);
  db.update("UPDATE instruments SET active=true,listing_status='ACTIVE' WHERE id=?",id);
  db.update("DELETE FROM discovery_quote_screen WHERE instrument_id=?",id);
  db.update("DELETE FROM operator_feed_cooldown WHERE scope='UPSTOX_OPERATOR'");
  Instant now=Instant.now();
  var json=new com.fasterxml.jackson.databind.ObjectMapper();
  var root=json.createObjectNode().put("status","success");
  var q=root.putObject("data").putObject("NSE_EQ:FEEDTEST");
  q.put("instrument_token","NSE_EQ|INE000A01001").put("symbol","FEEDTEST")
   .put("last_trade_time",Long.toString(now.minusSeconds(3).toEpochMilli())).put("timestamp",now.toString())
   .put("last_price",102).put("prev_close_price",100).put("average_price",101).put("volume",200000);
  var depth=q.putObject("depth");depth.putArray("buy").addObject().put("price",101.9);depth.putArray("sell").addObject().put("price",102.1);
  when(http.text(contains("/v3/market-quote/quotes?instrument_key=NSE_EQ%7CINE000A01001"),eq("fixture-quote-token"),anyInt())).thenReturn(root.toString());
  Object old=org.springframework.test.util.ReflectionTestUtils.getField(quoteScreen,"token");
  org.springframework.test.util.ReflectionTestUtils.setField(quoteScreen,"token","fixture-quote-token");
  try{
   Boolean result=org.springframework.test.util.ReflectionTestUtils.invokeMethod(quoteScreen,"refresh","NSE",now.minusSeconds(3600),now.plusSeconds(3600));
   assertThat(result).isTrue();
   assertThat(db.queryForObject("SELECT state FROM discovery_quote_screen WHERE instrument_id=?",String.class,id)).isEqualTo("PRIORITY");
   assertThat(db.queryForObject("SELECT recent_priority FROM discovery_quote_coverage WHERE exchange='NSE'",Long.class)).isEqualTo(1L);
   assertThat(db.queryForObject("SELECT last_price FROM discovery_quote_screen WHERE instrument_id=?",BigDecimal.class,id)).isEqualByComparingTo("102");
   org.springframework.test.util.ReflectionTestUtils.invokeMethod(quoteScreen,"refresh","NSE",now.minusSeconds(3600),now.plusSeconds(3600));
   verify(http,times(1)).text(contains("/v3/market-quote/quotes?"),eq("fixture-quote-token"),anyInt());
  }finally{org.springframework.test.util.ReflectionTestUtils.setField(quoteScreen,"token",old);}
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void candidateQueueRetainsDatedActivityAndSeparatesSpecialAndLowActivity(){
  long id=seedStock();
  db.update("UPDATE instruments SET active=true,listing_status='ACTIVE' WHERE id=?",id);
  db.update("DELETE FROM discovery_suspended_listing WHERE exchange='NSE' AND isin='INE000A01001'");
  db.update("UPDATE upstox_instrument_map SET security_type='NORMAL',security_observed_at=now() WHERE instrument_key='NSE_EQ|INE000A01001'");
  db.update("DELETE FROM discovery_amfi_cap WHERE isin='INE000A01001'");
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  LocalDate period=LocalDate.of(today.getYear(),6,30);
  if(!period.isBefore(today))period=LocalDate.of(today.getYear()-1,12,31);
  db.update("INSERT INTO discovery_amfi_cap(isin,category,average_cap_cr,as_of) VALUES ('INE000A01001','MID_CAP',2000,?)",period);
  db.update("DELETE FROM discovery_activity_day WHERE instrument_id=?",id);
  for(int d=1;d<=3;d++){
   var day=today.minusDays(d);
   var stamp=java.sql.Timestamp.from(day.atTime(14,45).atZone(MarketCalendarService.IST).toInstant());
   db.update("""
    INSERT INTO discovery_activity_day(instrument_id,instrument_key,isin,session_date,observed_at,response_at,
       session_volume,turnover_proxy,spread_percent,day_change_percent,late_session)
    VALUES (?,'NSE_EQ|INE000A01001','INE000A01001',?,?,?,10000,1000000,0.4,1,true)
    """,id,day,stamp,stamp);
  }
  assertThat(db.queryForObject("SELECT queue_state FROM discovery_candidate_queue WHERE instrument_id=?",String.class,id)).isEqualTo("REPEATED_LOW_ACTIVITY_REVIEW");
  db.update("UPDATE discovery_activity_day SET turnover_proxy=25000000 WHERE instrument_id=? AND session_date=?",id,today.minusDays(1));
  assertThat(db.queryForObject("SELECT swing_activity_hint FROM discovery_candidate_queue WHERE instrument_id=?",Boolean.class,id)).isTrue();
  assertThat(db.queryForObject("SELECT intraday_activity_hint FROM discovery_candidate_queue WHERE instrument_id=?",Boolean.class,id)).isFalse();
  db.update("UPDATE upstox_instrument_map SET security_type='PCA' WHERE instrument_key='NSE_EQ|INE000A01001'");
  assertThat(db.queryForObject("SELECT priority FROM discovery_candidate_queue WHERE instrument_id=?",Integer.class,id)).isZero();
  db.update("INSERT INTO discovery_suspension_snapshot(singleton,retrieved_at,record_count) VALUES(true,now(),1) ON CONFLICT(singleton) DO UPDATE SET retrieved_at=excluded.retrieved_at,record_count=1");
  db.update("INSERT INTO discovery_suspended_listing(exchange,isin,instrument_key) VALUES ('NSE','INE000A01001','NSE_EQ|INE000A01001')");
  assertThat(db.queryForObject("SELECT queue_state FROM discovery_candidate_queue WHERE instrument_id=?",String.class,id)).isEqualTo("SUSPENDED_REPORTED");
  db.update("UPDATE discovery_suspension_snapshot SET retrieved_at=now()-interval '80 hours'");
  db.update("UPDATE upstox_instrument_map SET security_type='NORMAL',security_observed_at=now() WHERE instrument_key='NSE_EQ|INE000A01001'");
  assertThat(db.queryForObject("SELECT queue_state FROM discovery_candidate_queue WHERE instrument_id=?",String.class,id)).isEqualTo("SUSPENDED_REPORTED");
  assertThat(db.queryForObject("SELECT security_evidence_at<now()-interval '72 hours' FROM discovery_security_context WHERE instrument_id=?",Boolean.class,id)).isTrue();
  db.update("DELETE FROM discovery_suspended_listing WHERE instrument_key='NSE_EQ|INE000A01001'");
  db.update("UPDATE discovery_suspension_snapshot SET retrieved_at=now(),record_count=0");
  assertThat(db.queryForObject("SELECT security_state FROM discovery_security_context WHERE instrument_id=?",String.class,id)).isEqualTo("NORMAL");
 }
 @Test
 @org.springframework.transaction.annotation.Transactional
 void fundHoldingSaveUsesStoredDatedNavAndExactSchemeInsteadOfClientPrice()throws Exception{
  UUID owner=UUID.randomUUID(),other=UUID.randomUUID();
  db.update("INSERT INTO atlas_users(id,email,password_hash) VALUES (?,?, 'test'),(?,?,'test')",owner,owner+"@example.test",other,other+"@example.test");
  long code=987654321L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST),navDay=today.minusDays(9);
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name) VALUES (?,'Holding Test Direct Growth')",code);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,100,'AMFI'),(?,?,120,'AMFI'),(?,?,999,'AMFI')",
    code,navDay.minusDays(1),code,navDay,code,today.plusDays(1));
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,777,'MFAPI')",code,today);
  user(owner);
  String input="{\"symbol\":\""+code+"\",\"assetType\":\"MUTUAL_FUND\",\"quantity\":12.5,\"averageCost\":90,\"lastPrice\":999,\"notes\":\"wrong name\"}";
  mvc.perform(post("/api/v1/portfolio/holdings").contentType("application/json").content(input))
    .andExpect(status().isOk()).andExpect(jsonPath("$.symbol").value(Long.toString(code)));
  var row=db.queryForMap("""
    SELECT quantity,last_price,previous_close,notes,(price_as_of AT TIME ZONE 'Asia/Kolkata')::date::text nav_day
    FROM personal_holdings WHERE user_id=? AND symbol=?
    """,owner,Long.toString(code));
  assertThat((BigDecimal)row.get("last_price")).isEqualByComparingTo("120");
  assertThat((BigDecimal)row.get("previous_close")).isEqualByComparingTo("100");
  assertThat(row).containsEntry("nav_day",navDay.toString()).containsEntry("notes","Holding Test Direct Growth");
  assertThat(portfolioRefresh.refreshFunds(owner)).containsEntry("updated",1);
  assertThat(db.queryForObject("SELECT last_price FROM personal_holdings WHERE user_id=? AND symbol=?",BigDecimal.class,owner,Long.toString(code)))
    .isEqualByComparingTo("120");
  mvc.perform(get("/api/v1/portfolio/holdings")).andExpect(status().isOk()).andExpect(jsonPath("$[0].valuation_status").value("STALE"));
  mvc.perform(post("/api/v1/portfolio/holdings").contentType("application/json").content(input.replace("12.5","15.5"))).andExpect(status().isOk());
  assertThat(db.queryForObject("SELECT quantity FROM personal_holdings WHERE user_id=? AND symbol=?",BigDecimal.class,owner,Long.toString(code))).isEqualByComparingTo("15.5");
  long unanchored=987654320L;
  db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name) VALUES (?,'Unanchored Direct Growth')",unanchored);
  db.update("INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code) VALUES (?,?,777,'MFAPI')",unanchored,today);
  mvc.perform(post("/api/v1/portfolio/holdings").contentType("application/json")
      .content(input.replace(Long.toString(code),Long.toString(unanchored))))
      .andExpect(status().isOk());
  assertThat(db.queryForMap("SELECT last_price,price_as_of FROM personal_holdings WHERE user_id=? AND symbol=?",
      owner,Long.toString(unanchored))).containsEntry("last_price",null).containsEntry("price_as_of",null);
  user(other);
  mvc.perform(get("/api/v1/portfolio/holdings")).andExpect(status().isOk()).andExpect(content().json("[]"));
 }

 @Test
 @org.springframework.transaction.annotation.Transactional
 void historyRepairDetectsInteriorGapsDespiteEnoughRows()throws Exception{
  long broken=987654322L,complete=987654323L;
  LocalDate today=LocalDate.now(MarketCalendarService.IST),end=today.minusDays(1);
  for(long code:List.of(broken,complete)){
   db.update("INSERT INTO mutual_fund_schemes(scheme_code,scheme_name) VALUES (?,'Fund repair test')",code);
   db.update("""
     INSERT INTO mutual_fund_nav(scheme_code,nav_date,nav,source_code)
     SELECT ?,?::date-g,100,CASE WHEN g=0 THEN 'AMFI' ELSE 'MFAPI' END
     FROM generate_series(0,1110) g
     """,code,end);
  }
  db.update("DELETE FROM mutual_fund_nav WHERE scheme_code=? AND nav_date BETWEEN ? AND ?",broken,end.minusDays(500),end.minusDays(480));
  String needs=(String)org.springframework.test.util.ReflectionTestUtils.getField(FundHistoryResearchService.class,"NEEDS_HISTORY");
  assertThat(db.queryForList("SELECT s.scheme_code FROM mutual_fund_schemes s WHERE s.scheme_code IN (?,?) "+needs,Long.class,broken,complete,today,today))
    .containsExactly(broken);
 }

}
