package com.trading.market;
import java.util.*;

/** Phase B1 move rules (docs/ATLAS_COACH_MOVE_RULES.md). Every threshold and every word shown to the owner lives here.
 * Thresholds are "owner-approved default", 11 Dec 2026 (rules section 13). Changing one needs the owner's approval. */
final class FundMoveRules {
  private FundMoveRules(){}
  static final String VERSION="FUND-MOVES-1";
  // --- thresholds (owner-approved default) ---
  /** T3: a review counts as a new concern review only this many days after the last counted one. */
  static final int MIN_REVIEW_GAP_DAYS=75;
  /** T4: the counter restarts if the previous snapshot is MORE than this many days old. */
  static final int COUNTER_STALE_DAYS=220;
  /** T14: counted concern reviews needed before a rung 5 redirect. */
  static final int REDIRECT_REVIEWS=2;
  /** FADING also needs this many counted concern reviews (rules section 2). */
  static final int FADING_REVIEWS=2;
  /** T13: a redirect moves at most this share of the SIP. */
  static final int MAX_REDIRECT_PERCENT=50;
  /** T19: moves shown per review. */
  static final int MAX_MOVES=2;
  /** A sourced event counts for FADING while it is at most this old (owner decision 11 Dec 2026). Same constant as the Watch rule. */
  static final int EVENT_DAYS=FundEvents.WATCH_DAYS;
  static final int MAX_COUNTER=9;
  static final int REVIEW_MONTHS_CONCERN=3,REVIEW_MONTHS_OTHER=6;
  /** Stamp duty on a purchase, percent (existing figure used by PortfolioSipComparison). */
  static final String STAMP_DUTY_PERCENT="0.005";
  /** Q4: all Watch event types except cash-high (exit-load-only is not a Watch type). */
  static final Set<String> FADING_EVENT_TYPES;
  static {
    var s=new TreeSet<>(FundEvents.WATCH_TYPES);s.remove("CASH_HOLDING_HIGH");
    FADING_EVENT_TYPES=Collections.unmodifiableSet(s);
  }

  // --- ladder ---
  static final List<String> RUNG_LABELS=List.of("Keep going","Raise SIP","Lower SIP","Pause SIP","Redirect future SIP","Stage a lump sum","Worth reviewing a move");
  static final String NEEDS_NUMBERS="Needs numbers only you can type in. Not available yet.";
  static final String RUNG7_OFF="tax cannot be estimated for funds yet";
  static final String LADDER_HEAD="Gentlest step first. Today we can only use the highlighted step or the ones before it.";

  // --- tags and cells ---
  static final String FADING_HEADLINE="Worth a closer look";
  static final String FADING_WHY_TAIL=", and the fund has also been behind similar funds across two reviews.";
  static final String NOT_ENOUGH="We do not have enough reliable information to suggest a step for this fund yet.";
  static final String WAIT_SECOND="We would need a second review, at least 75 days after the first, before suggesting a change.";
  static final String NO_SIP="You have no active SIP recorded in this fund, so there is no future money to redirect.";
  static final String SIP_UNCONFIRMED="Your recorded SIP date needs confirming before we suggest anything about it.";
  static final String NO_TARGET="No other fund you hold in the same category is Strong or Steady, so we do not name a fund to redirect to.";
  static final String CAP_NOTE="Also noticed. We will look at this again at your next review.";
  static final String AMOUNT_TOO_SMALL="Half of your SIP is below one rupee, so there is nothing to redirect.";

  static final Map<String,String> EVENT_PHRASE=Map.of(
    "MANAGER_CHANGE","The fund's manager change was reported",
    "BENCHMARK_CHANGE","The fund's benchmark change was reported",
    "RISKOMETER_CHANGE","A change in the fund's Riskometer level was reported",
    "STRATEGY_CHANGE","A change in the fund's strategy was reported",
    "LARGE_OUTFLOWS","Large outflows from the fund were reported",
    "REGULATOR_ORDER","A regulator order about the fund house was reported",
    "FEE_CHANGE","A change in the fund's fees was reported");

  static String redirectHeadline(String from,String to){
    return "Worth thinking about sending part of your monthly SIP from "+from+" to "+to+", a fund you already hold.";
  }
  static String doNothing(String from,String review){
    return "If you change nothing, your SIP keeps going into "+from+" as it does now, and we look again on "+review+".";
  }
  static final String NO_SALE="No units are redeemed, so there is no exit load and no tax.";
  static String stampDuty(String amount,String duty){
    return "Stamp duty on the new purchase is "+STAMP_DUTY_PERCENT+" percent, about Rs "+duty+" on each payment of Rs "+amount+".";
  }
  static final List<String> WOULD_CHANGE=List.of(
    "The fund catching up with similar funds at the next review.",
    "The reported change at the fund house being reversed or turning out to be minor.");
  static final String COMPARISON_SOURCE="Comparison with similar funds, calculated by ATLAS from AMFI NAV history";
  static final String EVENT_SOURCE_PREFIX="Fund event: ";
}
