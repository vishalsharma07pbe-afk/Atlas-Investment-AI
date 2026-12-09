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

  @Test void requiresVenueSpecificPermissionAndUsageRights(){
    var service=new UpstoxFeedService(null,null,null);
    service.adjustedNse=true;
    assertFalse(service.adjustedDiscoveryEnabled("NSE"));
    service.marketRights=true;service.marketEntitlement=true;
    assertTrue(service.adjustedDiscoveryEnabled("NSE"));
    assertFalse(service.adjustedDiscoveryEnabled("BSE"));
    assertFalse(service.adjustedDiscoveryEnabled("UNKNOWN"));
  }
}
