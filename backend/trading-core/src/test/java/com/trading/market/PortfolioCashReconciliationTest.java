package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class PortfolioCashReconciliationTest {
  private static final LocalDate TODAY = LocalDate.of(2026,11,30);
  private final CapitalMandate mandate = new CapitalMandate("Planning", "HIGH", 60, 10000, 2000,
      25, 75, Set.of("EQUITY"), Set.of(), TODAY.minusDays(3), TODAY.plusDays(7), true);

  private Map<String,Object> row(int age, String type, String asset, String amount, String ref) {
    return Map.of("transaction_date",TODAY.minusDays(age),"transaction_type",type,"asset_type",asset,
        "cash_amount",new BigDecimal(amount),"source_code","MANUAL","source_reference",ref,"symbol","TEST");
  }

  @Test void usesOnlyConfirmedCashAndDoesNotExpandTheMandate() {
    var spend = row(1,"BUY","EQUITY","2800.10","buy1");
    var fee = row(0,"FEE","CASH","100.20","fee1");
    var result = PortfolioCashReconciliation.assess(mandate,List.of(spend,fee),TODAY);
    assertTrue(result.usable());
    assertEquals(7099, result.availableCash());
    assertEquals(new BigDecimal("-2900.30"),result.journalMovement());
    var deposit = row(0,"DEPOSIT","CASH","5000","deposit1");
    assertEquals(10000, PortfolioCashReconciliation.assess(mandate,List.of(deposit),TODAY).availableCash());
    assertEquals(7099, PortfolioCashReconciliation.assess(mandate,List.of(spend,fee,deposit),TODAY).availableCash());
    var oversized = row(1,"BUY","EQUITY","12000","buy2");
    var unverified = row(2,"SELL","EQUITY","7000","sell1");
    assertEquals("CASH_CREDIT_SETTLEMENT_UNVERIFIED",
        PortfolioCashReconciliation.assess(mandate,List.of(oversized,unverified),TODAY).status());
  }

  @Test void withholdsOnDuplicateInvalidAndNegativeJournalPaths() {
    var debit = row(2,"WITHDRAWAL","CASH","11000","withdraw1");
    var laterCredit = row(1,"DEPOSIT","CASH","11000","deposit1");
    assertEquals("CASH_JOURNAL_NEGATIVE",PortfolioCashReconciliation.assess(mandate,List.of(debit,laterCredit),TODAY).status());
    assertEquals("CASH_JOURNAL_AMBIGUOUS",PortfolioCashReconciliation.assess(mandate,List.of(laterCredit,laterCredit),TODAY).status());
    assertEquals("CASH_JOURNAL_INVALID",PortfolioCashReconciliation.assess(mandate,List.of(row(0,"BUY","CASH","100","bad")),TODAY).status());
  }
}
