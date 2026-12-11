package com.trading.market;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
public class PortfolioReviewScheduler {
  private final PortfolioReviewService review;
  private final PortfolioRiskNotifications notifications;
  private final HeldStockDecisionService heldDecisions;
  private final HeldStockAutomationService automation;
  private final HeldStockOutcomeService outcomes;
  @Value("${ATLAS_PORTFOLIO_REVIEW_ENABLED:false}") boolean enabled;
  public PortfolioReviewScheduler(PortfolioReviewService review,PortfolioRiskNotifications notifications,HeldStockDecisionService heldDecisions,
      HeldStockAutomationService automation,HeldStockOutcomeService outcomes){
    this.review=review;this.notifications=notifications;this.heldDecisions=heldDecisions;this.automation=automation;this.outcomes=outcomes;
  }
  @Scheduled(initialDelayString="${atlas.portfolio.review.initial-ms:45000}",
             fixedDelayString="${atlas.portfolio.review.poll-ms:60000}")
  public void scheduled(){if(enabled){review.refreshDue();notifications.evaluate();heldDecisions.refreshDue();isolated(automation::runDue);isolated(outcomes::computeDue);}}
  /** One failing lane never stops the others; held-stock automation records its own failures and backs off. */
  private static void isolated(java.util.function.IntSupplier lane){try{lane.getAsInt();}catch(RuntimeException ignored){}}
}
