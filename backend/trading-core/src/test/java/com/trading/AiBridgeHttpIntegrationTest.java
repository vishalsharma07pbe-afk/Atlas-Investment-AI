package com.trading;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.*;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import com.trading.market.PortfolioReviewScheduler;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties={
  "ALLOW_REGISTRATION=true",
  "ATLAS_JWT_SECRET=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
  "INTERNAL_SERVICE_TOKEN=bridge-integration-secret-at-least-32-chars",
  "ATLAS_PORTFOLIO_REVIEW_ENABLED=true",
  "atlas.portfolio.review.initial-ms=600000",
  "atlas.ai.proxy-enabled=true",
  "atlas.ai.intelligence-url=http://127.0.0.1:18000"
})
@AutoConfigureMockMvc
class AiBridgeHttpIntegrationTest {
  static final PostgreSQLContainer<?> POSTGRES=new PostgreSQLContainer<>("postgres:16-alpine").withInitScript("test-schema.sql");
  static {if(System.getenv("TEST_DATABASE_URL")==null)POSTGRES.start();}
  @org.junit.jupiter.api.AfterAll static void stop(){if(POSTGRES.isRunning())POSTGRES.stop();}
  @DynamicPropertySource static void db(DynamicPropertyRegistry r){
    r.add("spring.datasource.url",()->System.getenv("TEST_DATABASE_URL")!=null?System.getenv("TEST_DATABASE_URL"):POSTGRES.getJdbcUrl());
    r.add("spring.datasource.username",()->System.getenv("TEST_DATABASE_URL")!=null?System.getenv("TEST_DATABASE_USERNAME"):POSTGRES.getUsername());
    r.add("spring.datasource.password",()->System.getenv("TEST_DATABASE_URL")!=null?System.getenv("TEST_DATABASE_PASSWORD"):POSTGRES.getPassword());
  }
  @Autowired MockMvc mvc;
  @Autowired JdbcTemplate jdbc;
  @Autowired ObjectMapper json;
  @Autowired PortfolioReviewScheduler portfolioScheduler;

  @Test void authenticatedExactHoldingReadsCachedResearchAcrossRealPythonHttp() throws Exception {
    jdbc.update("""
      INSERT INTO instruments(id,exchange_id,symbol,series,instrument_type,source,isin)
      SELECT 900001,id,'BRIDGE_FIXTURE','EQ','EQUITY','BRIDGE_FIXTURE','INE000A01018'
      FROM exchanges WHERE code='NSE'
      """);
    String credentials=json.writeValueAsString(Map.of("email","held-"+UUID.randomUUID()+"@example.test",
      "password","disposable-strong-password-123"));
    mvc.perform(post("/api/v1/auth/register").contentType(MediaType.APPLICATION_JSON).content(credentials))
      .andExpect(status().isOk());
    var login=mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON).content(credentials))
      .andExpect(status().isOk()).andReturn().getResponse();
    String token="Bearer "+json.readTree(login.getContentAsString()).path("access_token").asText();
    mvc.perform(post("/api/v1/portfolio/holdings").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content("""
      {"symbol":"BRIDGE_FIXTURE","assetType":"EQUITY","quantity":2,"averageCost":100,"lastPrice":102}
      """)).andExpect(status().isOk());
    mvc.perform(get("/api/v1/portfolio/held-stock-research").header("Authorization",token))
      .andExpect(status().isOk())
      .andExpect(header().string("Cache-Control","no-store"))
      .andExpect(jsonPath("$.summary.exact_count").value(1))
      .andExpect(jsonPath("$.holdings[0].research_delivery.status").value("DELIVERED"))
      .andExpect(jsonPath("$.holdings[0].evidence_status.history").value("FRESH"))
      .andExpect(jsonPath("$.holdings[0].evidence_status.technical").value("FRESH"))
      .andExpect(jsonPath("$.holdings[0].research.domains.history.data.contiguous_bar_count").value(253))
      .andExpect(jsonPath("$.holdings[0].evidence_status.annual").value("MISSING"));

    portfolioScheduler.scheduled();
    var response=mvc.perform(get("/api/v1/portfolio/held-stock-decisions").header("Authorization",token))
      .andExpect(status().isOk()).andExpect(header().string("Cache-Control","no-store"))
      .andExpect(jsonPath("$.status").value("CURRENT"))
      .andExpect(jsonPath("$.holdings[0].primary_action").value("INSUFFICIENT_EVIDENCE"))
      .andExpect(jsonPath("$.holdings[0].price_plan.status").value("NO_SUPPORTED_ENTRY_RANGE"))
      .andExpect(jsonPath("$.holdings[0].averaging.no_addition_baseline.gross_recorded_cost_inr").value(200))
      .andReturn().getResponse();
    long revision=json.readTree(response.getContentAsString()).path("revision").asLong();
    long holdingId=json.readTree(response.getContentAsString()).path("holdings").get(0).path("holding_id").asLong();
    mvc.perform(post("/api/v1/portfolio/held-stock-decisions/averaging").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content("""
        {"holdingId":%d,"wholeShares":2,"entryPriceInr":80,"adversePriceInr":50}
        """.formatted(holdingId)))
      .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("OWNER_DEFINED_HYPOTHETICAL"))
      .andExpect(jsonPath("$.scenario.new_average_before_cost_inr").value(90));

    String otherCredentials=json.writeValueAsString(Map.of("email","other-"+UUID.randomUUID()+"@example.test",
      "password","disposable-strong-password-123"));
    mvc.perform(post("/api/v1/auth/register").contentType(MediaType.APPLICATION_JSON).content(otherCredentials))
      .andExpect(status().isOk());
    var otherLogin=mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON).content(otherCredentials))
      .andExpect(status().isOk()).andReturn().getResponse();
    String other="Bearer "+json.readTree(otherLogin.getContentAsString()).path("access_token").asText();
    mvc.perform(get("/api/v1/portfolio/held-stock-decisions/"+revision).header("Authorization",other))
      .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("REVISION_UNAVAILABLE"));
    mvc.perform(post("/api/v1/portfolio/held-stock-decisions/averaging").header("Authorization",other)
      .contentType(MediaType.APPLICATION_JSON).content("""
        {"holdingId":%d,"wholeShares":2,"entryPriceInr":80}
        """.formatted(holdingId))).andExpect(status().isNotFound());
    mvc.perform(post("/api/v1/portfolio/holdings").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content("""
      {"symbol":"BRIDGE_FIXTURE","assetType":"EQUITY","quantity":3,"averageCost":100}
      """)).andExpect(status().isOk());
    mvc.perform(get("/api/v1/portfolio/held-stock-decisions").header("Authorization",token))
      .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("AWAITING_CURRENT_PLAN"));
    mvc.perform(get("/api/v1/portfolio/held-stock-decisions/"+revision).header("Authorization",token))
      .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("HISTORICAL_RESEARCH_ONLY"))
      .andExpect(jsonPath("$.plan.holdings[0].position.quantity").value(2));
  }

  @Test void realPythonBoundaryEnforcesJwtAndSanitizesPayload() throws Exception {
    String email="bridge-"+UUID.randomUUID()+"@example.test";
    String creds=json.writeValueAsString(Map.of("email",email,"password","very-strong-password-123"));
    mvc.perform(post("/api/v1/auth/register").contentType(MediaType.APPLICATION_JSON).content(creds)).andExpect(status().isOk());
    String login=mvc.perform(post("/api/v1/auth/login").contentType(MediaType.APPLICATION_JSON).content(creds))
      .andExpect(status().isOk()).andReturn().getResponse().getContentAsString();
    String token="Bearer "+json.readTree(login).path("access_token").asText();
    mvc.perform(get("/api/v1/ai/providers/health").header("Authorization",token)).andExpect(status().isOk());
    java.net.http.HttpClient http=java.net.http.HttpClient.newHttpClient();
    for(String candidate:List.of("","incorrect-service-token-with-length-40-xxxx")){
      java.net.http.HttpRequest request=java.net.http.HttpRequest.newBuilder(
        java.net.URI.create("http://127.0.0.1:18000/api/v1/ai/providers/health"))
        .header("X-Atlas-Service-Token",candidate).GET().build();
      int status=http.send(request,java.net.http.HttpResponse.BodyHandlers.discarding()).statusCode();
      assertThat(status).isIn(401,403);
    }
    mvc.perform(post("/api/v1/portfolio/holdings").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content("""
      {"symbol":"TCS","assetType":"EQUITY","quantity":3,"averageCost":123456,"lastPrice":1000}
      """)).andExpect(status().isOk());
    mvc.perform(post("/api/v1/portfolio/holdings").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content("""
      {"symbol":"INFY","assetType":"EQUITY","quantity":1,"averageCost":987654,"lastPrice":1000}
      """)).andExpect(status().isOk());
    String payload="""
      {"symbol":"TCS","market":"NSE","price_change_pct":2.0,"technical_summary":"Trend evidence only"}
      """;
    var analysis=mvc.perform(post("/api/v1/ai/analyze/TCS").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content(payload)).andReturn().getResponse();
    String recorded=Files.readString(Path.of(System.getenv("ATLAS_BRIDGE_CAPTURE_FILE")));
    assertThat(recorded).as("Python received no POST body; status="+analysis.getStatus()).isNotBlank();
    assertThat(analysis.getStatus()).as("Python response: "+analysis.getContentAsString()).isEqualTo(200);
    assertThat(json.readTree(analysis.getContentAsString()).path("symbol").asText()).isEqualTo("TCS");
    JsonNode observed=json.readTree(recorded);
    assertThat(observed.path("technical_summary").asText()).contains("75.00%");
    for(String forbidden:List.of("123456","987654","quantity","average_cost","access_token","upstox","user_id","last_price"))
      assertThat(recorded.toLowerCase(Locale.ROOT)).doesNotContain(forbidden.toLowerCase(Locale.ROOT));
    mvc.perform(post("/api/v1/ai/analyze/TCS").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content("""
        {"symbol":"TCS","quantity":100,"access_token":"secret"}
      """)).andExpect(status().isUnprocessableEntity());
    mvc.perform(post("/api/v1/auth/logout").header("Authorization",token)).andExpect(status().isOk());
    mvc.perform(post("/api/v1/ai/analyze/TCS").header("Authorization",token)
      .contentType(MediaType.APPLICATION_JSON).content(payload)).andExpect(status().isUnauthorized());
  }
}
