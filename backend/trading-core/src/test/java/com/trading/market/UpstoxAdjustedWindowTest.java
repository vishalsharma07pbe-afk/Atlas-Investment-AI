package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.LocalDate;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class UpstoxAdjustedWindowTest {
  private final ObjectMapper json=new ObjectMapper();
  private final LocalDate first=LocalDate.of(2026,11,26),last=first.plusDays(1);
  private String body(String rows){return "{\"status\":\"success\",\"data\":{\"candles\":["+rows+"]}}";}
  private String bar(LocalDate day){return "[\""+day+"T00:00:00+05:30\",100,105,95,102,1234,0]";}
  @Test void validatesAndSortsCompleteWindowBeforeWrites()throws Exception{
    var rows=UpstoxFeedService.validatedPriceWindow(json.readTree(body(bar(last)+","+bar(first))),first,last);
    assertEquals(2,rows.size());
    assertEquals(first,rows.getFirst().date());
    assertEquals(last,rows.getLast().date());
  }
  @Test void refusesDuplicateMissingTargetAndInvalidOHLC()throws Exception{
    for(String value:new String[]{body(bar(last)+","+bar(last)),body(bar(first)),body(bar(last).replace(",105,",",90,")),body(bar(last).replace("00:00:00","09:15:00"))}){
      var tree=json.readTree(value);
      assertThrows(IllegalArgumentException.class,()->UpstoxFeedService.validatedPriceWindow(tree,first,last));
    }
  }
  @Test void rawDailyWindowAllowsPartialButNotDuplicateDatesOrBadRows()throws Exception{
    var partial=UpstoxFeedService.validatedDailyWindow(json.readTree(body(bar(first))),first,last,false);
    assertEquals(1,partial.size());assertEquals(first,partial.getFirst().date());
    assertTrue(UpstoxFeedService.validatedDailyWindow(json.readTree(body("")),first,last,false).isEmpty());
    var duplicate=json.readTree(body(bar(first)+","+bar(first).replace("00:00:00","09:15:00")));
    assertThrows(IllegalArgumentException.class,()->UpstoxFeedService.validatedDailyWindow(duplicate,first,last,false));
    var malformed=json.readTree(body(bar(first)+","+bar(last).replace(",105,",",90,")));
    assertThrows(IllegalArgumentException.class,()->UpstoxFeedService.validatedDailyWindow(malformed,first,last,false));
  }

  @Test void claimedRawWindowRequiresMatchingAuthorizedOperatorCredential(){
    var db=mock(org.springframework.jdbc.core.JdbcTemplate.class);
    var http=mock(FeedHttp.class);
    var service=new UpstoxFeedService(db,http,null);
    var claim=java.util.UUID.randomUUID();
    service.analyticsToken="test-operator";
    assertEquals("RAW_WINDOW_NOT_AUTHORIZED",assertThrows(IllegalStateException.class,
      ()->service.discoveryClaimedRawWindow("test-operator","NSE_EQ|TEST","NSE",1L,claim,first,last)).getMessage());
    service.marketRights=true;service.marketEntitlement=true;
    assertEquals("RAW_WINDOW_NOT_AUTHORIZED",assertThrows(IllegalStateException.class,
      ()->service.discoveryClaimedRawWindow("different-token","NSE_EQ|TEST","NSE",1L,claim,first,last)).getMessage());
    verifyNoInteractions(db,http);
  }

  @Test void rawArchiveOverlapNeedsRetainedExactEvidence(){
    var price=new java.math.BigDecimal("100");
    var bar=new UpstoxFeedService.PriceBar(java.time.Instant.EPOCH,first,price,price,price,price,10);
    var old=new java.util.HashMap<String,Object>();
    old.put("retained_archive",true);old.put("quality_status","PROVIDER_VALIDATED");
    old.put("adjustment_status","RAW_UNADJUSTED");
    for(String field:java.util.List.of("open","high","low","close"))old.put(field,new java.math.BigDecimal("100.00"));
    old.put("volume",10L);assertTrue(UpstoxFeedService.archiveMatchesRaw(old,bar));
    old.put("volume",11L);assertFalse(UpstoxFeedService.archiveMatchesRaw(old,bar));
    old.put("volume",10L);old.put("retained_archive",false);
    assertFalse(UpstoxFeedService.archiveMatchesRaw(old,bar));
  }

  @Test void requiresVenueSpecificPermissionAndUsageRights(){
    var service=new UpstoxFeedService(null,null,null);
    service.adjustedNse=true;
    assertFalse(service.adjustedDiscoveryEnabled("NSE"));
    service.marketRights=true;service.marketEntitlement=true;
    assertTrue(service.adjustedDiscoveryEnabled("NSE"));
    assertFalse(service.adjustedDiscoveryEnabled("BSE"));
    assertFalse(service.adjustedDiscoveryEnabled("UNKNOWN"));
  }
  @Test void checksRetainedRawEvidenceEvenWithoutChartProjection(){
    var price=new java.math.BigDecimal("100");
    var bar=new UpstoxFeedService.PriceBar(java.time.Instant.EPOCH,first,price,price,price,price,10);
    var row=new java.util.HashMap<String,Object>();
    row.put("session_date",java.sql.Date.valueOf(first));
    for(String field:java.util.List.of("open","high","low","close"))row.put(field,new java.math.BigDecimal("100.00"));
    row.put("volume",10L);
    assertDoesNotThrow(()->UpstoxFeedService.verifyRetainedRawPrices(java.util.List.of(row),java.util.Map.of(first,bar)));
    row.put("volume",11L);
    assertThrows(IllegalStateException.class,()->UpstoxFeedService.verifyRetainedRawPrices(java.util.List.of(row),java.util.Map.of(first,bar)));
    assertDoesNotThrow(()->UpstoxFeedService.verifyRetainedAdjustedCoverage(java.util.List.of(row),java.util.Set.of(first)));
    assertThrows(IllegalStateException.class,()->UpstoxFeedService.verifyRetainedAdjustedCoverage(java.util.List.of(row),java.util.Set.of(last)));
  }
}
