package com.trading.market;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.TreeMap;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class PortfolioSipComparisonTest {
  private static final LocalDate NEXT=LocalDate.of(2026,12,31),TODAY=LocalDate.of(2026,12,18);
  private static final BigDecimal PAYMENT=new BigDecimal("10000");

  private TreeMap<LocalDate,PortfolioSipComparison.Mark> marks(){
    var marks=new TreeMap<LocalDate,PortfolioSipComparison.Mark>();
    var constant=new PortfolioSipComparison.Mark(new BigDecimal("10"),new BigDecimal("20"));
    for(int i=12;i>0;i--)marks.put(YearMonth.from(NEXT).minusMonths(i).atEndOfMonth(),constant);
    marks.put(TODAY.minusDays(1),new PortfolioSipComparison.Mark(new BigDecimal("11"),new BigDecimal("19")));
    return marks;
  }

  @Test void sameDatesAndCashDeductOnlyTheModeledPurchaseDuty(){
    var result=PortfolioSipComparison.replay(PAYMENT,NEXT,TODAY,marks());
    assertThat(result.firstPurchase()).isEqualTo("2025-12-31");
    assertThat(result.lastValuation()).isEqualTo("2026-12-17");
    assertThat(result.continuingValue()).isEqualByComparingTo("131993.40");
    assertThat(result.redirectingValue()).isEqualByComparingTo("113994.30");
    assertThat(result.cashValue()).isEqualByComparingTo("120000.00");
    assertThat(result.modeledPurchaseDuty()).isEqualByComparingTo("6.00");
  }

  @Test void missingMarkAndStaleLastValueWithholdTheReplay(){
    var withMissing=marks();
    withMissing.remove(LocalDate.of(2026,2,28));
    assertThat(PortfolioSipComparison.replay(PAYMENT,NEXT,TODAY,withMissing)).isNull();
    var stale=marks();
    stale.remove(TODAY.minusDays(1));
    assertThat(PortfolioSipComparison.replay(PAYMENT,NEXT,TODAY,stale)).isNull();
  }
}
