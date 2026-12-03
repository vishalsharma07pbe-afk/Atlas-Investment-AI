package com.trading.api;
import com.fasterxml.jackson.databind.JsonNode;
import com.trading.market.*;
import java.time.*;
import java.util.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.ResponseEntity;
@RestController @RequestMapping("/api/v1")
public class LiveFeedController {
 private final UpstoxFeedService stocks;private final AmfiFeedService funds;
 private final PortfolioBrokerExecutions executions;
 private final PortfolioBrokerFundFolios folios;
 public LiveFeedController(UpstoxFeedService stocks,AmfiFeedService funds,PortfolioBrokerExecutions executions,
                           PortfolioBrokerFundFolios folios){
  this.stocks=stocks;this.funds=funds;this.executions=executions;this.folios=folios;
 }
 @ExceptionHandler(FeedHttp.ProviderHttpException.class)
 public ResponseEntity<Map<String,String>> providerFailure(FeedHttp.ProviderHttpException ex){
  // Broker authorization is not the ATLAS login session. Do not return 401
  // to the browser or disclose a provider error body.
  return ResponseEntity.status(502).body(Map.of("code",ex.reason(),"message","Provider request unavailable"));
 }
 @GetMapping("/instruments/search") public List<Map<String,Object>> stockSearch(@RequestParam String q){AuthSecurity.currentUser();return stocks.search(q);}
 @GetMapping("/instruments/quote") public JsonNode quote(@RequestParam String instrumentKey)throws Exception{return stocks.quote(AuthSecurity.currentUser(),instrumentKey);}
 @PostMapping("/instruments/candles/sync") public Map<String,Object> candles(@RequestParam String instrumentKey,@RequestParam LocalDate from,@RequestParam LocalDate to)throws Exception{return Map.of("written",stocks.dailyCandles(AuthSecurity.currentUser(),instrumentKey,from,to));}
 @PostMapping("/instruments/candles/intraday/sync")
 public Map<String,Object> intraday(@RequestParam String instrumentKey,@RequestParam String timeframe,@RequestParam LocalDate from,@RequestParam LocalDate to)throws Exception{return Map.of("written",stocks.intradayCandles(AuthSecurity.currentUser(),instrumentKey,timeframe,from,to));}
 @PostMapping("/portfolio/sync/upstox")
 public Map<String,Object> holdings()throws Exception{return Map.of("synced",stocks.syncHoldings(AuthSecurity.currentUser()));}
 @PostMapping("/portfolio/reconcile/upstox/equity-fills")
 public Map<String,Object> equityFills(@RequestParam LocalDate day)throws Exception{
  return stocks.compareHistoricalFills(AuthSecurity.currentUser(),day);
 }
 @PostMapping("/portfolio/reconcile/upstox/equity-executions")
 public Map<String,Object> equityExecutions(@RequestParam LocalDate day)throws Exception{
  return executions.importDay(AuthSecurity.currentUser(),day);
 }
 @PostMapping("/portfolio/reconcile/upstox/equity-charges")
 public Map<String,Object> equityCharges(@RequestParam LocalDate day)throws Exception{
  return stocks.reportEquityCharges(AuthSecurity.currentUser(),day);
 }
 @PostMapping("/portfolio/reconcile/upstox/equity-realised")
 public Map<String,Object> realisedEquity(@RequestParam LocalDate day)throws Exception{
  return executions.compareRealisedDay(AuthSecurity.currentUser(),day);
 }
 @PostMapping("/portfolio/reconcile/upstox/broker-cash")
 public Map<String,Object> cashEvidence()throws Exception{return stocks.reportBrokerCash(AuthSecurity.currentUser());}
 @PostMapping("/portfolio/reconcile/upstox/fund-folios")
 public Map<String,Object> fundFolios()throws Exception{return folios.reconcile(AuthSecurity.currentUser());}
 @GetMapping("/mutual-funds/search") public List<Map<String,Object>> fundSearch(@RequestParam String q){AuthSecurity.currentUser();return funds.search(q);}
 @GetMapping("/mutual-funds/{schemeCode}/performance") public Map<String,Object> performance(@PathVariable long schemeCode){AuthSecurity.currentUser();return funds.performance(schemeCode);}
 @PostMapping("/mutual-funds/{schemeCode}/history/sync") public Map<String,Object> history(@PathVariable long schemeCode)throws Exception{AuthSecurity.currentUser();return Map.of("written",funds.history(schemeCode));}
}
