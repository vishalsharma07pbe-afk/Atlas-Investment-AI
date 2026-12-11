package com.trading.market;

import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;

class PortfolioThesisServiceTest {
  private final ObjectMapper json=new ObjectMapper();
  private final Map<String,Object> identity=Map.of("isin","INE000A01018","exchange","NSE","instrument_id",7L);

  @Test void postsIdentityOnlyWithoutCleartextUpgradeAndReceivesEvidence() throws Exception {
    var observed=new AtomicReference<JsonNode>();
    var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
    server.createContext("/api/v1/internal/portfolio-thesis",exchange->{
      try(exchange){
        // Model the real Uvicorn rejection reproduced with the default Java client.
        if(exchange.getRequestHeaders().containsKey("Upgrade")){
          write(exchange,422,"{}");
          return;
        }
        var body=json.readTree(exchange.getRequestBody());
        observed.set(body);
        var domains=json.createObjectNode();
        for(String domain:HeldStockResearch.DOMAINS)domains.putObject(domain).put("status","FRESH");
        ObjectNode item=json.valueToTree(identity);
        item.set("domains",domains);
        write(exchange,200,json.writeValueAsString(Map.of("methodology","HELD-STOCK-RESEARCH-1",
          "items",Map.of(PortfolioThesisService.heldKey(identity),item))));
      }
    });
    server.start();
    try{
      var privateRow=new HashMap<>(identity);
      privateRow.put("quantity",43);
      privateRow.put("average_cost",100);
      privateRow.put("notes","owner only");
      var result=service(server).heldEvidence(List.of(privateRow));
      assertTrue(result.unavailable().isEmpty());
      assertEquals("FRESH",result.profiles().get(PortfolioThesisService.heldKey(identity))
        .path("domains").path("technical").path("status").asText());
      var body=observed.get();
      assertNotNull(body);
      assertTrue(body.path("foundation").asBoolean());
      assertTrue(body.path("funds").isEmpty());
      assertEquals(json.readTree(json.writeValueAsString(identity)),body.path("identities").get(0));
    }finally{server.stop(0);}
  }

  @Test void rejectedBridgeRequestRetainsOnlyAnAllowlistedReason() throws Exception {
    var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
    server.createContext("/api/v1/internal/portfolio-thesis",exchange->{
      try(exchange){
        exchange.getRequestBody().readAllBytes();
        write(exchange,422,"{\"detail\":\"untrusted upstream message\"}");
      }
    });
    server.start();
    try{
      var result=service(server).heldEvidence(List.of(identity));
      assertTrue(result.profiles().isEmpty());
      assertEquals(Map.of(PortfolioThesisService.heldKey(identity),"RESEARCH_REQUEST_REJECTED"),result.unavailable());
    }finally{server.stop(0);}
  }

  private PortfolioThesisService service(HttpServer server){
    var service=new PortfolioThesisService(json,null);
    service.intelligenceUrl="http://127.0.0.1:"+server.getAddress().getPort();
    service.serviceToken="disposable-fixture-service-token-with-at-least-32-chars";
    return service;
  }

  private static void write(com.sun.net.httpserver.HttpExchange exchange,int status,String body) throws java.io.IOException {
    byte[] bytes=body.getBytes(StandardCharsets.UTF_8);
    exchange.sendResponseHeaders(status,bytes.length);
    exchange.getResponseBody().write(bytes);
  }
}
