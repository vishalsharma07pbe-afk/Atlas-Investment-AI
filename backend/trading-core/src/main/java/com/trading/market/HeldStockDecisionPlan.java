package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.*;
import java.util.*;
import static com.trading.market.HeldStockDecisionEvidence.*;

/** The owner-only decision contract. Financial comparisons remain deterministic. */
final class HeldStockDecisionPlan {
  static final String VERSION="HELD-STOCK-DECISION-2";
  static final String SCOPE="OWNER_LOCAL_HELD_EQUITY_RESEARCH";
  private static final List<String> ACTIONS=List.of("HOLD_MONITOR","WAIT_BETTER_ENTRY","CONDITIONAL_ACCUMULATION",
    "AVERAGE_GRADUALLY","PAUSE_ADDITIONAL_INVESTMENT","PARTIAL_PROFIT_BOOKING","REDUCE_EXPOSURE",
    "EXIT_REVIEW","INSUFFICIENT_EVIDENCE");
  private static final BigDecimal STRESS_COST=new BigDecimal("0.01");
  private static final BigDecimal PER_TRADE_COST=new BigDecimal("0.003");
  private HeldStockDecisionPlan(){}

  record Constraints(CapitalMandate mandate,BigDecimal spendable,BigDecimal riskBudget,String cashStatus) {
    static Constraints unknown(){return new Constraints(null,null,null,"OWNER_MANDATE_REQUIRED");}
    boolean known(){return mandate!=null;}
    BigDecimal maxWeight(){
      return known()?BigDecimal.valueOf(mandate.maxPositionPercent()).movePointLeft(2):null;
    }
  }

  private record Candidate(String action,String status,String reason,String condition) {}
  private record Position(JsonNode row,JsonNode domains,JsonNode market,JsonNode sector,Thesis thesis,
                          Timing timing,Valuation valuation,Levels levels,
                          BigDecimal quantity,BigDecimal average,BigDecimal mark,BigDecimal value,BigDecimal cost,
                          BigDecimal exposure,boolean overweight,boolean excluded,boolean duplicate) {}
  private record Allocation(long shares,BigDecimal entry,BigDecimal cash,BigDecimal risk,BigDecimal adversePrice) {}

  static Map<String,Object> evaluate(Map<String,Object> foundation,Map<String,Object> comparisons,Constraints constraints,
                                    ObjectMapper json,Instant now){
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    JsonNode hold=json.valueToTree(foundation.get("holdings"));
    JsonNode summary=json.valueToTree(foundation.get("summary"));
    BigDecimal total=positive(summary.path("verified_market_value_inr"));
    boolean coverage=hold.isArray()&&!hold.isEmpty()&&summary.path("priced_count").asInt(-1)==hold.size();
    var exposures=new HashMap<String,BigDecimal>();
    var occurrences=new HashMap<String,Integer>();
    for(JsonNode row:hold){
      String identity=row.path("isin").asText();
      if(!identity.isEmpty()){
        occurrences.merge(identity,1,Integer::sum);
        BigDecimal value=positive(row.path("market_value_inr"));
        if(value!=null)exposures.merge(identity,value,BigDecimal::add);
      }
    }
    var positions=new ArrayList<Position>();
    for(JsonNode row:hold){
      JsonNode profile=row.path("research"),domains=profile.path("domains");
      String identity=row.path("isin").asText();
      String key=row.path("exchange").asText()+":"+identity+":"+row.path("instrument_id").asLong();
      JsonNode relative=json.valueToTree(comparisons.get(key));
      String sectorKey=domains.path("sector_peers").path("data").path("sector_benchmark_key").asText();
      JsonNode sector=relative.path("sector_candidates_internal").path(sectorKey);
      var market=(JsonNode)relative.deepCopy();
      if(market instanceof com.fasterxml.jackson.databind.node.ObjectNode o)o.remove("sector_candidates_internal");
      Thesis thesis=thesis(domains,today);
      Timing timing=timing(row,domains);
      Valuation valuation=valuation(row,domains,today);
      BigDecimal exposure=exposures.get(identity);
      BigDecimal limit=constraints.maxWeight();
      // Partial coverage produces an upper bound on the weight. It cannot establish an overage.
      boolean overweight=coverage&&exposure!=null&&limit!=null&&exposure.compareTo(total.multiply(limit))>0;
      boolean excluded=constraints.known()&&(!constraints.mandate.assets().contains("EQUITY")||
        constraints.mandate.exclusions().contains("S:"+identity));
      positions.add(new Position(row,domains,market,sector,thesis,timing,valuation,levels(timing,valuation,thesis),
        positive(row.path("quantity")),positive(row.path("average_cost")),fresh(row.path("price_evidence"))?
          positive(row.path("price_evidence").path("data").path("amount_inr")):null,
        positive(row.path("market_value_inr")),positive(row.path("invested_inr")),exposure,overweight,excluded,
        occurrences.getOrDefault(identity,0)>1));
    }
    BigDecimal cash=constraints.spendable,risk=constraints.riskBudget;
    var proposals=new HashMap<Long,Allocation>();
    List<Position> sorted=positions.stream().filter(HeldStockDecisionPlan::entryConfirmed).sorted(
      Comparator.<Position,BigDecimal>comparing(p->p.valuation.base().divide(p.mark,MC)).reversed()
        .thenComparing(p->p.row.path("isin").asText()).thenComparingLong(p->p.row.path("id").asLong())).toList();
    for(Position p:sorted){
      Allocation allocation=allocate(p,total,coverage,constraints,cash,risk);
      if(allocation==null)continue;
      proposals.put(p.row.path("id").asLong(),allocation);
      cash=cash.subtract(allocation.cash);
      risk=risk.subtract(allocation.risk);
    }
    var plans=new ArrayList<Map<String,Object>>();
    var actions=new TreeMap<String,Integer>();
    for(Position p:positions){
      var plan=position(p,constraints,proposals.get(p.row.path("id").asLong()),total,coverage,today);
      actions.merge((String)plan.get("primary_action"),1,Integer::sum);
      plans.add(plan);
    }
    plans.sort(Comparator.<Map<String,Object>>comparingInt(p->attention((String)p.get("primary_action")))
      .thenComparing((a,b)->compareExposure(a.get("equity_weight_pct"),b.get("equity_weight_pct")))
      .thenComparingLong(p->((Number)p.get("holding_id")).longValue()));
    var portfolio=fields("equity_value_inr",total,"complete_mark_coverage",coverage,"action_counts",actions,
      "cash_status",constraints.cashStatus,"spendable_cash_inr",constraints.spendable,"unallocated_cash_inr",cash,
      "allocated_cash_inr",cash==null?null:constraints.spendable.subtract(cash),
      "modeled_incremental_risk_budget_inr",constraints.riskBudget,"unallocated_risk_budget_inr",risk,
      "allocated_risk_inr",risk==null?null:constraints.riskBudget.subtract(risk),"allocation_count",proposals.size(),
      "sector_exposures",sectorExposures(positions,total,coverage),
      "weight_basis","VERIFIED_HELD_EQUITY_MARKS","allocation_policy","SHARED_SETTLED_CASH_AND_DOWNSIDE_LIMITS",
      "priority_policy","URGENT_THESIS_AND_CONCENTRATION_FIRST_THEN_REVIEWED_VALUE_TO_MARK");
    return fields("methodology",VERSION,"scope",SCOPE,"status",plans.isEmpty()?"NO_EQUITY_HOLDINGS":"EVALUATED",
      "portfolio",portfolio,"holdings",plans,"research_only",true);
  }

  private static List<Map<String,Object>> sectorExposures(List<Position> positions,BigDecimal total,boolean complete){
    var sectors=new TreeMap<String,BigDecimal>();
    for(Position p:positions){
      String sector=p.domains.path("sector_peers").path("data").path("sector").asText("");
      if(p.value!=null)sectors.merge(sector.isBlank()?"UNKNOWN":sector,p.value,BigDecimal::add);
    }
    return sectors.entrySet().stream().map(e->fields("sector",e.getKey(),"marked_value_inr",e.getValue(),
      "weight_of_priced_equities_pct",percent(e.getValue(),total),"complete_mark_coverage",complete)).toList();
  }

  private static int compareExposure(Object a,Object b){
    BigDecimal first=a instanceof BigDecimal n?n:ZERO,second=b instanceof BigDecimal n?n:ZERO;
    return second.compareTo(first);
  }

  private static int attention(String action){
    return switch(action){
      case "EXIT_REVIEW"->0; case "REDUCE_EXPOSURE"->1; case "PAUSE_ADDITIONAL_INVESTMENT"->2;
      case "PARTIAL_PROFIT_BOOKING"->3; case "AVERAGE_GRADUALLY","CONDITIONAL_ACCUMULATION"->4;
      case "WAIT_BETTER_ENTRY"->5; case "INSUFFICIENT_EVIDENCE"->6; default->7;
    };
  }

  private static boolean entryConfirmed(Position p){
    return p.timing!=null&&p.timing.confirmed()&&p.levels.entryLow()!=null&&p.mark!=null&&
      p.mark.compareTo(p.levels.entryLow())>=0&&p.mark.compareTo(p.levels.entryHigh())<=0;
  }

  private static Allocation allocate(Position p,BigDecimal total,boolean coverage,Constraints limits,BigDecimal cash,BigDecimal risk){
    if(!coverage||!limits.known()||cash==null||cash.signum()<=0||risk==null||risk.signum()<=0||
       p.overweight||p.excluded||p.duplicate||p.exposure==null||p.quantity==null||p.cost==null||
       "LOW".equals(limits.mandate.risk())||limits.mandate.horizonMonths()<60)return null;
    BigDecimal entry=p.levels.entryHigh(),adverse=p.levels.riskReview().min(p.valuation.bear());
    BigDecimal buffer=entry.multiply(STRESS_COST),allIn=entry.add(buffer),loss=allIn.subtract(adverse);
    BigDecimal pricedExposure=p.mark.max(entry);
    BigDecimal cap=limits.maxWeight().min(new BigDecimal("0.10"));
    // Apply the same conservative mark to existing and added shares and to
    // both sides of the concentration ratio. Acquisition costs remain at entry.
    BigDecimal reprice=p.quantity.multiply(pricedExposure.subtract(p.mark));
    BigDecimal issuerRoom=total.add(reprice).multiply(cap).subtract(p.exposure.add(reprice));
    if(issuerRoom.signum()<=0||loss.signum()<=0)return null;
    BigDecimal max=cash.divide(allIn,0,RoundingMode.DOWN).min(risk.divide(loss,0,RoundingMode.DOWN))
      .min(issuerRoom.divide(pricedExposure.multiply(BigDecimal.ONE.subtract(cap)),0,RoundingMode.DOWN));
    if(max.signum()<=0||max.compareTo(BigDecimal.valueOf(Long.MAX_VALUE))>0)return null;
    long shares=max.longValueExact();
    BigDecimal n=BigDecimal.valueOf(shares);
    return new Allocation(shares,entry,allIn.multiply(n),loss.multiply(n),adverse);
  }

  private static Map<String,Object> position(Position p,Constraints constraints,Allocation allocated,BigDecimal total,
                                             boolean complete,LocalDate today){
    JsonNode delivery=p.row.path("research_delivery");
    boolean delivered="DELIVERED".equals(delivery.path("status").asText());
    boolean conflicting="CONFLICTING_ISSUER_EVIDENCE".equals(p.thesis.reason());
    boolean weak="WEAKENING".equals(p.thesis.state());
    boolean broken="INVALIDATED".equals(p.thesis.state());
    boolean expensive=p.mark!=null&&p.valuation!=null&&p.valuation.modelsAgree()&&p.mark.compareTo(p.valuation.bull())>0;
    boolean profit=expensive&&p.average!=null&&p.mark.multiply(BigDecimal.ONE.subtract(STRESS_COST)).compareTo(p.average)>0;
    boolean strong=Set.of("IMPROVING","STABLE").contains(p.thesis.state());
    boolean wait=strong&&(p.valuation!=null||p.timing!=null&&p.timing.weakness());
    boolean confirmed=entryConfirmed(p);
    boolean averaging=allocated!=null&&p.average!=null&&allocated.entry.compareTo(p.average)<0;
    String pauseReason=p.excluded?"OWNER_EQUITY_RESTRICTION":conflicting?"CONFLICTING_ISSUER_EVIDENCE":
      weak?p.thesis.reason():p.duplicate?"DUPLICATE_ISSUER_LISTING_REQUIRES_REVIEW":
      !constraints.known()?"OWNER_MANDATE_REQUIRED":constraints.spendable==null?constraints.cashStatus:
      "ADDITION_BLOCKED_BY_SHARED_CASH_RISK_OR_EXPOSURE";
    boolean pause=p.excluded||conflicting||weak||p.duplicate||confirmed&&allocated==null;

    var candidates=List.of(
      candidate("HOLD_MONITOR",strong&&!expensive&&!p.overweight,"MAINTAIN_UNCHANGED_POSITION","Review when the next comparable earnings or disclosure arrives."),
      candidate("WAIT_BETTER_ENTRY",wait&&!confirmed,"AWAIT_SUPPORTED_VALUATION_OR_ENTRY_CONFIRMATION","Require updated valuation and price stabilization before adding."),
      candidate("CONDITIONAL_ACCUMULATION",allocated!=null&&!averaging,"REVIEWED_VALUE_AND_CONFIRMED_ENTRY_WITHIN_SHARED_LIMITS","Revalidate all limits and entry conditions before acting."),
      candidate("AVERAGE_GRADUALLY",averaging,"SUPPORTED_ENTRY_BELOW_RECORDED_BASIS_WITHIN_SHARED_LIMITS","Each hypothetical stage requires fresh confirmation and shared funding."),
      candidate("PAUSE_ADDITIONAL_INVESTMENT",pause,pauseReason,"Resume sizing only after the blocking condition clears."),
      candidate("PARTIAL_PROFIT_BOOKING",profit&&!broken,"MARK_ABOVE_REVIEWED_BULL_CASE_AND_AFTER_BUFFER_COST","Review the lot basis, taxes, costs and remaining exposure first."),
      candidate("REDUCE_EXPOSURE",p.overweight||expensive&&!profit&&!broken,p.overweight?"ISSUER_EXPOSURE_ABOVE_OWNER_LIMIT":"PRICE_ABOVE_REVIEWED_BULL_CASE","Review exposure and slippage before any reduction."),
      candidate("EXIT_REVIEW",broken,p.thesis.reason(),"Confirm the material thesis event and review the position with the owner."),
      candidate("INSUFFICIENT_EVIDENCE",!delivered||!strong&&!weak&&!broken,"ADDITIONAL_CURRENT_EVIDENCE_REQUIRED","Reassess after exact evidence refresh or conflict resolution."));
    Candidate choice=choose(candidates);
    Candidate alternative=candidates.stream().filter(c->!c.action.equals(choice.action)&&!"WITHHELD".equals(c.status))
      .findFirst().orElse(null);
    var coaching=HeldStockCoaching.present(p.domains,p.thesis,p.timing,today);
    var activeCandidates=candidates.stream().map(c->fields("action",c.action,"status",c.status,"reason",c.reason,"condition",c.condition,
      "preferred",c.action.equals(choice.action))).toList();

    BigDecimal weight=p.exposure==null?null:percent(p.exposure,total);
    return fields("holding_id",p.row.path("id").asLong(),"instrument_id",nullable(p.row.path("instrument_id")),"exchange",nullable(p.row.path("exchange")),
      "isin",nullable(p.row.path("isin")),"symbol",p.row.path("recorded_symbol").asText(),"primary_action",choice.action,"reason",choice.reason,
      "conditions",List.of(choice.condition),"candidates",activeCandidates,"thesis",p.thesis,
      "alternative",alternative==null?fields("action","KEEP_CASH_AND_REASSESS","condition","Reassess after the next evidence checkpoint."):
        fields("action",alternative.action,"condition",alternative.condition),
      "confidence",fields("business_quality",p.thesis.confidence(),"evidence_reliability",reliability(p,delivered),
        "valuation",p.valuation==null?"INSUFFICIENT_EVIDENCE":p.valuation.modelsAgree()?"SOURCE_REVIEWED_CONDITIONAL":"CONFLICTING_MODELS",
        "entry_timing",p.timing==null?"INSUFFICIENT_EVIDENCE":entryConfirmed(p)?"CONFIRMED_CONDITIONAL":p.timing.weakness()?"WEAK":"LIMITED",
        "action",actionConfidence(choice,p,delivered)),
      "root_causes",causes(p.thesis,p.timing,p.valuation,p.market,p.sector),"evidence_references",references(p),
      "local_independent_challenge",aiContext(p.row.path("research")),"price_plan",pricePlan(p,constraints,total),
      "averaging",averaging(p,allocated,complete?total:null),"outlook",outlook(p,total),
      "coaching",coaching,"reduction_review",reduction(p,constraints,total,choice),
      "checkpoint",checkpoint(p,choice,constraints,coaching.get("dated_company_events")),
      "position",fields("quantity",p.quantity,"recorded_average_inr",p.average,"verified_mark_inr",p.mark,"recorded_cost_inr",p.cost),
      "equity_weight_pct",weight,"weight_basis_complete",complete,"capital_allocation_inr",allocated==null?ZERO:allocated.cash,
      "modeled_incremental_downside_inr",allocated==null?ZERO:allocated.risk,"research_delivery",delivery);
  }

  private static Candidate candidate(String action,boolean enabled,String reason,String condition){
    return new Candidate(action,enabled?"SUPPORTED_CONDITIONAL_REVIEW":"WITHHELD",reason,condition);
  }

  private static Candidate choose(List<Candidate> candidates){
    for(String priority:List.of("EXIT_REVIEW","REDUCE_EXPOSURE","PARTIAL_PROFIT_BOOKING","PAUSE_ADDITIONAL_INVESTMENT",
        "AVERAGE_GRADUALLY","CONDITIONAL_ACCUMULATION","WAIT_BETTER_ENTRY","HOLD_MONITOR","INSUFFICIENT_EVIDENCE"))
      for(Candidate c:candidates)if(c.action.equals(priority)&&!"WITHHELD".equals(c.status))return c;
    return new Candidate("INSUFFICIENT_EVIDENCE","SUPPORTED_CONDITIONAL_REVIEW","ADDITIONAL_CURRENT_EVIDENCE_REQUIRED",
      "Reassess after exact evidence refresh or conflict resolution.");
  }

  private static String reliability(Position p,boolean delivered){
    if(!delivered)return "INSUFFICIENT_EVIDENCE";
    if("CONFLICTING_ISSUER_EVIDENCE".equals(p.thesis.reason()))return "CONFLICTING";
    if(p.thesis.independentlyCorroborated()&&p.timing!=null)return "HIGH";
    if(p.timing!=null||p.thesis.independentlyCorroborated())return "MODERATE";
    return "LIMITED";
  }

  private static String actionConfidence(Candidate selected,Position p,boolean delivered){
    if(!delivered||"INSUFFICIENT_EVIDENCE".equals(selected.action))return "LIMITED";
    if("EXIT_REVIEW".equals(selected.action)&&p.thesis.materialEvent()||
       "REDUCE_EXPOSURE".equals(selected.action)&&p.overweight)return "HIGH";
    return p.thesis.independentlyCorroborated()?"MODERATE":"LIMITED";
  }

  private static Map<String,Object> aiContext(JsonNode profile){
    JsonNode review=profile.path("local_challenge");
    if(!"AVAILABLE".equals(profile.path("local_challenge_status").asText())||!"OLLAMA".equals(review.path("provider").asText())||
       !review.path("findings").isArray())return fields("status","DETERMINISTIC_REVIEW_ONLY");
    return fields("status","LOCAL_EVIDENCE_CHALLENGE_AVAILABLE","provider","OLLAMA","reviewed_at",review.path("reviewed_at"),
      "findings",review.path("findings"),"scope","PUBLIC_COMPANY_FACTS_ONLY");
  }

  private static List<Map<String,Object>> references(Position p){
    var refs=new ArrayList<Map<String,Object>>();
    for(String key:HeldStockResearch.DOMAINS){
      JsonNode entry="price".equals(key)?p.row.path("price_evidence"):p.domains.path(key);
      if(current(entry))
        refs.add(fields("id",key,"status",entry.path("status").asText(),"source",nullable(entry.path("source")),
          "as_of",nullable(entry.path("as_of")),"retrieved_at",nullable(entry.path("retrieved_at")),
          "basis",nullable(entry.path("basis")),"source_sha256",nullable(entry.path("data").path("source_sha256"))));
    }
    if(p.market.path("windows").path("20").isObject()){
      JsonNode window=p.market.path("windows").path("20");
      refs.add(fields("id","market_comparison","source",p.market.path("benchmark_key"),"window",window));
    }
    if(p.sector.path("windows").path("20").isObject()){
      JsonNode window=p.sector.path("windows").path("20");
      refs.add(fields("id","sector_comparison","source",p.sector.path("benchmark_key"),"window",window));
    }
    if(!p.domains.path("announcements").path("data").path("independent_events").isMissingNode())
      for(JsonNode event:p.domains.path("announcements").path("data").path("independent_events"))
        refs.add(fields("id","independent_event_review","source",event.path("source_url"),"as_of",event.path("reviewed_on"),
          "source_sha256",event.path("source_sha256"),"review_sha256",event.path("review_sha256")));
    return refs;
  }

  private static Map<String,Object> pricePlan(Position p,Constraints constraints,BigDecimal total){
    Levels l=p.levels;
    BigDecimal downside=p.quantity==null||p.mark==null||l.riskReview()==null?null:
      p.mark.subtract(l.riskReview()).max(ZERO).multiply(p.quantity);
    String riskKind=l.riskReview()==null?"WITHHELD":constraints.known()&&constraints.mandate.horizonMonths()<=3?
      "SHORT_HORIZON_CONDITIONAL_STOP_REVIEW":"PRICE_RISK_REVIEW";
    return fields("status",l.entryLow()!=null?"CONDITIONAL_ENTRY_RANGE":"NO_SUPPORTED_ENTRY_RANGE",
      "entry",band(l.entryLow(),l.entryHigh(),"REVIEWED_VALUE_CAPPED_60_SESSION_PIVOT_AND_ATR"),
      "technical_observations",p.timing==null?null:fields("kind","MONITORING_ONLY",
        "support_inr",p.timing.support(),"resistance_inr",p.timing.resistance(),"atr14_inr",p.timing.atr(),
        "threshold_inr",l.riskReview(),"condition","Review the next validated close and volume around an observed level."),
      "stop_loss_recommendation",null,
      "reversal_watch",p.timing==null||p.timing.support()==null?null:
        fields("observed_pivot_inr",p.timing.support(),"kind","OBSERVED_LEVEL_FOR_MONITORING",
          "condition","Recheck validated close, volume and trend before treating the pivot as a reversal."),
      "target",band(l.targetLow(),l.targetHigh(),"OBSERVED_RESISTANCE_AND_ATR_CAPPED_BY_REVIEWED_BULL_CASE"),
      "target_review_kind",l.targetLow()==null||p.average==null?"WITHHELD":
        l.targetLow().multiply(BigDecimal.ONE.subtract(STRESS_COST)).compareTo(p.average)>0?"CONDITIONAL_PROFIT_REVIEW":"COST_RECOVERY_OR_EXPOSURE_REVIEW",
      "price_date",p.timing==null?null:p.timing.asOf(),"price_basis",p.timing==null?null:p.timing.kind(),
      "horizon","DAILY_OBSERVATIONS_REVALIDATE_ON_NEW_SESSION","risk_level_kind",riskKind,
      "risk_review_inr",l.riskReview(),"downside_at_review_inr",downside,"downside_pct_of_priced_equity",percent(downside,total),
      "risk_condition","Use a reviewed close and allow for gaps, slippage and worse execution.",
      "price_invalidation",List.of("CLOSE_BELOW_REVIEW_LEVEL","NEW_CAPITAL_ACTION_OR_SOURCE_CONFLICT","THESIS_OR_VALUATION_REVISION"),
      "fundamental_invalidation",List.of("INDEPENDENT_ADVERSE_AUDIT_OR_GOING_CONCERN_EVENT","CORROBORATED_REPEATED_OPERATING_DETERIORATION"));
  }

  private static Object band(BigDecimal lo,BigDecimal hi,String basis){
    return lo==null?null:fields("lower_inr",lo,"upper_inr",hi,"method",basis);
  }

  static Map<String,Object> arithmetic(BigDecimal quantity,BigDecimal recordedCost,BigDecimal reference,BigDecimal quantityAdd,
                                       BigDecimal entry,BigDecimal adverse,BigDecimal openingEquity){
    return arithmetic(quantity,recordedCost,reference,quantityAdd,entry,adverse,openingEquity,reference);
  }

  private static Map<String,Object> arithmetic(BigDecimal quantity,BigDecimal recordedCost,BigDecimal reference,BigDecimal quantityAdd,
                                       BigDecimal entry,BigDecimal adverse,BigDecimal openingEquity,BigDecimal exposureMark){
    BigDecimal added=quantityAdd.multiply(entry),grossCost=recordedCost.add(added);
    BigDecimal shares=quantity.add(quantityAdd),buffer=added.multiply(STRESS_COST),baseCharges=added.multiply(PER_TRADE_COST);
    BigDecimal breakEven=grossCost.add(buffer).divide(shares,MC);
    BigDecimal newValue=exposureMark==null?null:shares.multiply(exposureMark);
    BigDecimal newEquity=openingEquity==null||reference==null||newValue==null?null:
      openingEquity.subtract(quantity.multiply(reference)).add(newValue);
    BigDecimal recovery=percent(reference==null?null:breakEven.subtract(reference),reference);
    return fields("whole_shares_added",quantityAdd,"added_notional_inr",added,
      "estimated_base_cost_inr",baseCharges,"stress_cost_buffer_inr",buffer,"cash_required_inr",added.add(buffer),
      "gross_recorded_cost_inr",grossCost,"post_add_shares",shares,"new_average_before_cost_inr",grossCost.divide(shares,MC),
      "break_even_with_cost_buffer_inr",breakEven,"break_even_gap_from_mark_pct",recovery,
      "recovery_required_from_current_mark_pct",recovery==null?null:recovery.max(ZERO),
      "gross_pl_at_adverse_price_inr",adverse==null?null:shares.multiply(adverse).subtract(grossCost),
      "pl_at_adverse_after_cost_buffer_inr",adverse==null?null:shares.multiply(adverse).subtract(grossCost).subtract(buffer),
      "incremental_downside_with_cost_buffer_inr",adverse==null?null:quantityAdd.multiply(entry.subtract(adverse).max(ZERO)).add(buffer),
      "exposure_valuation_mark_inr",exposureMark,"projected_holding_value_inr",newValue,
      "projected_equity_value_inr",newEquity,"projected_holding_weight_pct",percent(newValue,newEquity));
  }

  private static Map<String,Object> averaging(Position p,Allocation allocation,BigDecimal equity){
    if(p.quantity==null||p.cost==null)return fields("status","RECORDED_COST_AND_QUANTITY_REQUIRED");
    BigDecimal adverse=allocation!=null?allocation.adversePrice:p.valuation!=null?p.valuation.bear():p.levels.riskReview();
    var baseline=arithmetic(p.quantity,p.cost,p.mark,ZERO,ZERO,adverse,equity);
    var stages=new ArrayList<Map<String,Object>>();
    if(allocation!=null){
      long first=Math.max(1,allocation.shares/2);
      BigDecimal exposureMark=p.mark.max(allocation.entry);
      stages.add(arithmetic(p.quantity,p.cost,p.mark,BigDecimal.valueOf(first),allocation.entry,adverse,equity,exposureMark));
      if(first<allocation.shares)
        stages.add(arithmetic(p.quantity,p.cost,p.mark,BigDecimal.valueOf(allocation.shares),allocation.entry,adverse,equity,exposureMark));
    }
    return fields("status",allocation==null?"NO_SUPPORTED_ADDITION":"CONDITIONAL_SHARED_ALLOCATION",
      "no_addition_baseline",baseline,"stages_cumulative",stages,"adverse_price_inr",adverse,
      "reference_mark_inr",p.mark,"existing_gross_pl_inr",p.value==null?null:p.value.subtract(p.cost),
      "cost_basis","ESTIMATED_COST_BUFFER_EXCLUDES_OWNER_TAX_AND_EXECUTION_VARIATION");
  }

  private static Map<String,Object> reduction(Position p,Constraints limits,BigDecimal equity,Candidate choice){
    if(!Set.of("PARTIAL_PROFIT_BOOKING","REDUCE_EXPOSURE","EXIT_REVIEW").contains(choice.action))
      return fields("status","NO_REDUCTION_BEING_REVIEWED");
    if(!p.overweight||limits.maxWeight()==null||p.duplicate||p.mark==null||p.quantity==null||equity==null||
       limits.maxWeight().compareTo(BigDecimal.ONE)>=0)
      return fields("status","REVIEW_LOTS_EXPOSURE_AND_COSTS","whole_shares",null,"proceeds_available_for_allocation",false);
    BigDecimal excess=p.exposure.subtract(equity.multiply(limits.maxWeight()));
    BigDecimal shares=excess.divide(p.mark.multiply(BigDecimal.ONE.subtract(limits.maxWeight())),0,RoundingMode.UP);
    if(shares.compareTo(p.quantity)>0)return fields("status","OWNER_EXPOSURE_REVIEW_REQUIRED","whole_shares",null);
    BigDecimal notional=shares.multiply(p.mark);
    return fields("status","CONDITIONAL_MINIMUM_TO_MEET_OWNER_WEIGHT_AT_REFERENCE_MARK",
      "whole_shares",shares,"reference_mark_inr",p.mark,"gross_sale_sensitivity_inr",notional,
      "after_estimated_cost_buffer_inr",notional.multiply(BigDecimal.ONE.subtract(STRESS_COST)),
      "modeled_remaining_issuer_weight_pct",percent(p.exposure.subtract(notional),equity.subtract(notional)),
      "proceeds_available_for_allocation",false,"tax_and_lot_reconciliation_required",true);
  }

  private static Map<String,Object> outlook(Position p,BigDecimal total){
    if(p.valuation==null||p.quantity==null)return fields("status","REVIEWED_CURRENT_PER_SHARE_SCENARIOS_REQUIRED",
      "historical_sensitivity",nullable(p.domains.path("valuation").path("data").path("historical_sensitivity")));
    var cases=new ArrayList<Map<String,Object>>();
    for(JsonNode c:p.valuation.model().path("scenarios")){
      BigDecimal conditional=number(c.path("conditional_value_per_share"));
      BigDecimal change=p.mark==null?null:conditional.subtract(p.mark);
      BigDecimal downside=change==null?null:change.negate().max(ZERO).multiply(p.quantity);
      var assumptions=new LinkedHashMap<String,Object>();
      for(String name:List.of("growth_percent","discount_percent","terminal_growth_percent","roe_percent",
        "retention_percent","terminal_roe_percent"))if(c.path(name).isNumber())assumptions.put(name,c.path(name));
      cases.add(fields("case",c.path("case").asText(),"value_per_share_inr",conditional,"assumptions",assumptions,
        "gross_position_pl_inr",p.cost==null?null:conditional.multiply(p.quantity).subtract(p.cost),
        "return_from_current_mark_pct",percent(change,p.mark),"downside_from_mark_inr",downside,
        "downside_pct_of_priced_equity",percent(downside,total)));
    }
    return fields("status","REVIEWED_CONDITIONAL_SCENARIOS","model",p.valuation.model().path("model"),
      "model_agreement",p.valuation.modelsAgree(),"price_date",p.valuation.model().path("price_date"),
      "fiscal_period",p.valuation.model().path("fiscal_period_end"),"review_date",p.valuation.model().path("review_date"),
      "source_hashes",p.valuation.model().path("source_hashes"),"cases",cases,
      "invalidation",List.of("FILING_RESTATEMENT","SHARE_OR_BALANCE_BASIS_CHANGES","SIGNED_ASSUMPTIONS_REVOKED"));
  }

  private static Map<String,Object> checkpoint(Position p,Candidate action,Constraints constraints,Object datedEvents){
    var criteria=new ArrayList<Map<String,Object>>();
    if(Set.of("WEAKENING","INSUFFICIENT_EVIDENCE").contains(p.thesis.state())){
      criteria.add(fields("metric","REPORTED_CONSOLIDATED_QUARTERLY_PROFIT_INR_CR","test","GREATER_THAN","threshold",ZERO,
        "evidence","quarterly","purpose","REASSESS_PROFITABILITY"));
      criteria.add(fields("metric","MATCHED_QUARTERLY_REVENUE_YOY_PCT","test","AT_LEAST","threshold",ZERO,
        "evidence","quarterly","purpose","REASSESS_GROWTH"));
    }
    if(p.timing!=null)criteria.add(fields("metric","VALIDATED_CLOSE_VS_SAME_BASIS_SMA20","test","AT_LEAST_SMA20",
      "with_relative_volume_20_at_least",BigDecimal.ONE,"evidence","technical","purpose","RECHECK_TIMING"));
    if(p.thesis.materialEvent())criteria.add(fields("metric","EXACT_ISSUER_EVENT","test","CURRENT_AUTHORIZED_RESOLUTION_REQUIRED",
      "evidence","announcements","purpose","REASSESS_THESIS_INVALIDATION"));
    if(criteria.isEmpty())criteria.add(fields("metric","COMPARABLE_EARNINGS","test","NEW_DATED_CONSOLIDATED_PERIOD_REQUIRED",
      "evidence","quarterly","purpose","REASSESS_THESIS"));
    return fields("next_event","EXIT_REVIEW".equals(action.action)?"NEXT_AUTHORIZED_ISSUER_DOCUMENT_OR_THESIS_REVIEW":
      Set.of("WAIT_BETTER_ENTRY","CONDITIONAL_ACCUMULATION","AVERAGE_GRADUALLY").contains(action.action)?
      "NEXT_VALIDATED_SESSION_AND_ENTRY_RECHECK":"NEXT_COMPARABLE_RESULTS_OR_MATERIAL_DISCLOSURE",
      "recovery_criteria",criteria,"dated_company_events",datedEvents,
      "owner_research_horizon_months",constraints.known()?constraints.mandate.horizonMonths():null,
      "reassess_on",List.of("FRESH_FILING_OR_GOVERNANCE_EVENT","PRICE_ZONE_OR_EXPOSURE_CHANGE","MANDATE_OR_CASH_REVISION","EVIDENCE_EXPIRY"),
      "date_basis","EVENT_TRIGGERED");
  }

  private static Object nullable(JsonNode node){return node.isMissingNode()||node.isNull()?null:node;}

  static Map<String,Object> fields(Object... pairs){
    var result=new LinkedHashMap<String,Object>();
    for(int i=0;i<pairs.length;i+=2)result.put((String)pairs[i],pairs[i+1]);
    return result;
  }
}
