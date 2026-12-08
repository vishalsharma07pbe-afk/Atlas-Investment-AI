package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.*;

/** Conditional cash-only runway for existing no-sale concentration alternatives.
 * Each row is an independent hypothetical scenario, not an instruction or a
 * complete household forecast. No future income or sale credits are inferred. */
final class PortfolioContributionFunding {
  private PortfolioContributionFunding(){}
  static final String VERSION="OWNER-CONTRIBUTION-FUNDING-1";
  private static final BigDecimal ZERO=BigDecimal.ZERO;
  private static final List<Integer> HORIZONS=List.of(6,12,24,36);
  private static final BigDecimal STRESS=new BigDecimal("0.01");
  record Scenario(String kind,int months,int hypotheticalNewIdentities,
      BigDecimal monthlySipCommitment,BigDecimal monthlyAdditionalContribution,
      BigDecimal monthlyStressCharge,BigDecimal monthlyCashRequired,
      BigDecimal totalCashRequired,BigDecimal additionalFundingRequired,
      int fullyFundedMonths,boolean meetsIllustrativeLimits){}
  static Map<String,Object> assess(JsonNode research,JsonNode manual,
      CapitalMandate mandate,PortfolioCashReconciliation.Result cash,java.time.Instant reviewTime,
      java.time.Instant now){
    var out=new LinkedHashMap<String,Object>();
    out.put("methodology",VERSION);
    out.put("scope","OWNER_LOCAL_RESEARCH_ONLY");
    out.put("notice","Cash-only illustrations for continuing one monthly installment per recorded active SIP and independent no-sale concentration scenarios. Existing SIP amounts and hypothetical contributions are assumed unchanged. No new income, returns, sale proceeds, interest, or other household spending is assumed. Additional funding is a scenario shortfall, not an affordability forecast or investment instruction. The new contribution cost stress is illustrative 100 basis points; existing SIP installment is the recorded gross cash amount. The horizon extends beyond current cash confirmation and does not authorize future allocations.");
    out.put("scenarios",List.of());
    var day=now.atZone(MarketCalendarService.IST).toLocalDate();
    if(!cash.usable()||!mandate.valid(day)||reviewTime.isAfter(now)||reviewTime.isBefore(now.minusSeconds(600))){
      out.put("status","CURRENT_OWNER_EVIDENCE_REQUIRED");return out;
    }
    var budget=manual.path("nextInstallmentBudget");
    Long reserve=OwnerCapitalService.nextInstallmentReserve(budget);
    BigDecimal sip=money(budget.path("installmentTotal"));
    if(reserve==null||sip==null){
      out.put("status","SIP_SCHEDULE_EVIDENCE_REQUIRED");return out;
    }
    BigDecimal headroom=BigDecimal.valueOf(cash.availableCash()).subtract(BigDecimal.valueOf(mandate.reserve()));
    BigDecimal available=headroom.max(ZERO);
    BigDecimal reserveGap=headroom.negate().max(ZERO);
    out.put("cashAfterReserve",available);
    out.put("reserveShortfall",reserveGap);
    List<Scenario> rows=new ArrayList<>();
    for(int months:HORIZONS)rows.add(scenario("CONTINUE_RECORDED_SIPS",months,0,sip,ZERO,available,reserveGap,false));
    String coverage=research.path("status").asText("UNAVAILABLE");
    if("MONTHLY_ILLUSTRATIONS_AVAILABLE".equals(coverage)){
      JsonNode plans=research.path("plans");
      List<Scenario> candidates=new ArrayList<>();
      Set<String> seen=new HashSet<>();
      boolean valid=plans.isArray()&&!plans.isEmpty()&&plans.size()<=12;
      if(valid)for(JsonNode plan:plans){
        String kind=plan.path("kind").asText();
        int months=plan.path("months").asInt(-1),count=plan.path("hypotheticalNewIdentities").asInt(-1);
        BigDecimal monthly=money(plan.path("monthlyContribution")),total=money(plan.path("totalContribution"));
        if(!HORIZONS.contains(months)||!("EXISTING_IDENTITY_EQUALIZATION".equals(kind)&&count==0||
            "NEW_DISTINCT_IDENTITIES".equals(kind)&&(count==5||count==10))||
            monthly==null||monthly.signum()<=0||total==null||
            total.compareTo(monthly.multiply(BigDecimal.valueOf(months)))!=0||
            !plan.path("meetsIllustrativeLimits").isBoolean()||!seen.add(kind+":"+months+":"+count)){
          valid=false;break;
        }
        candidates.add(scenario(kind,months,count,sip,monthly,available,reserveGap,
          plan.path("meetsIllustrativeLimits").asBoolean()));
      }
      if(valid)rows.addAll(candidates);else coverage="INVALID_CONTRIBUTION_EVIDENCE";
    }
    out.put("status","CONDITIONAL_CASH_RUNWAY_AVAILABLE");
    out.put("contributionCoverage",coverage);
    out.put("scenarios",List.copyOf(rows));
    return out;
  }
  private static Scenario scenario(String kind,int months,int count,BigDecimal sip,BigDecimal addition,
      BigDecimal available,BigDecimal reserveGap,boolean limits){
    BigDecimal fee=addition.multiply(STRESS).setScale(2,RoundingMode.CEILING);
    BigDecimal monthly=sip.add(addition).add(fee);
    BigDecimal total=monthly.multiply(BigDecimal.valueOf(months));
    int funded=monthly.signum()==0?months:
        available.divide(monthly,0,RoundingMode.DOWN).min(BigDecimal.valueOf(months)).intValueExact();
    if(reserveGap.signum()>0)funded=0;
    return new Scenario(kind,months,count,sip,addition,fee,monthly,total,
        total.subtract(available).max(ZERO).add(reserveGap),funded,limits);
  }
  private static BigDecimal money(JsonNode v){
    if(!v.isNumber()||!Double.isFinite(v.asDouble()))return null;
    var n=v.decimalValue();
    return n.signum()>=0&&n.compareTo(new BigDecimal("100000000000000"))<=0?n:null;
  }
}
