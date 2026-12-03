package com.trading.market;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;

/** Owner-local, same-cash comparisons for recorded installments. */
final class PortfolioSipComparison {
  private static final int MONTHS=12, LIMIT=15;
  private static final BigDecimal DUTY=new BigDecimal("0.00005");
  private static final LocalDate DUTY_EFFECTIVE=LocalDate.of(2020,7,1);
  private static final Set<String> VALID_CATEGORY_SUFFIX=Set.of("large cap fund","mid cap fund","small cap fund","flexi cap fund","index funds");
  private static final String METHOD="MATCHED-AMFI-SIP-REPLAY-1";
  private PortfolioSipComparison(){}

  record Mark(BigDecimal continuing,BigDecimal redirecting){}
  record Replay(String firstPurchase,String lastValuation,BigDecimal continuingValue,BigDecimal redirectingValue,
                BigDecimal cashValue,BigDecimal modeledPurchaseDuty){}

  static String revision(JdbcTemplate jdbc,UUID owner) {
    return jdbc.queryForObject("""
        SELECT md5(coalesce(string_agg(concat_ws(':',id,active,monthly_amount,next_installment_date,updated_at),',' ORDER BY id),''))
        FROM (SELECT id,active,monthly_amount,next_installment_date,updated_at FROM mutual_fund_sip_plans
          WHERE user_id=? AND active ORDER BY id LIMIT 16) recorded
        """,String.class,owner);
  }

  static Map<String,Object> collect(JdbcTemplate jdbc,UUID owner,LocalDate today,Map<String,Object> review,ObjectMapper json) {
    var plans=jdbc.queryForList("""
        SELECT p.scheme_code,p.scheme_name,p.monthly_amount,p.next_installment_date,
          s.isin_growth,s.category,s.amfi_plan,s.amfi_option,s.amfi_metadata_date
        FROM mutual_fund_sip_plans p LEFT JOIN mutual_fund_schemes s ON s.scheme_code=p.scheme_code
        WHERE p.user_id=? AND p.active ORDER BY p.next_installment_date,p.scheme_code LIMIT 16
        """,owner);
    if(plans.size()>LIMIT)return Map.of("status","SIP_LIMIT_EXCEEDED","items",List.of());
    if(plans.isEmpty())return Map.of("status","NO_ACTIVE_RECORDED_SIPS","items",List.of());
    var comparisons=json.valueToTree(review.get("opportunity_context")).path("matched_comparisons");
    List<Map<String,Object>> items=new ArrayList<>();
    for(var plan:plans) {
      long code=((Number)plan.get("scheme_code")).longValue();
      LocalDate next=((java.sql.Date)plan.get("next_installment_date")).toLocalDate();
      BigDecimal monthly=(BigDecimal)plan.get("monthly_amount");
      var item=new LinkedHashMap<String,Object>();
      item.put("scheme_code",code);item.put("scheme_name",plan.get("scheme_name"));item.put("next_installment",next);
      item.put("monthly_installment",monthly);item.put("twelve_installments",monthly.multiply(BigDecimal.valueOf(MONTHS)));
      item.put("status","NO_MATCHED_OFFICIAL_REDIRECT_REPLAY");
      if(next.isBefore(today)||next.isAfter(today.plusDays(45)))item.put("status","SCHEDULE_CONFIRMATION_REQUIRED");
      else if(exact(plan,today))for(var comparison:comparisons) {
        String target=comparison.path("alternative_identity").asText();
        if(!"MUTUAL_FUND".equals(comparison.path("asset_type").asText())||
            !"157_MATCHED_WEEKLY_NAV_CAGR_AND_DRAWDOWN".equals(comparison.path("basis").asText())||
            !Long.toString(code).equals(comparison.path("holding_identity").asText())||!target.matches("[1-9][0-9]{5,8}")) continue;
        var candidates=jdbc.queryForList("""
            SELECT scheme_name,isin_growth,category,amfi_plan,amfi_option,amfi_metadata_date
            FROM mutual_fund_schemes WHERE scheme_code=?
            """,Long.parseLong(target));
        if(candidates.isEmpty())continue;
        var candidate=candidates.getFirst();
        if(!exact(candidate,today)||!Objects.equals(plan.get("category"),candidate.get("category"))||
            Objects.equals(plan.get("isin_growth"),candidate.get("isin_growth")))continue;
        var marks=new TreeMap<LocalDate,Mark>();
        jdbc.query("""
            SELECT a.nav_date,a.nav AS continuing,b.nav AS redirecting FROM mutual_fund_nav a
            JOIN mutual_fund_nav b ON b.nav_date=a.nav_date AND b.scheme_code=? AND b.source_code='AMFI' AND b.nav>0
            WHERE a.scheme_code=? AND a.source_code='AMFI' AND a.nav>0 AND a.nav_date BETWEEN ? AND ?
            """,row->{marks.put(row.getDate("nav_date").toLocalDate(),
                new Mark(row.getBigDecimal("continuing"),row.getBigDecimal("redirecting")));},
            Long.parseLong(target),code,next.minusMonths(MONTHS),today);
        Replay replay=replay(monthly,next,today,marks);
        if(replay==null)continue;
        item.put("status","MATCHED_OFFICIAL_NAV_REPLAY");item.put("redirect_scheme_code",Long.parseLong(target));
        item.put("redirect_scheme_name",candidate.get("scheme_name"));item.put("historical_replay",replay);
        break;
      }
      items.add(item);
    }
    return Map.of("status","RECORDED_SIP_ALTERNATIVES","methodology",METHOD,"items",items,
        "stamp_duty_source","https://portal.amfiindia.com/spages/9146.pdf#page=80");
  }

  private static boolean exact(Map<String,Object> row,LocalDate today) {
    return "DIRECT".equals(row.get("amfi_plan"))&&"GROWTH".equals(row.get("amfi_option"))&&
        row.get("isin_growth") instanceof String isin&&isin.matches("INF[A-Z0-9]{8}[0-9]")&&
        row.get("category") instanceof String category&&VALID_CATEGORY_SUFFIX.stream().anyMatch(s->
            category.toLowerCase(Locale.ROOT).endsWith(" - "+s+")"))&&
        row.get("amfi_metadata_date") instanceof java.sql.Date date&&
        !date.toLocalDate().isAfter(today)&&!date.toLocalDate().isBefore(today.minusDays(31));
  }

  static Replay replay(BigDecimal payment,LocalDate next,LocalDate today,NavigableMap<LocalDate,Mark> marks) {
    if(marks.isEmpty()||marks.lastKey().isBefore(today.minusDays(7))||marks.lastKey().isAfter(today))return null;
    BigDecimal duty=payment.multiply(DUTY),net=payment.subtract(duty);
    BigDecimal a=BigDecimal.ZERO,b=BigDecimal.ZERO;
    LocalDate first=null;
    for(int i=MONTHS;i>0;i--) {
      var month=YearMonth.from(next).minusMonths(i);
      var anchor=month.atDay(Math.min(next.getDayOfMonth(),month.lengthOfMonth()));
      var mark=marks.ceilingEntry(anchor);
      if(anchor.isBefore(DUTY_EFFECTIVE)||mark==null||mark.getKey().isAfter(anchor.plusDays(7))||
          !mark.getKey().isBefore(marks.lastKey()))return null;
      if(first==null)first=mark.getKey();
      a=a.add(net.divide(mark.getValue().continuing(),MathContext.DECIMAL128));
      b=b.add(net.divide(mark.getValue().redirecting(),MathContext.DECIMAL128));
    }
    var last=marks.lastEntry();
    return new Replay(first.toString(),last.getKey().toString(),currency(a.multiply(last.getValue().continuing())),
        currency(b.multiply(last.getValue().redirecting())),currency(payment.multiply(BigDecimal.valueOf(MONTHS))),
        currency(duty.multiply(BigDecimal.valueOf(MONTHS))));
  }

  private static BigDecimal currency(BigDecimal cash){return cash.setScale(2,RoundingMode.HALF_UP);}
}
