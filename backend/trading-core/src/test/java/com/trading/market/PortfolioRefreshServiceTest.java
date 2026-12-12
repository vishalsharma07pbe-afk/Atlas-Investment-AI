package com.trading.market;

import java.util.*;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class PortfolioRefreshServiceTest {
  @Test void fundOptionUsesExplicitPlanAndMatchingPublisherPrefix(){
    assertEquals("GROWTH",AmfiFeedService.explicitOption("DIRECT","Direct Growth"));
    assertEquals("GROWTH",AmfiFeedService.explicitOption("REGULAR","Regular Growth Option"));
    assertNull(AmfiFeedService.explicitOption("DIRECT","Regular Growth"));
    assertNull(AmfiFeedService.explicitOption(null,"Direct Growth"));
    assertNull(AmfiFeedService.explicitOption("DIRECT","Bonus Option"));
  }

  @Test void acceptsDatedProviderCloseOnlyAfterVerifiedSessionAndPublicationDelay()throws Exception{
    var quote=new ObjectMapper().readTree("""
      {"ltp":103,"previous_close":100,"daily_close":{"price":102,"date":"2026-12-11"}}
      """);
    var completed=new LinkedHashMap<String,Object>(Map.of("phase","CLOSED","latest_completed_date","2026-12-11",
      "latest_completed_close_at","2026-12-11T10:30:00Z"));
    var close=PortfolioRefreshService.providerClose(quote,completed,Instant.parse("2026-12-12T10:00:00Z"));
    assertEquals(new BigDecimal("102"),close.get("official_close"));
    assertEquals(new BigDecimal("100"),close.get("official_previous_close"));
    assertEquals("UPSTOX_DAILY_CLOSE",close.get("source"));
    assertTrue(PortfolioRefreshService.providerClose(quote,completed,Instant.parse("2026-12-11T10:59:59Z")).isEmpty());
    completed.put("phase","MARKET_HOURS");
    assertTrue(PortfolioRefreshService.providerClose(quote,completed,Instant.parse("2026-12-14T10:00:00Z")).isEmpty());
    completed.put("phase","POST_MARKET");
    completed.put("latest_completed_date","2026-12-14");
    assertTrue(PortfolioRefreshService.providerClose(quote,completed,Instant.parse("2026-12-14T11:00:00Z")).isEmpty());
  }

  @Test void refreshesNavForExplicitOwnerWithoutBrokerAccess(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService provider=mock(UpstoxFeedService.class);
    UUID owner=UUID.randomUUID();
    java.sql.Date date=java.sql.Date.valueOf(LocalDate.now().minusDays(1));
    BigDecimal nav=new BigDecimal("101.25");
    when(jdbc.queryForList(contains("SELECT id,user_id,symbol,asset_type"),eq(owner)))
      .thenReturn(List.of(Map.of("id",7L,"user_id",owner,"symbol","123","asset_type","MUTUAL_FUND")));
    when(jdbc.queryForList(contains("FROM mutual_fund_nav"),eq(123L)))
      .thenReturn(List.of(Map.of("nav",nav,"nav_date",date)));
    when(jdbc.update(contains("WHERE id=? AND user_id=? AND symbol=?"),eq(nav),isNull(),eq(date),eq(7L),eq(owner),eq("123"),eq(date),eq(date))).thenReturn(1);
    var result=new PortfolioRefreshService(jdbc,provider,mock(ExchangeCloseEvidence.class)).refreshUser(owner,false);
    assertEquals(1,result.get("updated"));
    verifyNoInteractions(provider);
    var navQuery=org.mockito.ArgumentCaptor.forClass(String.class);
    verify(jdbc).queryForList(navQuery.capture(),eq(123L));
    assertTrue(navQuery.getValue().contains("n.source_code='AMFI'"));
    assertTrue(navQuery.getValue().contains("JOIN mutual_fund_schemes"));
  }

  @Test void absentOfficialAnchorDoesNotPromoteUnverifiedFundPrice(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService provider=mock(UpstoxFeedService.class);
    UUID owner=UUID.randomUUID();
    when(jdbc.queryForList(contains("SELECT id,user_id,symbol,asset_type"),eq(owner)))
      .thenReturn(List.of(Map.of("id",7L,"user_id",owner,"symbol","123","asset_type","MUTUAL_FUND")));
    when(jdbc.queryForList(contains("FROM mutual_fund_nav"),eq(123L))).thenReturn(List.of());
    var result=new PortfolioRefreshService(jdbc,provider,mock(ExchangeCloseEvidence.class)).refreshUser(owner,false);
    assertEquals(0,result.get("updated"));
    assertTrue(result.get("skipped").toString().contains("OFFICIAL_AMFI_NAV_UNAVAILABLE"));
    verify(jdbc,never()).update(anyString(),any(),any(),any(),any(),any(),any(),any(),any());
    verifyNoInteractions(provider);
  }

  @Test void rejectedAuthorizationDoesNotRetryEachHoldingInSamePass()throws Exception{
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService provider=mock(UpstoxFeedService.class);
    UUID owner=UUID.randomUUID();
    when(jdbc.queryForList(contains("SELECT id,user_id,symbol,asset_type"),eq(owner)))
      .thenReturn(List.of(Map.of("id",7L,"user_id",owner,"symbol","ONE","asset_type","EQUITY"),
        Map.of("id",8L,"user_id",owner,"symbol","TWO","asset_type","EQUITY")));
    when(jdbc.queryForList(contains("SELECT i.id,i.exchange,m.instrument_key"),eq("ONE")))
      .thenReturn(List.of(Map.of("id",3L,"exchange","NSE","instrument_key","NSE_EQ|INE002A01018")));
    when(provider.quote(owner,"NSE_EQ|INE002A01018")).thenThrow(new FeedHttp.ProviderHttpException(401));
    var result=new PortfolioRefreshService(jdbc,provider,mock(ExchangeCloseEvidence.class)).refreshUser(owner,false);
    assertEquals(0,result.get("updated"));
    assertTrue(result.get("skipped").toString().contains("UPSTOX_REAUTHORIZATION_REQUIRED"));
    verify(provider,times(1)).quote(eq(owner),anyString());
    verify(jdbc,never()).queryForList(contains("SELECT i.id,i.exchange,m.instrument_key"),eq("TWO"));
  }

  @Test void invalidAndFutureNavObservationsCannotOverwriteHoldings(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService provider=mock(UpstoxFeedService.class);
    UUID owner=UUID.randomUUID();
    when(jdbc.queryForList(contains("SELECT id,user_id,symbol,asset_type"),eq(owner)))
      .thenReturn(List.of(Map.of("id",7L,"user_id",owner,"symbol","123","asset_type","MUTUAL_FUND")));
    when(jdbc.queryForList(contains("FROM mutual_fund_nav"),eq(123L)))
      .thenReturn(List.of(Map.of("nav",BigDecimal.ONE,"nav_date",LocalDate.now(MarketCalendarService.IST).plusDays(1))),
                  List.of(Map.of("nav",BigDecimal.ZERO,"nav_date",LocalDate.now(MarketCalendarService.IST))));
    var service=new PortfolioRefreshService(jdbc,provider,mock(ExchangeCloseEvidence.class));
    assertTrue(service.refreshUser(owner,false).get("skipped").toString().contains("INVALID_NAV_OBSERVATION"));
    assertTrue(service.refreshUser(owner,false).get("skipped").toString().contains("INVALID_NAV_OBSERVATION"));
    verify(jdbc,never()).update(anyString(),any(),any(),any(),any(),any(),any(),any());
    verifyNoInteractions(provider);
  }

  @Test void boundedBackgroundBatchUsesOwnerFromClaimedRow(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService provider=mock(UpstoxFeedService.class);
    when(jdbc.queryForList(contains("FOR UPDATE SKIP LOCKED"),eq(false),eq(10))).thenReturn(List.of());
    var result=new PortfolioRefreshService(jdbc,provider,mock(ExchangeCloseEvidence.class)).refreshDue(100);
    assertEquals(0,result.get("total"));
    verify(jdbc).queryForList(contains("RETURNING h.id,h.user_id"),eq(false),eq(10));
    var query=org.mockito.ArgumentCaptor.forClass(String.class);
    verify(jdbc).queryForList(query.capture(),eq(false),eq(10));
    assertFalse(query.getValue().contains("broker_credentials"));
    verify(provider).hasConfiguredMarketToken();
    verifyNoMoreInteractions(provider);
  }
  @Test void explicitFundRefreshNeverRequestsStockProviders(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService provider=mock(UpstoxFeedService.class);
    UUID owner=UUID.randomUUID();
    when(jdbc.queryForList(contains("AND asset_type='MUTUAL_FUND'"),eq(owner))).thenReturn(List.of());
    var result=new PortfolioRefreshService(jdbc,provider,mock(ExchangeCloseEvidence.class)).refreshFunds(owner);
    assertEquals(0,result.get("total"));
    verifyNoInteractions(provider);
  }

}
