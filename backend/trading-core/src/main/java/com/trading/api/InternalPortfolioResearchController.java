package com.trading.api;

import java.util.*;
import com.trading.market.PortfolioEquityIdentity;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;

/** Local service selection only. Never returns holding IDs, balances, owner IDs or costs. */
@RestController
@RequestMapping("/api/v1/internal/feed")
public class InternalPortfolioResearchController {
 private final JdbcTemplate jdbc;
 private final InternalFeedController authorization;
 public InternalPortfolioResearchController(JdbcTemplate jdbc,InternalFeedController authorization){
  this.jdbc=jdbc;this.authorization=authorization;
 }
 @GetMapping("/portfolio-research-identities")
 public List<Map<String,Object>> identities(HttpServletRequest request){
  authorization.requireServiceToken(request.getHeader("X-Atlas-Service-Token"));
  // Resolve held symbols with the same ambiguity rule as Portfolio Doctor.
  return jdbc.queryForList("""
    SELECT DISTINCT i.id,i.isin,i.exchange,i.symbol
    FROM (SELECT DISTINCT upper(symbol) AS symbol FROM personal_holdings
          WHERE asset_type='EQUITY' AND quantity>0) p
    """+PortfolioEquityIdentity.JOIN+"WHERE i.id IS NOT NULL ORDER BY i.isin,i.exchange,i.id");
 }
}
