package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.*;
import java.util.*;

final class OwnerCapitalSizing {
  static final String VERSION = "OWNER-CAPITAL-5";
  private static final Set<String> CORE = Set.of("LARGE_CAP","MID_CAP","SMALL_CAP");
  private static final Set<String> CALM = Set.of("HOLD_MONITOR","COMPARE_FOR_ACCUMULATION");
  private static final Set<String> STOCK_RISK = Set.of("LOW","MEDIUM");
  private static final int BASE_COST_BPS=30, STRESS_COST_BPS=100;

  static Instant timestamp(JsonNode value) {
    try { return Instant.parse(value.asText()); }
    catch (DateTimeException ex) { return Instant.EPOCH; }
  }
  static boolean reviewCurrent(Instant stamp, Instant now) {
    return !stamp.isAfter(now) && stamp.plusSeconds(600).isAfter(now);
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
  private record Allocation(Position position,long amount,long shares,double stopRisk) {
    Map<String,Object> present() {
      return Map.of("identity",position.key(),"label",position.label(),"category",position.category(),"amount",amount,
          "wholeShares",shares,"illustrativeStopRisk",stopRisk);
    }
  }
  private record HoldingExposure(String identity,double marketValue) {}
  private record LookThrough(Map<String,Double> known,double unpublished) {}
  static Map<String,Object> compute(CapitalMandate mandate, JsonNode review, JsonNode report, Instant now) {
    return compute(mandate, review, report, now, mandate.cash());
  }

  static Map<String,Object> compute(CapitalMandate mandate, JsonNode review, JsonNode report, Instant now, long cash) {
    return compute(mandate,review,report,now,cash,0);
  }

  static Map<String,Object> compute(CapitalMandate mandate, JsonNode review, JsonNode report, Instant now, long cash, long commitments) {
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    if (!mandate.valid(today)) return held("MANDATE_OR_CASH_EXPIRED",cash);
    if(commitments<0||commitments>Math.max(0,cash-mandate.reserve()))
      return held("SIP_COMMITMENTS_EXCEED_AVAILABLE_CASH",cash);
    long reserve=mandate.reserve()+commitments;
    if (mandate.risk().equals("LOW") || mandate.horizonMonths()<60 || cash<=reserve)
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
    if (!"OWNER_LOCAL".equals(owner.path("scope").asText()) || !reviewCurrent(stamp,now)
        || !holdings.isArray() || holdings.size()!=review.path("holding_count").asInt(-1) ||
        (!holdings.isEmpty() && !owner.path("recent_weight_coverage").asBoolean(false)))
      return held("OWNER_EVIDENCE_INCOMPLETE",cash);
    var excluded=new HashSet<>(mandate.exclusions());
    boolean attention=!review.path("portfolio_level_risk").path("attention").isEmpty();
    double total=0;
    var existing=new ArrayList<HoldingExposure>();
    for (var h:holdings) {
      String key;
      if ("EQUITY".equals(h.path("asset_type").asText()) && h.path("isin").asText().matches("INE[A-Z0-9]{9}"))
        key="S:"+h.path("isin").asText();
      else if ("MUTUAL_FUND".equals(h.path("asset_type").asText()) && h.path("exact_scheme_code").asText().matches("[1-9][0-9]{5,8}") &&
          h.path("exact_scheme_code").asText().equals(h.path("symbol").asText())) {
        key="F:"+h.path("symbol").asText();
      } else return held("OWNER_IDENTITY_INCOMPLETE",cash);
      double value=number(h.path("recorded_market_value"));
      if (!(value>=0&&value<=1e14) || !h.path("recorded_valuation_recent").asBoolean()) return held("OWNER_EVIDENCE_INCOMPLETE",cash);
      total+=value; excluded.add(key);
      existing.add(new HoldingExposure(key,value));
      var action=h.path("investment_analysis").path("action").asText();
      attention|=!CALM.contains(action);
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
          if(!key.matches("F:[1-9][0-9]{5,8}")||!eligible.contains(key)||excluded.contains(key)||
              !"COMPARE_FOR_SIP".equals(f.path("action").asText())||
              !current(f.path("nav_date"),today,7,0) || (!high && !"AT_OR_BELOW_PEER_MEDIAN_DOWNSIDE".equals(f.path("relative_risk").asText())))continue;
          choices.add(new Position(key,f.path("name").asText(),category,0,0)); break;
        }
      }
    LookThrough look=lookThrough(review.path("diversification").path("look_through"),existing,today,total);
    if(high && !attention && mandate.assets().contains("EQUITY") && look!=null)
      for(var s:report.path("stocks")){
        String key="S:"+s.path("isin").asText();
        if(choices.size()>=24)break;
        if(!key.matches("S:INE[A-Z0-9]{9}")||!eligible.contains(key)||excluded.contains(key)||
            !"RESEARCH_FOR_ENTRY".equals(s.path("action").asText())||
            !STOCK_RISK.contains(s.path("risk").asText())||!current(s.path("as_of"),today,4,1))continue;
        double ref=number(s.path("price_plan").path("reference")),stop=number(s.path("price_plan").path("stop_scenario"));
        if(!(stop>0 && ref>stop && Math.abs(ref-number(s.path("close")))<=.0051))continue;
        choices.add(new Position(key,s.path("symbol").asText(),"EQUITY",ref,stop));
      }
    long investable=cash-reserve;
    long budget=(long)Math.floor(investable*(attention?.4:high?.75:.6));
    List<Allocation> planned=allocate(mandate,choices,look,total,investable,budget,attention,high);
    List<Allocation> staged=allocate(mandate,choices,look,total,investable,budget/2,attention,high);
    List<Allocation> equityOnly=allocate(mandate,choices.stream().filter(p->p.reference()>0).toList(),
        look,total,investable,budget,attention,high);
    var comparisons=new ArrayList<Map<String,Object>>();
    comparisons.add(compare("KEEP_CASH_UNALLOCATED",List.of(),existing,cash,reserve));
    if(!planned.isEmpty())comparisons.add(compare("POLICY_BUDGET",planned,existing,cash,reserve));
    if(!staged.isEmpty()&&!staged.equals(planned))comparisons.add(compare("STAGE_WITH_MORE_CASH",staged,existing,cash,reserve));
    if(!equityOnly.isEmpty()&&!equityOnly.equals(planned)&&!equityOnly.equals(staged))
      comparisons.add(compare("DIRECT_EQUITY_ONLY",equityOnly,existing,cash,reserve));
    var fundOnly=planned.stream().filter(a->a.position().reference()==0).toList();
    if(!fundOnly.isEmpty()&&!fundOnly.equals(planned)&&!fundOnly.equals(staged))
      comparisons.add(compare("FUNDS_ONLY",fundOnly,existing,cash,reserve));
    var optimized=optimizeDownside(mandate,choices,look,total,investable,budget,attention,high,planned);
    if(!optimized.equals(planned))comparisons.add(compare("LOWER_MODELED_DOWNSIDE",optimized,existing,cash,reserve));
    long amount=planned.stream().mapToLong(Allocation::amount).sum(),charges=cost(planned,BASE_COST_BPS);
    return Map.of("methodology",VERSION,"status",amount==0?"NO_SUPPORTED_ALLOCATION":"CONDITIONAL_RESEARCH_BUDGET",
        "allocations",planned.stream().map(Allocation::present).toList(),"planned",amount,"reserved",cash-amount,
        "illustrativeBuyCharges",charges,"remainingCashAfterCharges",cash-amount-charges,
        "afterCostComparisons",List.copyOf(comparisons));
  }

  private static List<Allocation> optimizeDownside(CapitalMandate mandate,List<Position> candidates,LookThrough look,
      double total,long investable,long budget,boolean attention,boolean high,List<Allocation> baseline) {
    if(baseline.isEmpty())return baseline;
    var funds=candidates.stream().filter(p->p.reference()==0).toList();
    var equity=candidates.stream().filter(p->p.reference()>0).sorted(Comparator.comparingDouble(p->(p.reference()-p.stop())/p.reference())).toList();
    long target=baseline.stream().mapToLong(Allocation::amount).sum();
    List<Allocation> best=baseline;
    long score=downside(best);
    // Keep fund sleeves first so every stock uses the complete purchase-side
    // uncertainty bound. Explore each fund category as the first funded sleeve.
    for(int first=0;first<Math.max(1,funds.size());first++){
      var ordered=new ArrayList<>(funds);
      Collections.rotate(ordered,-first);
      ordered.addAll(equity);
      var next=allocate(mandate,ordered,look,total,investable,budget,attention,high);
      long candidateScore=downside(next);
      if(next.stream().mapToLong(Allocation::amount).sum()>=target&&
          (candidateScore<score||candidateScore==score&&stopRisk(next)<stopRisk(best))){
        best=next;
        score=candidateScore;
      }
    }
    return best;
  }

  /** Tenths of a rupee lost under the allocation shock, including modeled fees. */
  private static long downside(List<Allocation> entries) {
    return entries.stream().mapToLong(a->a.amount()*(a.position().reference()>0?2:1)).sum()+10*cost(entries,STRESS_COST_BPS);
  }

  private static double stopRisk(List<Allocation> entries) {
    return entries.stream().mapToDouble(Allocation::stopRisk).sum();
  }

  private static List<Allocation> allocate(CapitalMandate mandate,List<Position> choices,LookThrough look,double total,
      long investable,long budget,boolean attention,boolean high) {
    long left=budget,fundAdditions=0;
    double stopRoom=investable*Math.min(.0075,mandate.maxStopRiskBps()/10000.0);
    var allocations=new ArrayList<Allocation>();
    Set<String> used=new HashSet<>(),categories=new HashSet<>();
    int stocks=0;
    for(var p:choices){
      boolean stock=p.reference()>0;
      if(used.contains(p.key()) || (stock ? stocks>=2 : categories.contains(p.category())))continue;
      double cap=Math.min(mandate.maxPositionPercent()/100.0,stock?.1:.25), known=0;
      if(stock) {
        if(look==null)continue;
        // Undisclosed existing exposure and newly purchased funds can both
        // contain this issuer. Use the upper bound before adding direct equity.
        known=look.known().getOrDefault(p.key(),0.0)+look.unpublished()+fundAdditions;
      }
      double base=total+(stock?fundAdditions:0);
      double pos=base>0?Math.max(0,(base*cap-known)/(1-cap)):investable*cap;
      double desired=investable*(stock?.1:(attention?.4:high?.5:.6)/(high?3:2));
      long limit=(long)Math.floor(Math.min(desired,Math.min(pos,left/(1+STRESS_COST_BPS/10000.0))));
      double unitRisk=p.reference()-p.stop();
      long shares=stock?(long)Math.floor(Math.min(limit/p.reference(),Math.min(stopRoom,.005*investable)/unitRisk)):0;
      long amount=stock?(long)Math.ceil(shares*p.reference()):limit, fee=fee(amount,STRESS_COST_BPS);
      if(amount<=0 || amount>limit || amount+fee>left)continue;
      if(stock){stocks++;stopRoom-=shares*unitRisk;}else {categories.add(p.category());fundAdditions+=amount;}
      used.add(p.key());left-=amount+fee;
      allocations.add(new Allocation(p,amount,shares,shares*unitRisk));
    }
    return List.copyOf(allocations);
  }

  private static LookThrough lookThrough(JsonNode look,List<HoldingExposure> holdings,LocalDate today,double total) {
    if(holdings.stream().noneMatch(h->h.identity().startsWith("F:")&&h.marketValue()>0))
      return new LookThrough(Map.of(),0);
    if(!"DATED_PARTIAL_EQUITY_EXPOSURE_ESTIMATE".equals(look.path("status").asText())||
        !current(look.path("portfolio_date"),today,60,0)||!look.path("exposures").isArray()||
        !(Math.abs(total-number(look.path("recorded_value")))<=.01)) return null;
    Map<String,Double> known=new HashMap<>();
    double minimumMapped=0;
    for(var row:look.path("exposures")){
      String isin=row.path("isin").asText();double value=number(row.path("estimatedValue"));
      if(!isin.matches("INE[A-Z0-9]{9}")||!(value>=0&&value<=total+.01)||known.put("S:"+isin,value)!=null)return null;
      minimumMapped+=Math.max(0,value-.0051);
    }
    if(minimumMapped>total+.01)return null;
    return new LookThrough(Map.copyOf(known),Math.max(0,total-minimumMapped));
  }

  private static long fee(long amount,int bps){ return Math.ceilDiv(amount*bps,10000L); }
  private static long cost(List<Allocation> allocations,int bps){
    return allocations.stream().mapToLong(a->fee(a.amount(),bps)).sum();
  }

  private static Map<String,Object> compare(String kind,List<Allocation> allocations,List<HoldingExposure> existing,
      long cash,long reserve) {
    Map<String,Double> positions=new HashMap<>();
    existing.forEach(h->positions.merge(h.identity(),h.marketValue(),Double::sum));
    long purchase=allocations.stream().mapToLong(Allocation::amount).sum();
    allocations.forEach(a->positions.merge(a.position().key(),(double)a.amount(),Double::sum));
    double equity=0,fund=0,largest=0;
    for(var position:positions.entrySet()){
      double value=position.getValue();
      if(position.getKey().startsWith("S:"))equity+=value;else fund+=value;
      largest=Math.max(largest,value);
    }
    long fees=cost(allocations,BASE_COST_BPS),stressFees=cost(allocations,STRESS_COST_BPS);
    double total=equity+fund;
    long remaining=cash-purchase-fees;
    var outcome=new LinkedHashMap<String,Object>();
    outcome.put("kind",kind);
    outcome.put("purchaseAmount",purchase);
    outcome.put("illustrativeCosts",fees);
    outcome.put("cashAfterCosts",remaining);
    outcome.put("cashAtHigherCosts",cash-purchase-stressFees);
    outcome.put("reserveHeadroom",remaining-reserve);
    outcome.put("equityValue",rupees(equity));
    outcome.put("fundValue",rupees(fund));
    outcome.put("largestDirectPositionPercent",total==0?null:rupees(100*largest/total));
    outcome.put("combinedShockLoss",rupees(.20*equity+.10*fund));
    outcome.put("newEquityStopRisk",rupees(stopRisk(allocations)));
    outcome.put("postShockValueIncludingCash",rupees(remaining+.80*equity+.90*fund));
    outcome.put("allocations",allocations.stream().map(Allocation::present).toList());
    return outcome;
  }
  private static double rupees(double value){
    return java.math.BigDecimal.valueOf(value).setScale(2,java.math.RoundingMode.HALF_UP).doubleValue();
  }
}
