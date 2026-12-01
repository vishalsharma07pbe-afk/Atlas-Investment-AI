package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PortfolioJournalLotsTest {
  private static final LocalDate TODAY=LocalDate.of(2026,11,25);
  private BigDecimal n(String v){return new BigDecimal(v);}
  private Map<String,Object> holding(String quantity,String cost){
    return Map.of("symbol","TEST","asset_type","EQUITY","quantity",n(quantity),"invested",n(cost));
  }
  private Map<String,Object> trade(String type,int days,String quantity,String price){
    return new HashMap<>(Map.of("symbol","TEST","asset_type","EQUITY","transaction_type",type,
      "transaction_date",TODAY.minusDays(days),"quantity",n(quantity),"unit_price",n(price),
      "cash_amount",n(quantity).multiply(n(price))));
  }
  private PortfolioJournalLots.Holding result(Map<String,Object> holding,List<Map<String,Object>> trades){
    return (PortfolioJournalLots.Holding)((List<?>)PortfolioJournalLots.assess(List.of(holding),trades,TODAY).get("holdings")).getFirst();
  }
  @Test void reconstructsPartialFifoWithCalendarAgeAndExactCost(){
    var h=result(holding("5","700"),List.of(trade("BUY",400,"4","100"),trade("BUY",100,"4","150"),trade("SELL",10,"3","200")));
    assertEquals("PROVISIONAL_JOURNAL_RECONCILED",h.status());
    assertEquals(2,h.openLots().size());
    assertEquals(400,h.openLots().getFirst().calendarDaysHeld());
    assertEquals(0,n("1").compareTo(h.openLots().getFirst().quantity()));
    assertEquals(0,n("700").compareTo(h.journalOpenCost()));
  }
  @Test void missingOrMismatchedJournalDoesNotExposeLots(){
    assertEquals("NO_RECORDED_TRADES",result(holding("5","700"),List.of()).status());
    var trades=List.of(trade("BUY",100,"4","150"));
    assertEquals("QUANTITY_MISMATCH",result(holding("5","700"),trades).status());
    var mismatch=result(holding("4","700"),trades);
    assertEquals("COST_BASIS_MISMATCH",mismatch.status());assertTrue(mismatch.openLots().isEmpty());
  }
  @Test void matchesCanonicalEquityIdentityAndWithholdsMixedRepresentations(){
    var known = new HashMap<>(holding("2","200"));
    known.put("isin","INE002A01018");
    var canonical = trade("BUY",20,"2","100");
    canonical.put("symbol","INE002A01018");
    assertEquals("PROVISIONAL_JOURNAL_RECONCILED",result(known,List.of(canonical)).status());
    var legacy = trade("BUY",10,"2","100");
    assertEquals("PROVISIONAL_JOURNAL_RECONCILED",result(known,List.of(legacy)).status());
    var mixed=result(known,List.of(canonical,legacy));
    assertEquals("AMBIGUOUS_JOURNAL_IDENTITY",mixed.status());
    assertTrue(mixed.openLots().isEmpty());
  }
  @Test void equivalentlyPricedReferencedFillsHaveOrderIndependentBasis(){
    var buyA=trade("BUY",30,"2","100.00");buyA.put("source_reference","a");
    var buyB=trade("BUY",30,"4","100");buyB.put("source_reference","b");
    var sellA=trade("SELL",1,"2","90");sellA.put("source_reference","c");
    var sellB=trade("SELL",1,"3","90");sellB.put("source_reference","d");
    var journal=List.of(sellB,buyB,sellA,buyA);
    var first=result(holding("1","100"),journal);
    assertEquals("PROVISIONAL_JOURNAL_RECONCILED",first.status());
    assertEquals(1,first.openLots().size());
    assertEquals(0,first.journalOpenCost().compareTo(result(holding("1","100"),journal.reversed()).journalOpenCost()));
    sellB.put("unit_price",n("91"));sellB.put("cash_amount",n("273"));
    assertEquals("AMBIGUOUS_SAME_DAY_TRADES",result(holding("1","100"),journal).status());
    buyB.remove("source_reference");
    assertEquals("AMBIGUOUS_SAME_DAY_ACQUISITIONS",result(holding("6","600"),List.of(buyA,buyB)).status());
  }
  @Test void crossIdentityDuplicateWithholdsVisibleHoldingAndRealizedDigest(){
    var buy=trade("BUY",30,"1","100");buy.put("source_reference","fill-a");
    var other=trade("BUY",30,"2","100");other.put("source_reference"," fill-a ");other.put("symbol","OTHER");
    var assessed=result(holding("1","100"),List.of(buy,other));
    assertEquals("DUPLICATE_SOURCE_REFERENCE",assessed.status());
    assertTrue(assessed.openLots().isEmpty());
  }
  @Test void rejectsAmbiguousOrInvalidTradeEvidence(){
    assertEquals("AMBIGUOUS_SAME_DAY_TRADES",result(holding("1","100"),List.of(trade("BUY",10,"2","100"),trade("SELL",10,"1","100"))).status());
    assertEquals("SALE_EXCEEDS_RECORDED_ACQUISITIONS",result(holding("1","100"),List.of(trade("SELL",20,"1","100"),trade("BUY",10,"2","100"))).status());
    var a=trade("BUY",20,"1","100");var b=trade("BUY",10,"1","100");
    a.put("source_reference","duplicate");b.put("source_reference","duplicate");
    assertEquals("DUPLICATE_SOURCE_REFERENCE",result(holding("2","200"),List.of(a,b)).status());
    a.put("cash_amount",n("110"));
    assertEquals("INVALID_OR_UNRECONCILED_TRADE",result(holding("1","100"),List.of(a)).status());
  }

  @Test void reportsClosedExactIdentityAndSeparateFiscalYearsWithoutInventingTax(){
    var buy=trade("BUY",400,"4","100");buy.put("symbol","INE002A01018");
    var sell=trade("SELL",10,"4","140");sell.put("symbol","INE002A01018");
    var report=PortfolioJournalLots.assess(List.of(),List.of(buy,sell),TODAY);
    var realized=(Map<?,?>)report.get("realized_journal");
    assertEquals("PROVISIONAL_RECORDED_JOURNAL",realized.get("status"));
    assertEquals(1,realized.get("closed_identities"));
    var periods=(List<?>)realized.get("periods");
    var current=(Map<?,?>)periods.get(1);
    assertEquals(2026,current.get("year"));
    assertEquals(0,n("160.00").compareTo((BigDecimal)current.get("net")));
    assertNull(((Map<?,?>)periods.getFirst()).get("net"));
  }
  @Test void lifetimeIncludesOlderClosedSalesAndCurrentLosses(){
    var buy=trade("BUY",1600,"4","100");buy.put("symbol","INE002A01018");
    var oldSale=trade("SELL",1200,"2","150");oldSale.put("symbol","INE002A01018");
    var recentSale=trade("SELL",10,"2","80");recentSale.put("symbol","INE002A01018");
    var digest=(Map<?,?>)PortfolioJournalLots.assess(List.of(),List.of(buy,oldSale,recentSale),TODAY).get("realized_journal");
    var lifetime=(Map<?,?>)digest.get("lifetime");
    assertEquals(2,lifetime.get("lot_count"));
    assertEquals(0,n("60").compareTo((BigDecimal)lifetime.get("net")));
    assertEquals(0,n("100").compareTo((BigDecimal)lifetime.get("gains")));
    assertEquals(0,n("40").compareTo((BigDecimal)lifetime.get("losses")));
    var periods=(List<?>)digest.get("periods");
    assertTrue(periods.size()>2);
    assertEquals(0,n("100").compareTo((BigDecimal)((Map<?,?>)periods.getFirst()).get("net")));
    assertEquals(0,n("-40").compareTo((BigDecimal)((Map<?,?>)periods.getLast()).get("net")));
  }
  @Test void separatesRecordedDividendsAndFeesAndWithholdsAmbiguousCash(){
    var buy=trade("BUY",400,"4","100");buy.put("symbol","INE002A01018");
    var sell=trade("SELL",10,"4","140");sell.put("symbol","INE002A01018");
    var dividend=new HashMap<String,Object>(Map.of("symbol","INE002A01018","asset_type","EQUITY","transaction_type","DIVIDEND","transaction_date",TODAY.minusDays(20),"cash_amount",n("20")));
    var fee=new HashMap<String,Object>(Map.of("symbol","INE002A01018","asset_type","EQUITY","transaction_type","FEE","transaction_date",TODAY.minusDays(10),"cash_amount",n("5")));
    var digest=(Map<?,?>)PortfolioJournalLots.assess(List.of(),List.of(buy,sell,dividend,fee),TODAY).get("cash_journal");
    assertEquals(0,n("175").compareTo((BigDecimal)digest.get("cash_adjusted_recorded_result")));
    assertEquals(1,digest.get("fee_rows"));assertEquals(1,digest.get("dividend_rows"));
    var dup=new HashMap<>(dividend);
    var partial=(Map<?,?>)PortfolioJournalLots.assess(List.of(),List.of(buy,sell,dividend,dup,fee),TODAY).get("cash_journal");
    assertEquals(2,partial.get("excluded_rows"));assertNull(partial.get("cash_adjusted_recorded_result"));
    assertNull(partial.get("dividends"));
  }
  @Test void withholdsClosedLotsWhenIdentityOrAcquisitionEvidenceIsAmbiguous(){
    var buy=trade("BUY",400,"4","100");buy.put("symbol","INE002A01018");
    var sell=trade("SELL",10,"4","140");sell.put("symbol","INE002A01018");
    var alias=trade("BUY",30,"1","200");
    var result=(Map<?,?>)PortfolioJournalLots.assess(List.of(),List.of(buy,sell,alias),TODAY).get("realized_journal");
    assertEquals(0,result.get("covered_identities"));
    var incomplete=(Map<?,?>)PortfolioJournalLots.assess(List.of(),List.of(sell),TODAY).get("realized_journal");
    assertEquals("NO_RECONCILED_JOURNAL",incomplete.get("status"));
  }
}
