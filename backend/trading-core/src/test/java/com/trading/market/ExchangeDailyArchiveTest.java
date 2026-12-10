package com.trading.market;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.zip.*;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ExchangeDailyArchiveTest {
 private static final LocalDate DAY=LocalDate.of(2026,12,8);
 private static final String HEADER="TradDt,BizDt,Sgmt,Src,FinInstrmTp,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol\n";
 private static String row(String venue,String series){
  return DAY+","+DAY+",CM,"+venue+",STK,INE002A01018,RELIANCE,"+series+",1200,1250,1190,1230,500\n";
 }
 private static byte[] zip(String text)throws IOException{
  var output=new ByteArrayOutputStream();
  try(var zip=new ZipOutputStream(output)){
   zip.putNextEntry(new ZipEntry(ExchangeDailyArchive.filename("NSE",DAY).replace(".zip","")));
   zip.write(text.getBytes(StandardCharsets.UTF_8));zip.closeEntry();
  }
  return output.toByteArray();
 }
 @Test void readsExactVenueAndRawCandle()throws Exception{
  var nse=ExchangeDailyArchive.parse("NSE",DAY,zip(HEADER+row("NSE","EQ")));
  var bse=ExchangeDailyArchive.parse("BSE",DAY,(HEADER+row("BSE","A")).getBytes(StandardCharsets.UTF_8));
  assertEquals("INE002A01018",nse.getFirst().isin());assertEquals(500,nse.getFirst().volume());
  assertEquals(nse,bse);
  assertEquals("https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261208_F_0000.csv.zip",ExchangeDailyArchive.url("NSE",DAY));
  assertEquals("https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20261208_F_0000.CSV",ExchangeDailyArchive.url("BSE",DAY));
 }
 @Test void rejectsWrongVenueDateIdentityDuplicateAndInvalidPrices()throws Exception{
  String valid=HEADER+row("NSE","EQ");
  for(String invalid:new String[]{HEADER+row("BSE","EQ"),valid.replace("2026-12-08","2026-12-07"),
    valid.replace("INE002A01018","INE002A01019"),valid+row("NSE","EQ"),
    valid.replace("1250","1100"),valid.replace("500","-1"),valid.replace("500","0")}){
   assertThrows(IllegalArgumentException.class,()->ExchangeDailyArchive.parse("NSE",DAY,zip(invalid)));
  }
  assertThrows(IllegalArgumentException.class,()->ExchangeDailyArchive.parse("BSE",DAY,"<html>403</html>".getBytes(StandardCharsets.UTF_8)));
 }
 @Test void onlyExplicitUnexpiredPerVenuePermissionAllowsRequests(){
  Instant now=Instant.parse("2026-12-09T00:00:00Z");
  assertFalse(ExchangeDailyArchive.authorized(false,"2027-01-01T00:00:00Z",now));
  assertFalse(ExchangeDailyArchive.authorized(true,"",now));
  assertFalse(ExchangeDailyArchive.authorized(true,"2026-12-09T00:00:00Z",now));
  assertFalse(ExchangeDailyArchive.authorized(true,"2027-01-01",now));
  assertTrue(ExchangeDailyArchive.authorized(true,"2027-01-01T00:00:00Z",now));
  var db=mock(JdbcTemplate.class);var tx=mock(TransactionTemplate.class);
  var scheduler=new ExchangeArchiveHistoryScheduler(db,tx);
  scheduler.nse=true;scheduler.nseUntil="invalid";scheduler.scheduled();
  verifyNoInteractions(db,tx);
  scheduler.nseUntil="2027-01-01T00:00:00Z";
  assertTrue(scheduler.authorized("NSE",now));assertFalse(scheduler.authorized("BSE",now));
 }
 @Test void duplicateRegistryIdentityDoesNotBlockUnrelatedMarketArchiveRows(){
  java.util.Map<String,Object> first=java.util.Map.of("isin","INE002A01018","id",1L);
  java.util.Map<String,Object> duplicate=java.util.Map.of("isin","INE002A01018","id",2L);
  java.util.Map<String,Object> unique=java.util.Map.of("isin","INE009A01021","id",3L);
  var result=ExchangeArchiveHistoryScheduler.unambiguousRegistry(java.util.List.of(first,duplicate,unique,first));
  assertEquals(java.util.Map.of("INE009A01021",unique),result);
  assertTrue(ExchangeArchiveHistoryScheduler.unambiguousRegistry(java.util.List.of(first,duplicate)).isEmpty());
 }
 @Test void csvQuotedValuesDoNotChangeColumnAlignment(){
  assertEquals(java.util.List.of("a","b,c","d\"e",""),ExchangeDailyArchive.fields("a,\"b,c\",\"d\"\"e\","));
  assertThrows(IllegalArgumentException.class,()->ExchangeDailyArchive.fields("a,\"broken"));
 }
 @Test void conflictingExistingRawProjectionBlocksArchiveAcceptance(){
  var db=mock(JdbcTemplate.class);
  long source=12L;
  when(db.queryForObject(contains("IS DISTINCT FROM"),eq(Boolean.class),eq(source),eq(DAY),eq(source),eq(DAY))).thenReturn(true,false);
  assertEquals("ARCHIVE_RAW_OVERLAP_CONFLICT",
    assertThrows(ExchangeArchiveHistoryScheduler.RawOverlapConflict.class,
      ()->ExchangeArchiveHistoryScheduler.verifyRawOverlap(db,source,DAY)).getMessage());
  assertDoesNotThrow(()->ExchangeArchiveHistoryScheduler.verifyRawOverlap(db,source,DAY));
  verify(db,times(2)).queryForObject(contains("IS DISTINCT FROM"),eq(Boolean.class),eq(source),eq(DAY),eq(source),eq(DAY));
 }
 @Test void archiveReplayCannotReplacePreviouslyAcceptedArtifact(){
  assertDoesNotThrow(()->ExchangeArchiveHistoryScheduler.verifyArtifactRevision(null,"first"));
  assertDoesNotThrow(()->ExchangeArchiveHistoryScheduler.verifyArtifactRevision("first","first"));
  assertThrows(ExchangeArchiveHistoryScheduler.ArchiveRevisionConflict.class,
    ()->ExchangeArchiveHistoryScheduler.verifyArtifactRevision("first","different"));
 }
 @Test void registryFingerprintUsesStableIdentityFieldsNotQuoteTimestamps(){
  var db=mock(JdbcTemplate.class);
  when(db.queryForObject(contains("jsonb_build_array"),eq(String.class),eq("NSE"))).thenReturn("a".repeat(32));
  assertEquals("a".repeat(32),ExchangeArchiveHistoryScheduler.registryFingerprint(db,"NSE"));
  verify(db).queryForObject(contains("i.listed_on,i.delisted_on"),eq(String.class),eq("NSE"));
 }
}
