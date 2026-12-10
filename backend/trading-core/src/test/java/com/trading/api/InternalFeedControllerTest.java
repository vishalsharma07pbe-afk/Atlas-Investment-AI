package com.trading.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.*;

import jakarta.servlet.http.HttpServletRequest;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.server.ResponseStatusException;

class InternalFeedControllerTest {
  private InternalFeedController controller(JdbcTemplate jdbc,String token) {
    return new InternalFeedController(jdbc,mock(InstrumentController.class),
      mock(MarketDataController.class),mock(DataHealthController.class),token);
  }

  @Test void returnsOnlyResolvedPublicInstrumentSelections() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    when(jdbc.queryForList(contains("DISTINCT upper(symbol)"),eq(String.class)))
      .thenReturn(List.of("MISSING","RELIANCE"));
    when(jdbc.queryForList(contains("row_number()"))).thenReturn(List.of(
      new LinkedHashMap<>(Map.of("symbol","RELIANCE","instrument_key","NSE_EQ|INE002A01018",
        "exchange_code","NSE","instrument_type","EQ"))));
    Map<String,Object> result=controller(jdbc,"service-secret").equitySubscriptions(request);
    assertThat(result.get("resolved_count")).isEqualTo(1);
    assertThat(result.get("missing_symbols")).isEqualTo(List.of("MISSING"));
    assertThat(result).doesNotContainKeys("user_id","quantity");
  }

  @Test void rejectsMissingOrIncorrectServiceToken() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    when(request.getHeader(anyString())).thenReturn("wrong");
    InternalFeedController controller=controller(jdbc,"service-secret");
    assertThatThrownBy(()->controller.equitySubscriptions(request))
      .isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
  }

  @Test void datedCashIdentityRequiresTokenAndCurrentGrant() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    assertThatThrownBy(()->api.datedCashIdentities(request,"INE002A01018")).isInstanceOf(ResponseStatusException.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    assertThat(api.datedCashIdentities(request,"INE002A01018")).containsEntry("status","DISABLED_OR_NOT_AUTHORIZED");
    api.nseArchiveAuthorized=true;
    api.nseArchiveUntil=java.time.OffsetDateTime.now().plusHours(1).toString();
    assertThatThrownBy(()->api.datedCashIdentities(request,"INVALID")).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
    when(jdbc.queryForList(contains("observed_isin"),eq("INE002A01018"))).thenReturn(List.of(Map.of("trade_date","2026-12-08","symbol","RELIANCE","isin","INE002A01018","source_sha256","a".repeat(64))));
    assertThat(api.datedCashIdentities(request,"INE002A01018")).containsEntry("status","DATED_ARCHIVE_IDENTITIES");
    verify(jdbc).queryForList(contains("a.artifact_sha256=r.artifact_sha256"),eq("INE002A01018"));
  }

  @Test void discoveryBatchRequiresTokenAndBoundedUniqueIds() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    InternalFeedController controller=controller(jdbc,"service-secret");
    assertThatThrownBy(()->controller.discoveryUniverse(request,"NSE")).isInstanceOf(ResponseStatusException.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    assertThatThrownBy(()->controller.discoveryCandles(request,"NSE",List.of(7L,7L))).isInstanceOf(ResponseStatusException.class);
    assertThatThrownBy(()->controller.discoveryCandles(request,"OTHER",List.of(7L))).isInstanceOf(ResponseStatusException.class);
    assertThatThrownBy(()->controller.discoveryCandles(request,"NSE",java.util.stream.LongStream.rangeClosed(1,21).boxed().toList())).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
  }

  @Test void pagedDiscoveryReadsAnnualDepthWithoutChangingLegacyBatchLimit() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    String cutoff=java.time.Instant.now().minusSeconds(1).toString();
    var stamp=java.sql.Timestamp.from(java.time.Instant.parse(cutoff));
    api.discoveryCandles(request,"NSE",List.of(7L));
    verify(jdbc).queryForList(contains("ORDER BY b.candle_time DESC LIMIT 250"),eq("NSE"),eq(7L));
    api.discoveryCandles(request,"NSE",List.of(7L),cutoff);
    verify(jdbc).queryForList(argThat(sql->sql.contains("ORDER BY b.candle_time DESC LIMIT 253")&&sql.contains("b.received_at<=?")),eq(stamp),eq("NSE"),eq(7L));
  }

  @Test void strategyBenchmarkRequiresCredentialAndUsesFixedPublicIndex() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    assertThatThrownBy(()->api.strategyBenchmark(request)).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    when(jdbc.queryForList(contains("NSE_INDEX|Nifty 50"))).thenReturn(List.of(Map.of("close",100)));
    assertThat(api.strategyBenchmark(request)).containsEntry("benchmark_key","NSE_INDEX|Nifty 50")
      .containsEntry("kind","PRICE_INDEX").doesNotContainKeys("user_id","quantity");
    verify(jdbc).queryForList(contains("NSE_INDEX|Nifty 50"));
  }

  @Test void strategyCalendarRequiresCredentialAndKnownVenue() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    assertThatThrownBy(()->api.strategyCalendar(request,"NSE")).isInstanceOf(ResponseStatusException.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    assertThatThrownBy(()->api.strategyCalendar(request,"OTHER")).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
    when(jdbc.queryForList(contains("generate_series(1,CAST(? AS integer))"),any(java.time.LocalDate.class),eq(1100),eq("NSE")))
      .thenReturn(List.of(Map.of("trade_date","2026-11-11","state","REGULAR")));
    assertThat(api.strategyCalendar(request,"NSE")).containsEntry("exchange","NSE").containsKey("days");
    verify(jdbc).queryForList(contains("generate_series(1,CAST(? AS integer))"),any(java.time.LocalDate.class),eq(1100),eq("NSE"));
  }

  @Test void sessionContextRequiresInternalCredential() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    assertThatThrownBy(()->api.sessionContext(request)).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    var result=api.sessionContext(request);
    assertThat(result).containsEntry("timezone","Asia/Kolkata");
    assertThat((List<?>)result.get("sessions")).hasSize(2);
  }

  @Test void protectsAndDelegatesReadOnlyResearchData() {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    InstrumentController instruments=mock(InstrumentController.class);
    MarketDataController marketData=mock(MarketDataController.class);
    DataHealthController dataHealth=mock(DataHealthController.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    when(instruments.list(20,null,"NSE")).thenReturn(List.of(Map.of("symbol","TCS")));
    when(marketData.candles(7,250)).thenReturn(Map.of("count",21));
    InternalFeedController controller=new InternalFeedController(jdbc,instruments,marketData,dataHealth,"service-secret");
    assertThat(controller.instruments(request,20,null,"NSE")).hasSize(1);
    assertThat(controller.candles(request,7,250)).containsEntry("count",21);
    verify(instruments).list(20,null,"NSE");
    verify(marketData).candles(7,250);
  }

  @Test void capPublicationRequiresServiceCredentialAndRightsAndCompleteDatedRows(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    var body=new com.fasterxml.jackson.databind.ObjectMapper().createObjectNode();
    assertThatThrownBy(()->api.amfiEquityCaps(request,body)).isInstanceOf(ResponseStatusException.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    assertThatThrownBy(()->api.amfiEquityCaps(request,body)).isInstanceOf(ResponseStatusException.class);
    api.capUsageRights=true;
    assertThatThrownBy(()->api.amfiEquityCaps(request,body)).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
  }

  @Test void capPublicationValidatesAllRowsBeforeReplacingAndRejectsOlderEvidence(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    var api=controller(jdbc,"service-secret");api.capUsageRights=true;
    var today=java.time.LocalDate.now(com.trading.market.MarketCalendarService.IST);
    var period=java.time.LocalDate.of(today.getYear(),6,30);
    if(!period.isBefore(today))period=java.time.LocalDate.of(today.getYear()-1,12,31);
    if(today.getMonthValue()==12&&today.getDayOfMonth()==31)period=java.time.LocalDate.of(today.getYear(),6,30);
    var body=new com.fasterxml.jackson.databind.ObjectMapper().createObjectNode().put("as_of",period.toString());
    var items=body.putArray("items");
    for(int i=0;i<251;i++)items.addObject().put("isin",String.format(java.util.Locale.ROOT,"INE000A%05d",i+1))
      .put("category",i<100?"LARGE_CAP":i<250?"MID_CAP":"SMALL_CAP").put("average_cap_cr",2000-i);
    when(jdbc.queryForObject(contains("as_of>?"),eq(Boolean.class),eq(period))).thenReturn(false,true);
    assertThat(api.amfiEquityCaps(request,body)).containsEntry("count",251).containsEntry("as_of",period.toString());
    verify(jdbc).update("DELETE FROM discovery_amfi_cap");
    verify(jdbc).batchUpdate(eq("INSERT INTO discovery_amfi_cap(isin,category,average_cap_cr,as_of) VALUES (?,?,?,?)"),org.mockito.ArgumentMatchers.<List<Object[]>>any());
    assertThatThrownBy(()->api.amfiEquityCaps(request,body)).isInstanceOf(ResponseStatusException.class);
    verify(jdbc,times(1)).update("DELETE FROM discovery_amfi_cap");
    items.add(items.get(0));
    assertThatThrownBy(()->api.amfiEquityCaps(request,body)).isInstanceOf(ResponseStatusException.class);
    verify(jdbc,times(1)).update("DELETE FROM discovery_amfi_cap");
  }

  @Test void discoveryPagesRequireCredentialKnownVenueAndNonnegativeCursor(){
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    HttpServletRequest request=mock(HttpServletRequest.class);
    var api=controller(jdbc,"service-secret");
    String cutoff=java.time.Instant.now().minusSeconds(1).toString();
    assertThatThrownBy(()->api.discoveryUniversePage(request,"NSE",0,cutoff)).isInstanceOf(ResponseStatusException.class);
    when(request.getHeader("X-Atlas-Service-Token")).thenReturn("service-secret");
    assertThatThrownBy(()->api.discoveryUniversePage(request,"OTHER",0,cutoff)).isInstanceOf(ResponseStatusException.class);
    assertThatThrownBy(()->api.discoveryUniversePage(request,"NSE",-1,cutoff)).isInstanceOf(ResponseStatusException.class);
    assertThatThrownBy(()->api.discoveryUniversePage(request,"NSE",0,"invalid")).isInstanceOf(ResponseStatusException.class);
    verifyNoInteractions(jdbc);
    when(jdbc.queryForList(contains("WHERE id>? ORDER BY id LIMIT 200"),eq("NSE"),eq(java.sql.Timestamp.from(java.time.Instant.parse(cutoff))),eq("NSE"),eq(200L))).thenReturn(List.of(Map.of("id",201L)));
    assertThat(api.discoveryUniversePage(request,"NSE",200,cutoff)).hasSize(1);
  }
}
