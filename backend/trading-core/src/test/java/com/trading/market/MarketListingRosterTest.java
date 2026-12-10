package com.trading.market;

import java.time.OffsetDateTime;
import java.time.LocalDate;
import java.util.List;
import java.sql.Statement;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.jdbc.core.JdbcTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class MarketListingRosterTest {
  @Test void capturesExactRosterOnlyWithRightsAndSkipsDuplicateCapture() throws Exception {
    JdbcTemplate jdbc=mock(JdbcTemplate.class);
    UpstoxFeedService service=new UpstoxFeedService(jdbc,null,null);
    var observed=OffsetDateTime.parse("2026-12-09T01:00:00Z");
    List<Object[]> rows=List.of(new Object[]{"NSE_EQ|INE002A01018","INE002A01018","TEST","EQ","NORMAL",true},
      new Object[]{"NSE_EQ|INE009A01021","INE009A01021","OTHER","EQ","UNKNOWN",false});
    service.captureMasterRoster("NSE",new byte[]{1},observed,rows);
    verifyNoInteractions(jdbc);
    service.marketRights=true;service.marketEntitlement=true;
    when(jdbc.update(contains("INSERT INTO market_listing_master_receipts"),any(Object[].class))).thenReturn(1,0);
    when(jdbc.batchUpdate(contains("INSERT INTO market_listing_master_observations"),anyList())).thenReturn(new int[]{1,Statement.SUCCESS_NO_INFO});
    service.captureMasterRoster("NSE",new byte[]{1},observed,rows);
    service.captureMasterRoster("NSE",new byte[]{1},observed,rows);
    verify(jdbc,times(1)).batchUpdate(contains("INSERT INTO market_listing_master_observations"),anyList());
  }
  @Test void rejectsInvalidOrEmptyRoster() {
    UpstoxFeedService service=new UpstoxFeedService(mock(JdbcTemplate.class),null,null);
    service.marketRights=true;service.marketEntitlement=true;
    assertThrows(IllegalArgumentException.class,()->service.captureMasterRoster("NSE",new byte[]{1},OffsetDateTime.now(),List.of()));
  }
}
