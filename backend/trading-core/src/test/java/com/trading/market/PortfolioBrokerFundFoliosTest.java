package com.trading.market;

import java.sql.Date;
import java.time.LocalDate;
import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.assertThat;

class PortfolioBrokerFundFoliosTest {
  private static final LocalDate TODAY=LocalDate.of(2026,12,2);
  private static final String GROWTH="INF209KB1A12",REINVEST="INF209KB1B11";

  @Test void onlyFreshExactGrowthPlanIdentityCanReconcileFolioCost() {
    var row=new HashMap<String,Object>(Map.of("isin_growth",GROWTH,"isin_reinvestment",REINVEST,
        "amfi_plan","DIRECT","amfi_option","GROWTH","amfi_metadata_date",Date.valueOf(TODAY.minusDays(1))));
    assertThat(PortfolioBrokerFundFolios.exactGrowthScheme(row,GROWTH,TODAY)).isTrue();
    assertThat(PortfolioBrokerFundFolios.exactGrowthScheme(row,REINVEST,TODAY)).isFalse();
    row.put("amfi_option","DIVIDEND");
    assertThat(PortfolioBrokerFundFolios.exactGrowthScheme(row,GROWTH,TODAY)).isFalse();
    row.put("amfi_option","GROWTH");
    row.put("amfi_plan",null);
    assertThat(PortfolioBrokerFundFolios.exactGrowthScheme(row,GROWTH,TODAY)).isFalse();
    row.put("amfi_plan","REGULAR");
    assertThat(PortfolioBrokerFundFolios.exactGrowthScheme(row,GROWTH,TODAY)).isTrue();
    row.put("amfi_metadata_date",Date.valueOf(TODAY.minusDays(32)));
    assertThat(PortfolioBrokerFundFolios.exactGrowthScheme(row,GROWTH,TODAY)).isFalse();
  }
}
