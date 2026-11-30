package com.trading.api;

import java.util.Map;
import java.util.List;
import java.util.UUID;
import com.trading.market.CapitalMandate;
import com.trading.market.OwnerCapitalService;
import com.trading.market.OwnerResearchActions;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/portfolio/capital-plan")
public class OwnerCapitalController {
  private final OwnerCapitalService service;
  private final OwnerResearchActions actions;
  public OwnerCapitalController(OwnerCapitalService service,OwnerResearchActions actions){this.service=service;this.actions=actions;}
  public record Save(long revision,CapitalMandate mandate){}
  public record JournalLink(UUID transactionId){}
  @GetMapping public Map<String,Object> current(){return service.current(AuthSecurity.currentUser());}
  @PutMapping public Map<String,Object> save(@RequestBody Save input){
    var owner=AuthSecurity.currentUser();
    service.save(owner,input.revision(),input.mandate());
    return service.current(owner);
  }
  @DeleteMapping public Map<String,Object> revoke(@RequestParam long revision){
    var owner=AuthSecurity.currentUser();service.revoke(owner,revision);return service.current(owner);
  }

  @PutMapping("/{planId}/actions/{identity}")
  public Map<String,Object> acknowledge(@PathVariable long planId,@PathVariable String identity){
    var owner=AuthSecurity.currentUser();service.acknowledge(owner,planId,identity);return service.current(owner);
  }

  @GetMapping("/{planId}/actions/{identity}/journal")
  public List<Map<String,Object>> journalOptions(@PathVariable long planId,@PathVariable String identity){
    return actions.journalOptions(AuthSecurity.currentUser(),planId,identity);
  }

  @PutMapping("/{planId}/actions/{identity}/journal")
  public Map<String,Object> linkJournal(@PathVariable long planId,@PathVariable String identity,@RequestBody JournalLink link){
    var owner=AuthSecurity.currentUser();actions.linkJournal(owner,planId,identity,link.transactionId());return service.current(owner);
  }
}
