package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Batch 4: compares earlier supported decisions with the unchanged-position baseline once enough sessions have passed.
 *
 * Reads only the owner's immutable revisions and public validated closes. Writes immutable outcome rows. It never edits a
 * revision, never promotes a method, and says plainly what the comparison cannot show. A price-only comparison over
 * one horizon is a record, not evidence of skill. */
@Service
public class HeldStockOutcomeService {
  static final int HORIZON_SESSIONS=20;
  static final int MIN_SAMPLE_FOR_SUMMARY=30;
  static final String LIMITATION="Price change only, one fixed horizon, no costs, tax or slippage, one observation per decision. "+
    "A consistent result is not evidence the method works, and an inconsistent one is not proof that it fails.";
  private static final Set<String> ADD=Set.of("AVERAGE_GRADUALLY","CONDITIONAL_ACCUMULATION");
  private static final Set<String> REDUCE=Set.of("EXIT_REVIEW","REDUCE_EXPOSURE","PARTIAL_PROFIT_BOOKING");
  /** Not adding is not selling: the unchanged-position baseline cannot say whether a pause was right. */
  private static final Set<String> PAUSE=Set.of("PAUSE_ADDITIONAL_INVESTMENT");
  /** Revisions this old with holdings still unmatured are no longer retried. */
  static final int RETRY_DAYS=HORIZON_SESSIONS+60;

  private final JdbcTemplate db;
  private final ObjectMapper json;
  public HeldStockOutcomeService(JdbcTemplate db,ObjectMapper json){this.db=db;this.json=json;}

  record Close(LocalDate date,BigDecimal close) {}

  public int computeDue(){return computeDue(Instant.now());}

  int computeDue(Instant now){
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    // One revision per owner per IST day (the last), old enough that the horizon can have passed.
    var due=db.queryForList("""
      SELECT DISTINCT ON (r.user_id,(r.generated_at AT TIME ZONE 'Asia/Kolkata')::date) r.id,r.user_id,
        (r.generated_at AT TIME ZONE 'Asia/Kolkata')::date AS decided_on,r.plan::text AS plan
      FROM held_stock_decision_revisions r
      WHERE (r.generated_at AT TIME ZONE 'Asia/Kolkata')::date<=?
        AND (r.generated_at AT TIME ZONE 'Asia/Kolkata')::date>=?
        AND (SELECT count(*) FROM held_stock_decision_outcomes o WHERE o.revision_id=r.id)<
            (SELECT count(*) FROM jsonb_array_elements(r.plan->'holdings') h
              WHERE coalesce(h->>'primary_action','') NOT IN ('','INSUFFICIENT_EVIDENCE'))
      ORDER BY r.user_id,(r.generated_at AT TIME ZONE 'Asia/Kolkata')::date,r.id DESC
      LIMIT 100
      """,java.sql.Date.valueOf(today.minusDays(HORIZON_SESSIONS+8)),java.sql.Date.valueOf(today.minusDays(RETRY_DAYS)));
    int written=0;
    for(var row:due){
      UUID owner=(UUID)row.get("user_id");
      long revision=((Number)row.get("id")).longValue();
      LocalDate decided=((java.sql.Date)row.get("decided_on")).toLocalDate();
      JsonNode plan;
      try{plan=json.readTree((String)row.get("plan"));}catch(Exception e){continue;}
      var benchmark=PortfolioBenchmarkEvidence.points(db,today.minusDays(1),today,BenchmarkHistoryService.KEY,470).stream()
        .filter(PortfolioRollingPerformance.BenchmarkPoint::eligible).map(p->new Close(p.date(),p.close())).sorted(Comparator.comparing(Close::date)).toList();
      for(JsonNode h:plan.path("holdings")){
        String action=h.path("primary_action").asText();
        if("INSUFFICIENT_EVIDENCE".equals(action)||action.isBlank())continue;
        written+=outcome(owner,revision,h,action,decided,benchmark);
      }
    }
    return written;
  }

  private int outcome(UUID owner,long revision,JsonNode h,String action,LocalDate decided,List<Close> benchmark){
    long holding=h.path("holding_id").asLong();
    String direction=direction(action);
    // First eligible session strictly after the decision day: a close that could have been known when the plan was made is never the start.
    var closes=closes(h.path("instrument_id").asLong(),decided.plusDays(1));
    if(closes.size()<=HORIZON_SESSIONS)return 0;       // not enough sessions yet: try again later, record nothing
    Close start=closes.get(0),end=closes.get(HORIZON_SESSIONS);
    BigDecimal unchanged=pct(start.close(),end.close());
    BigDecimal bench=null,excess=null;
    Close b0=benchmark.stream().filter(c->!c.date().isBefore(start.date())).findFirst().orElse(null);
    Close b1=benchmark.stream().filter(c->c.date().equals(end.date())).findFirst().orElse(null);
    if(b0!=null&&b1!=null&&b0.date().equals(start.date())){bench=pct(b0.close(),b1.close());excess=unchanged.subtract(bench);}
    String consistency=switch(direction){
      case "ADD"->unchanged.signum()>0?"CONSISTENT":"INCONSISTENT";      // adding beats not adding only if the price rose
      case "REDUCE"->unchanged.signum()<0?"CONSISTENT":"INCONSISTENT";   // reducing beats holding only if the price fell
      default->"NOT_APPLICABLE";             // PAUSE_ADD and NEUTRAL: the baseline cannot judge them
    };
    int n=db.update("""
      INSERT INTO held_stock_decision_outcomes(user_id,revision_id,holding_id,horizon_sessions,primary_action,status,start_date,end_date,
        start_close,end_close,unchanged_return_pct,benchmark_return_pct,excess_pct,direction,consistency,limitation)
      VALUES(?,?,?,?,?,'MATURED',?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
      """,owner,revision,holding,HORIZON_SESSIONS,action,java.sql.Date.valueOf(start.date()),java.sql.Date.valueOf(end.date()),
      start.close(),end.close(),unchanged,bench,excess,direction,consistency,LIMITATION+(bench==null?" No matching benchmark sessions were available.":""));
    return n;
  }

  static String direction(String action){
    return ADD.contains(action)?"ADD":REDUCE.contains(action)?"REDUCE":PAUSE.contains(action)?"PAUSE_ADD":"NEUTRAL";
  }

  private List<Close> closes(long instrument,LocalDate from){
    if(instrument<=0)return List.of();
    var rows=db.queryForList("""
      SELECT (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date AS d,c.close
      FROM market_candles c
      WHERE c.instrument_id=? AND c.timeframe='1d' AND c.is_complete AND c.quality_status='PROVIDER_VALIDATED'
        AND c.adjustment_status='ADJUSTED' AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date>=?
      ORDER BY c.candle_time LIMIT ?
      """,instrument,java.sql.Date.valueOf(from),HORIZON_SESSIONS+1);
    var out=new ArrayList<Close>();
    for(var r:rows)if(r.get("d") instanceof java.sql.Date d&&r.get("close") instanceof BigDecimal c&&c.signum()>0)out.add(new Close(d.toLocalDate(),c));
    return out;
  }

  private static BigDecimal pct(BigDecimal from,BigDecimal to){
    return to.subtract(from).multiply(BigDecimal.valueOf(100)).divide(from,4,RoundingMode.HALF_UP);
  }

  /** Honest summary: counts only, and no verdict until the sample is large enough to mean anything. */
  public Map<String,Object> summary(UUID owner){
    var rows=db.queryForList("""
      SELECT CASE WHEN primary_action='PAUSE_ADDITIONAL_INVESTMENT' THEN 'PAUSE_ADD' ELSE direction END AS direction,
        CASE WHEN primary_action='PAUSE_ADDITIONAL_INVESTMENT' THEN 'NOT_APPLICABLE' ELSE consistency END AS consistency,count(*) AS n
      FROM held_stock_decision_outcomes WHERE user_id=? AND status='MATURED'
      GROUP BY 1,2 ORDER BY 1,2
      """,owner);
    int total=rows.stream().mapToInt(r->((Number)r.get("n")).intValue()).sum();
    var out=new LinkedHashMap<String,Object>();
    out.put("matured_outcomes",total);out.put("horizon_sessions",HORIZON_SESSIONS);out.put("counts",rows);
    out.put("verdict",total<MIN_SAMPLE_FOR_SUMMARY?"INSUFFICIENT_SAMPLE":"DESCRIPTIVE_ONLY");
    out.put("minimum_sample",MIN_SAMPLE_FOR_SUMMARY);out.put("return_basis","PRICE_ONLY");out.put("cost_adjusted",false);out.put("limitation",LIMITATION);
    out.put("promotion","NONE_AUTOMATIC");
    out.put("recent",db.queryForList("""
      SELECT revision_id,holding_id,primary_action,start_date,end_date,unchanged_return_pct,benchmark_return_pct,excess_pct,direction,consistency
      FROM held_stock_decision_outcomes WHERE user_id=? ORDER BY id DESC LIMIT 20
      """,owner));
    return out;
  }
}
