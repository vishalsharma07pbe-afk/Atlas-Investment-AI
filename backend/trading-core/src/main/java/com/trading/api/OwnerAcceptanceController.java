package com.trading.api;

import com.trading.market.OwnerAcceptanceService;
import java.util.Map;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** Runs only when the signed-in owner explicitly requests a read-only check. */
@RestController
@RequestMapping("/api/v1/portfolio/acceptance")
public class OwnerAcceptanceController {
  private final OwnerAcceptanceService acceptance;
  public OwnerAcceptanceController(OwnerAcceptanceService acceptance){this.acceptance=acceptance;}

  @PostMapping
  public ResponseEntity<Map<String,Object>> run(){
    return ResponseEntity.ok().cacheControl(CacheControl.noStore())
        .body(acceptance.run(AuthSecurity.currentUser()));
  }
}
