package com.trading.market;
import java.time.LocalDate;
import java.util.UUID;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
class GrowwHistoryRecoveryTest {
 @Test void disabledIsInert(){
  var db=mock(JdbcTemplate.class);var tx=mock(TransactionTemplate.class);var calendar=mock(MarketCalendarService.class);
  var service=new GrowwHistoryRecovery(db,tx,calendar);
  service.scheduled();verifyNoInteractions(db,tx,calendar);
 }
 @Test void exactIdentityAndDecimalValidation()throws Exception{
  var w=new GrowwHistoryRecovery.Work(1,"NSE","INE002A01018","RELIANCE",LocalDate.of(2025,12,1),LocalDate.of(2025,12,2),UUID.randomUUID());
  var json=new ObjectMapper();
  var body=json.readTree("""
   {"status":"REVIEWED_PROVIDER_RAW_CANDIDATES","instrument_id":1,"exchange":"NSE","isin":"INE002A01018","symbol":"RELIANCE","basis_review_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","qualified":false,"rows":[{"date":"2025-12-01","open":100,"high":102,"low":99,"close":101,"volume":120}]}
   """);
  assertEquals(1,GrowwHistoryRecovery.parse(body,w).bars().size());
  ((com.fasterxml.jackson.databind.node.ObjectNode)body).put("isin","INE009A01021");
  assertThrows(IllegalArgumentException.class,()->GrowwHistoryRecovery.parse(body,w));
 }
}
