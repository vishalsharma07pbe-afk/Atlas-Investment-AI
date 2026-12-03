package com.trading.api;

import com.trading.market.BrokerExecutionSyncService;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/v1/broker/upstox/equity-execution-sync")
public class BrokerExecutionSyncController {
  private final BrokerExecutionSyncService sync;

  public BrokerExecutionSyncController(BrokerExecutionSyncService sync) { this.sync = sync; }

  public record Preference(Boolean enabled) {}

  @GetMapping public Map<String,Object> status() {
    return sync.status(AuthSecurity.currentUser());
  }

  @PutMapping public Map<String,Object> preference(@RequestBody Preference input) {
    if (input == null || input.enabled() == null)
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Explicit execution verification preference required");
    return sync.preference(AuthSecurity.currentUser(),input.enabled());
  }
}
