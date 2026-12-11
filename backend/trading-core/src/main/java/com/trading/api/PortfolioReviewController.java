package com.trading.api;

import java.util.Map;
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
  public PortfolioReviewController(PortfolioReviewService review,PortfolioThesisService thesis){this.review=review;this.thesis=thesis;}
  @GetMapping("/review")
  public Map<String,Object> review(){
    var current=review.current(AuthSecurity.currentUser());
    return "ANNUAL_DIRECTION_V1".equals(current.get("thesis_monitor_version"))?current:thesis.enrich(current);
  }
  @GetMapping("/held-stock-research")
  public ResponseEntity<Map<String,Object>> heldStockResearch(){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(review.heldStocks(AuthSecurity.currentUser()));
  }
}
