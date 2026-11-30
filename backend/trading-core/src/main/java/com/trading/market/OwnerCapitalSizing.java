package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.*;
import java.util.*;

final class OwnerCapitalSizing {
  static final String VERSION = "OWNER-CAPITAL-1";
  private static final Set<String> CORE = Set.of("LARGE_CAP","MID_CAP","SMALL_CAP");
  private static final Set<String> ATTENTION = Set.of("REVIEW_REDUCTION","REASSESS_THESIS","REBALANCE_REVIEW","PAUSE_ADDITIONS","HOLD_PENDING_EVIDENCE");
  private static final double COST = .003;

  static Instant timestamp(JsonNode value) {
    try { return Instant.parse(value.asText()); }
    catch (DateTimeException ex) { return Instant.EPOCH; }
  }
  private static boolean current(JsonNode value, LocalDate today, int maxAge, int minAge) {
    try {
      LocalDate day = LocalDate.parse(value.asText());
      return !day.isBefore(today.minusDays(maxAge)) && !day.isAfter(today.minusDays(minAge));
    } catch (DateTimeException ex) { return false; }
  }
  private static double number(JsonNode value) {
    return value.isNumber() && Double.isFinite(value.asDouble()) ? value.asDouble() : Double.NaN;
  }
  static Map<String,Object> held(String reason, long cash) {
    return Map.of("methodology",VERSION,"status",reason,"planned",0,"reserved",cash,"allocations",List.of());
  }
  private record Position(String key,String label,String category,double reference,double stop) {}
  static Map<String,Object> compute(CapitalMandate mandate, JsonNode review, JsonNode report, Instant now) {
    return compute(mandate, review, report, now, mandate.cash());
  }

  static Map<String,Object> compute(CapitalMandate mandate, JsonNode review, JsonNode report, Instant now, long cash) {
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    if (!mandate.valid(today)) return held("MANDATE_OR_CASH_EXPIRED",cash);
    if (mandate.risk().equals("LOW") || mandate.horizonMonths()<60 || cash<=mandate.reserve())
      return held("RESERVE_FOR_MANDATE",cash);
    var gate=report.path("capital_eligibility");
    Instant issued=timestamp(gate.path("issued_at")), expires=timestamp(gate.path("expires_at"));
    if (!"CAPITAL-ELIGIBILITY-1".equals(gate.path("methodology").asText()) ||
        !"EVALUATED".equals(gate.path("status").asText()) || !gate.path("eligible").isArray() ||
        !today.toString().equals(report.path("research_date").asText()) ||
        issued.isAfter(now) || !expires.isAfter(now) || expires.isAfter(issued.plusSeconds(600)))
      return held("PUBLIC_POLICY_UNAVAILABLE",cash);
    Instant stamp=timestamp(review.path("generated_at"));
    var holdings=review.path("holdings");
    var owner=review.path("investment_analysis");
    if (!"OWNER_LOCAL".equals(owner.path("scope").asText()) || stamp.isAfter(now) || stamp.isBefore(now.minusSeconds(600))
        || !holdings.isArray() || holdings.size()!=review.path("holding_count").asInt(-1) ||
        (!holdings.isEmpty() && !owner.path("recent_weight_coverage").asBoolean(false)))
      return held("OWNER_EVIDENCE_INCOMPLETE",cash);
    var excluded=new HashSet<>(mandate.exclusions());
    boolean attention=!review.path("portfolio_level_risk").path("attention").isEmpty();
    boolean hasFunds=false;
    double total=0;
    for (var h:holdings) {
      String key;
      if ("EQUITY".equals(h.path("asset_type").asText()) && h.path("isin").asText().matches("INE[A-Z0-9]{9}"))
        key="S:"+h.path("isin").asText();
      else if ("MUTUAL_FUND".equals(h.path("asset_type").asText()) && h.path("exact_scheme_code").asText().matches("[1-9][0-9]{5,8}") &&
          h.path("exact_scheme_code").asText().equals(h.path("symbol").asText())) {
        key="F:"+h.path("symbol").asText(); hasFunds=true;
      } else return held("OWNER_IDENTITY_INCOMPLETE",cash);
      double value=number(h.path("recorded_market_value"));
      if (!(value>=0) || !h.path("recorded_valuation_recent").asBoolean()) return held("OWNER_EVIDENCE_INCOMPLETE",cash);
      total+=value; excluded.add(key);
      var action=h.path("investment_analysis").path("action").asText();
      attention|=action.isEmpty() || ATTENTION.contains(action);
    }
    Set<String> eligible=new HashSet<>();
    gate.path("eligible").forEach(e->{if(e.isTextual())eligible.add(e.asText());});
    var choices=new ArrayList<Position>();
    boolean high=mandate.risk().equals("HIGH");
    if(mandate.assets().contains("MUTUAL_FUND"))
      for(var group:report.path("funds")){
        String category=group.path("category").asText();
        if(!CORE.contains(category) || (!high && category.equals("SMALL_CAP")))continue;
        for(var f:group.path("items")){
          String key="F:"+f.path("identifier").asText();
          if(!eligible.contains(key)||excluded.contains(key)||!"COMPARE_FOR_SIP".equals(f.path("action").asText())||
              !current(f.path("nav_date"),today,7,0) || (!high && !"AT_OR_BELOW_PEER_MEDIAN_DOWNSIDE".equals(f.path("relative_risk").asText())))continue;
          choices.add(new Position(key,f.path("name").asText(),category,0,0)); break;
        }
      }
    // For conditioned stock additions, require full known exposure when funds are held.
    var look=review.path("diversification").path("look_through");
    boolean currentLook="DATED_PARTIAL_EQUITY_EXPOSURE_ESTIMATE".equals(look.path("status").asText())
        && current(look.path("portfolio_date"),today,60,0) && look.path("exposures").isArray();
    if(high && !attention && mandate.assets().contains("EQUITY") && (!hasFunds || currentLook))
      for(var s:report.path("stocks")){
        String key="S:"+s.path("isin").asText();
        if(!eligible.contains(key)||excluded.contains(key)||!"RESEARCH_FOR_ENTRY".equals(s.path("action").asText())||
            "HIGH".equals(s.path("risk").asText())||!current(s.path("as_of"),today,4,1))continue;
        double ref=number(s.path("price_plan").path("reference")),stop=number(s.path("price_plan").path("stop_scenario"));
        if(!(stop>0 && ref>stop && Math.abs(ref-number(s.path("close")))<=.0051))continue;
        choices.add(new Position(key,s.path("symbol").asText(),"EQUITY",ref,stop));
      }
    long investable=cash-mandate.reserve();
    long left=(long)Math.floor(investable*(attention?.4:high?.75:.6)), planned=0, charges=0;
    double stopRoom=investable*Math.min(.0075,mandate.maxStopRiskBps()/10000.0);
    var allocations=new ArrayList<Map<String,Object>>();
    Set<String> used=new HashSet<>(),categories=new HashSet<>();
    int stocks=0;
    for(var p:choices){
      boolean stock=p.reference()>0;
      if(used.contains(p.key()) || (stock ? stocks>=2 : categories.contains(p.category())))continue;
      double cap=Math.min(mandate.maxPositionPercent()/100.0,stock?.1:.25), known=0;
      if(stock && hasFunds){
        int matches=0;
        for(var row:look.path("exposures"))if(p.key().equals("S:"+row.path("isin").asText())){
          matches++; known=number(row.path("estimatedValue"));
          double indirect=number(row.path("indirectValue")); if(!(indirect>=0 && known>=indirect && known<=total))known=Double.NaN;
        }
        if(matches>1||!Double.isFinite(known))continue;
      }
      double pos=total>0?Math.max(0,(total*cap-known)/(1-cap)):investable*cap;
      double desired=investable*(stock?.1:(attention?.4:high?.5:.6)/(high?3:2));
      long limit=(long)Math.floor(Math.min(desired,Math.min(pos,left/(1+COST))));
      double unitRisk=p.reference()-p.stop();
      long shares=stock?(long)Math.floor(Math.min(limit/p.reference(),Math.min(stopRoom,.005*investable)/unitRisk)):0;
      long amount=stock?(long)Math.ceil(shares*p.reference()):limit, fee=(long)Math.ceil(amount*COST);
      if(amount<=0 || amount>limit || amount+fee>left)continue;
      if(stock){stocks++;stopRoom-=shares*unitRisk;}else categories.add(p.category());
      used.add(p.key()); left-=amount+fee; charges+=fee; planned+=amount;
      allocations.add(Map.of("identity",p.key(),"label",p.label(),"category",p.category(),"amount",amount,
          "wholeShares",shares,"illustrativeStopRisk",shares*unitRisk));
    }
    return Map.of("methodology",VERSION,"status",planned==0?"NO_SUPPORTED_ALLOCATION":"CONDITIONAL_RESEARCH_BUDGET",
        "allocations",allocations,"planned",planned,"reserved",cash-planned,"illustrativeBuyCharges",charges);
  }
}
