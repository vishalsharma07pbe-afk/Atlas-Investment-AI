package com.trading.api;

import com.trading.market.HeldStockAutomationService;
import com.trading.market.HeldStockOutcomeService;
import java.util.Map;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Owner-local reads and acknowledgements for held-stock automation. Every call is scoped to the signed-in owner. */
@RestController
@RequestMapping("/api/v1/portfolio/held-stock-automation")
public class HeldStockAutomationController {
  private final HeldStockAutomationService automation;
  private final HeldStockOutcomeService outcomes;
  public HeldStockAutomationController(HeldStockAutomationService automation,HeldStockOutcomeService outcomes){
    this.automation=automation;this.outcomes=outcomes;
  }
  @GetMapping
  public ResponseEntity<Map<String,Object>> overview(){
    return noStore(automation.overview(AuthSecurity.currentUser()));
  }
  @PostMapping("/events/{id}/acknowledge")
  public ResponseEntity<Map<String,Object>> acknowledge(@PathVariable long id){
    if(!automation.acknowledge(AuthSecurity.currentUser(),id))throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Event unavailable.");
    return noStore(Map.of("status","ACKNOWLEDGED"));
  }
  public record Preferences(boolean immediateEnabled,boolean dailyBriefingEnabled,boolean weeklySummaryEnabled) {}
  @PutMapping("/preferences")
  public ResponseEntity<Map<String,Object>> preferences(@RequestBody Preferences p){
    return noStore(automation.setPreferences(AuthSecurity.currentUser(),p.immediateEnabled(),p.dailyBriefingEnabled(),p.weeklySummaryEnabled()));
  }
  @GetMapping("/outcomes")
  public ResponseEntity<Map<String,Object>> outcomes(){
    return noStore(outcomes.summary(AuthSecurity.currentUser()));
  }
  private static ResponseEntity<Map<String,Object>> noStore(Map<String,Object> body){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(body);
  }
}
