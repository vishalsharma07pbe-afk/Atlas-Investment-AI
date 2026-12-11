package com.trading.api;

import java.util.Map;
import java.math.BigDecimal;
import com.trading.market.HeldStockDecisionService;
import com.trading.market.PortfolioReviewService;
import com.trading.market.PortfolioThesisService;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/portfolio")
public class PortfolioReviewController {
  private final PortfolioReviewService review;
  private final PortfolioThesisService thesis;
  private final HeldStockDecisionService heldDecisions;
  public PortfolioReviewController(PortfolioReviewService review,PortfolioThesisService thesis,HeldStockDecisionService heldDecisions){
    this.review=review;this.thesis=thesis;this.heldDecisions=heldDecisions;
  }
  @GetMapping("/review")
  public Map<String,Object> review(){
    var current=review.current(AuthSecurity.currentUser());
    return "ANNUAL_DIRECTION_V1".equals(current.get("thesis_monitor_version"))?current:thesis.enrich(current);
  }
  @GetMapping("/held-stock-research")
  public ResponseEntity<Map<String,Object>> heldStockResearch(){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(review.heldStocks(AuthSecurity.currentUser()));
  }
  @GetMapping("/held-stock-decisions")
  public ResponseEntity<Map<String,Object>> heldStockDecisions(){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(heldDecisions.current(AuthSecurity.currentUser()));
  }
  @GetMapping("/held-stock-decisions/{revision}")
  public ResponseEntity<Map<String,Object>> previousHeldStockDecisions(@PathVariable long revision){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(heldDecisions.previous(AuthSecurity.currentUser(),revision));
  }
  public record HypotheticalAddition(long holdingId,long wholeShares,BigDecimal entryPriceInr,BigDecimal adversePriceInr) {}
  @PostMapping("/held-stock-decisions/averaging")
  public ResponseEntity<Map<String,Object>> hypotheticalAddition(@RequestBody HypotheticalAddition input){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(heldDecisions.hypothetical(AuthSecurity.currentUser(),
      input.holdingId(),input.wholeShares(),input.entryPriceInr(),input.adversePriceInr()));
  }
}
