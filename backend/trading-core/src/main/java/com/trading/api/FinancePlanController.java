package com.trading.api;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.*;
import java.util.concurrent.Semaphore;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Opt-in isolated model planner. No ledger, portfolio, identity, arbitrary
 * private prompt or external provider fallback. Only read-only route enums. */
@RestController
@RequestMapping("/api/v1/finance/plan")
public class FinancePlanController {
  private static final Set<String> WORDS=Set.of("a about across afford after all also am amount analyze and are as at average balance before bills breakdown budget budgets can capital card cards cash check compare contribution contributions could credit current debt debts did do does each emergency essential expense expenses financial finances fixed for fund funds future get give goal goals had have health help how i in income invest investing investment investments is it last latest loan loans long me month monthly months money much my need net next now of on or other out overview paid payments plan planning portfolio protection received rent reserve review risk salary save saving savings short should show sip sips spend spending spent stock stocks tax taxes tell than the then this time to total upcoming want was wealth were what when where which will with would year years you your food groceries home travel shopping education transport fitness entertainment subscriptions insurance fees gifts donations personal care family support professional pets utilities".split(" "));
  private static final Set<String> TOOLS=Set.of("spending","income","wealth","goals","upcoming","reserve","review","budget","saving","debt","calendar","investment");
  private static final Set<String> CATEGORIES=Set.of("Food","Groceries","Home","Travel","Shopping","Health","Education","Bills","Other","Transport","Fitness","Entertainment","Subscriptions","Insurance","Financial fees","Taxes","Gifts","Donations","Personal care","Family support","Professional","Pets","Utilities");
  private final boolean enabled;
  private final String token;
  private final ObjectMapper json;
  private final Semaphore slot=new Semaphore(1,true);
  private final HttpClient http=HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).followRedirects(HttpClient.Redirect.NEVER).build();
  public FinancePlanController(ObjectMapper json,@Value("${ATLAS_FINANCE_MODEL_ENABLED:false}") boolean enabled,
      @Value("${ATLAS_FINANCE_ROUTER_TOKEN:}") String token){
    this.json=json;this.enabled=enabled;this.token=token;
    if(enabled&&!token.matches("[A-Za-z0-9_-]{43,128}"))throw new IllegalStateException("Finance planner token required");
  }
  @GetMapping public ResponseEntity<Map<String,Object>> status(){
    AuthSecurity.currentUser();return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("enabled",enabled));
  }
  private static boolean validWords(String value){
    return value!=null&&!value.isBlank()&&value.length()<=180&&Arrays.stream(value.split(" ",-1)).allMatch(WORDS::contains);
  }
  static boolean validRoute(JsonNode r,String month){
    return r.isObject()&&r.size()==3&&r.path("tool").isTextual()&&TOOLS.contains(r.path("tool").asText())&&
      r.path("month").isTextual()&&r.path("month").asText().matches("20\\d\\d-(0[1-9]|1[0-2])")&&r.path("month").asText().compareTo(month)<=0&&
      r.has("category")&&(r.path("category").isNull()||"spending".equals(r.path("tool").asText())&&r.path("category").isTextual()&&CATEGORIES.contains(r.path("category").asText()));
  }
  @PostMapping public ResponseEntity<JsonNode> plan(@RequestBody JsonNode body){
    AuthSecurity.currentUser();
    if(!enabled)throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Isolated planner not enabled");
    if(body==null||!body.isObject()||body.size()!=1||!body.path("words").isTextual()||!validWords(body.path("words").asText()))
      throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Unsupported planner vocabulary");
    if(!slot.tryAcquire())throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,"Planner busy");
    try{
      var request=HttpRequest.newBuilder(URI.create("http://finance-router:8090/api/internal/finance-plan"))
        .timeout(Duration.ofSeconds(45)).header("Content-Type","application/json").header("X-Atlas-Finance-Router",token)
        .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body))).build();
      var response=http.send(request,HttpResponse.BodyHandlers.ofInputStream());
      try(var stream=response.body()){
        if(response.statusCode()!=200)throw new IllegalStateException("Planner unavailable");
        byte[] bytes=stream.readNBytes(8193);
        if(bytes.length>8192)throw new IllegalStateException("Planner response too large");
        JsonNode result=json.readTree(bytes);
        if(result==null||!result.isObject()||result.size()!=1||!result.path("routes").isArray()||result.path("routes").size()>4)
          throw new IllegalStateException("Invalid plan");
        String month=LocalDate.now(ZoneId.of("Asia/Kolkata")).toString().substring(0,7);
        for(JsonNode route:result.path("routes"))if(!validRoute(route,month))throw new IllegalStateException("Invalid plan route");
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(result);
      }
    }catch(InterruptedException ex){Thread.currentThread().interrupt();throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Planner unavailable");}
    catch(Exception ex){throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Planner unavailable");}
    finally{slot.release();}
  }
}
