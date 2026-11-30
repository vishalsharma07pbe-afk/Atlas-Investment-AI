package com.trading.market;

import java.time.LocalDate;
import java.util.Set;

/** Owner-declared, time-limited authority for local research only. Amounts are whole INR. */
public record CapitalMandate(String goal, String risk, int horizonMonths, long cash, long reserve,
    int maxPositionPercent, int maxStopRiskBps, Set<String> assets, Set<String> exclusions,
    LocalDate cashDate, LocalDate validThrough, boolean consent) {
  public boolean valid(LocalDate today) {
    return consent && goal != null && !goal.isBlank() && goal.length() <= 120 &&
        risk != null && Set.of("LOW","MODERATE","HIGH").contains(risk) &&
        horizonMonths >= 1 && horizonMonths <= 600 && cash >= 0 && cash <= 100000000 &&
        reserve >= 0 && reserve <= cash && maxPositionPercent >= 1 && maxPositionPercent <= 100 &&
        maxStopRiskBps >= 0 && maxStopRiskBps <= 10000 &&
        assets != null && !assets.isEmpty() && assets.stream().allMatch(asset -> "EQUITY".equals(asset) || "MUTUAL_FUND".equals(asset)) &&
        exclusions != null && exclusions.size() <= 200 && exclusions.stream().allMatch(
            x -> x != null && x.matches("(S:INE[A-Z0-9]{9}|F:[1-9][0-9]{5,8})")) &&
        cashDate != null && !cashDate.isAfter(today) && !cashDate.isBefore(today.minusDays(7)) &&
        validThrough != null && !validThrough.isBefore(today) && !validThrough.isAfter(today.plusYears(1));
  }
}
