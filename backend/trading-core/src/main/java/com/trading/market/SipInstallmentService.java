package com.trading.market;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.time.YearMonth;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

/** Applies due SIP installments to saved holdings at official AMFI NAVs. Research record only; no orders or debits. */
@Service
public class SipInstallmentService {
  private final JdbcTemplate jdbc;
  private final TransactionTemplate tx;
  public SipInstallmentService(JdbcTemplate jdbc,TransactionTemplate tx){this.jdbc=jdbc;this.tx=tx;}

  @Scheduled(initialDelayString="${atlas.sip.initial-delay-ms:30000}",fixedDelayString="${atlas.sip.check-ms:600000}")
  public void scheduled(){try{applyDue();}catch(RuntimeException ignored){}}

  /** Applies every due installment that has an official NAV; returns the number recorded as applied. */
  public int applyDue(){
    LocalDate today=LocalDate.now(MarketCalendarService.IST);
    int applied=0;
    for(Map<String,Object> plan:jdbc.queryForList("""
        SELECT id FROM mutual_fund_sip_plans WHERE active AND next_installment_date<=? ORDER BY user_id,scheme_code""",today)){
      UUID id=(UUID)plan.get("id");
      for(int guard=0;guard<48;guard++){
        Boolean progressed=tx.execute(s->applyOne(id,today));
        if(!Boolean.TRUE.equals(progressed))break;
        applied++;
      }
    }
    return applied;
  }

  /** One installment of one plan inside a transaction; true if the schedule advanced. */
  boolean applyOne(UUID planId,LocalDate today){return applyOne(planId,today,false);}
  boolean applyOne(UUID planId,LocalDate today,boolean force){
    List<Map<String,Object>> rows=jdbc.queryForList("""
      SELECT user_id,scheme_code,scheme_name,monthly_amount,start_date,next_installment_date,
        (updated_at AT TIME ZONE 'Asia/Kolkata')::date saved_on
      FROM mutual_fund_sip_plans WHERE id=? AND active AND next_installment_date<=? FOR UPDATE""",planId,today);
    if(rows.isEmpty())return false;
    Map<String,Object> p=rows.getFirst();
    UUID user=(UUID)p.get("user_id");long code=((Number)p.get("scheme_code")).longValue();
    LocalDate due=((java.sql.Date)p.get("next_installment_date")).toLocalDate();
    LocalDate savedOn=((java.sql.Date)p.get("saved_on")).toLocalDate();
    LocalDate startDate=((java.sql.Date)p.get("start_date")).toLocalDate();
    BigDecimal amount=(BigDecimal)p.get("monthly_amount");
    LocalDate next=nextDue(due,startDate.getDayOfMonth());
    // Dates before the plan was saved are assumed to be inside the units the owner already recorded.
    if(due.isBefore(savedOn)){advance(planId,next);return true;}
    if(jdbc.queryForObject("SELECT count(*) FROM mutual_fund_sip_installments WHERE user_id=? AND scheme_code=? AND due_date=?",
        Integer.class,user,code,due)>0){advance(planId,next);return true;}
    List<Map<String,Object>> navs=jdbc.queryForList("""
      SELECT nav_date,nav FROM mutual_fund_nav WHERE scheme_code=? AND source_code='AMFI' AND nav>0
        AND nav_date>=? AND nav_date<=? ORDER BY nav_date LIMIT 1""",code,due,today);
    if(navs.isEmpty())return false; // the official NAV is not published yet; retry later
    LocalDate navDate=((java.sql.Date)navs.getFirst().get("nav_date")).toLocalDate();
    BigDecimal nav=(BigDecimal)navs.getFirst().get("nav");
    List<Map<String,Object>> held=jdbc.queryForList("""
      SELECT id,quantity,average_cost,units_changed_at,
        (units_changed_at AT TIME ZONE 'Asia/Kolkata')::date touched_on,
        COALESCE((SELECT max(applied_at) FROM mutual_fund_sip_installments i WHERE i.user_id=? AND i.scheme_code=?
          AND i.status IN ('APPLIED','REVERSED')),'-infinity'::timestamptz) last_sip
      FROM personal_holdings WHERE user_id=? AND symbol=? AND asset_type='MUTUAL_FUND' FOR UPDATE""",user,code,user,Long.toString(code));
    if(!held.isEmpty()){
      Map<String,Object> h=held.getFirst();
      java.sql.Timestamp updated=(java.sql.Timestamp)h.get("units_changed_at");
      java.sql.Timestamp lastSip=(java.sql.Timestamp)h.get("last_sip");
      LocalDate touched=((java.sql.Date)h.get("touched_on")).toLocalDate();
      boolean manual=updated.getTime()>lastSip.getTime()+5000;
      if(!force&&manual&&!touched.isBefore(due)){ // owner edited the holding on/after the due date: units already recorded
        jdbc.update("""
          INSERT INTO mutual_fund_sip_installments(user_id,plan_id,scheme_code,due_date,amount,status)
          VALUES (?,?,?,?,?,'SKIPPED_ALREADY_RECORDED') ON CONFLICT DO NOTHING""",user,planId,code,due,amount);
        advance(planId,next);return true;
      }
    }
    BigDecimal units=amount.divide(nav,3,RoundingMode.DOWN);
    if(units.signum()<=0){advance(planId,next);return true;}
    BigDecimal invested=units.multiply(nav);
    BigDecimal prevQty=null,prevAvg=null;
    if(held.isEmpty()){
      jdbc.update("""
        INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost,last_price,price_as_of,notes,price_source)
        SELECT ?,?,'MUTUAL_FUND',?,?,n.nav,n.nav_date::timestamp AT TIME ZONE 'Asia/Kolkata',left(s.scheme_name,500),'AMFI_NAV'
        FROM mutual_fund_schemes s JOIN LATERAL (SELECT nav,nav_date FROM mutual_fund_nav WHERE scheme_code=s.scheme_code
          AND source_code='AMFI' AND nav>0 AND nav_date<=? ORDER BY nav_date DESC LIMIT 1) n ON true WHERE s.scheme_code=?""",
        user,Long.toString(code),units,nav,today,code);
    }else{
      Map<String,Object> h=held.getFirst();
      BigDecimal q=(BigDecimal)h.get("quantity"),avg=(BigDecimal)h.get("average_cost");
      prevQty=q;prevAvg=avg;
      BigDecimal newQty=q.add(units);
      BigDecimal newAvg=q.multiply(avg).add(invested).divide(newQty,6,RoundingMode.HALF_UP);
      jdbc.update("UPDATE personal_holdings SET quantity=?,average_cost=?,units_changed_at=now(),updated_at=now() WHERE id=?",newQty,newAvg,h.get("id"));
    }
    jdbc.update("""
      INSERT INTO mutual_fund_sip_installments(user_id,plan_id,scheme_code,due_date,nav_date,nav,amount,units,prev_quantity,prev_average_cost,status)
      VALUES (?,?,?,?,?,?,?,?,?,?,'APPLIED')""",user,planId,code,due,navDate,nav,invested.setScale(2,RoundingMode.HALF_UP),units,prevQty,prevAvg);
    advance(planId,next);
    return true;
  }

  /** Reverses an applied installment, restoring quantity and weighted average cost. */
  public boolean reverse(UUID user,UUID installment){
    return Boolean.TRUE.equals(tx.execute(s->{
      List<Map<String,Object>> r=jdbc.queryForList("""
        SELECT scheme_code,units,amount,prev_quantity,prev_average_cost FROM mutual_fund_sip_installments WHERE id=? AND user_id=? AND status='APPLIED' FOR UPDATE""",installment,user);
      if(r.isEmpty())return false;
      long code=((Number)r.getFirst().get("scheme_code")).longValue();
      BigDecimal units=(BigDecimal)r.getFirst().get("units"),amount=(BigDecimal)r.getFirst().get("amount");
      List<Map<String,Object>> h=jdbc.queryForList("SELECT id,quantity,average_cost FROM personal_holdings WHERE user_id=? AND symbol=? AND asset_type='MUTUAL_FUND' FOR UPDATE",user,Long.toString(code));
      if(!h.isEmpty()){
        BigDecimal q=(BigDecimal)h.getFirst().get("quantity"),avg=(BigDecimal)h.getFirst().get("average_cost");
        BigDecimal left=q.subtract(units);
        if(left.signum()<=0)jdbc.update("DELETE FROM personal_holdings WHERE id=?",h.getFirst().get("id"));
        else{
          BigDecimal pq=(BigDecimal)r.getFirst().get("prev_quantity"),pa=(BigDecimal)r.getFirst().get("prev_average_cost");
          // Exact restore when nothing changed since; otherwise remove this installment arithmetically.
          BigDecimal restored=pq!=null&&pa!=null&&pq.add(units).compareTo(q)==0?pa
            :q.multiply(avg).subtract(amount).max(BigDecimal.ZERO).divide(left,6,RoundingMode.HALF_UP);
          jdbc.update("UPDATE personal_holdings SET quantity=?,average_cost=?,units_changed_at=now(),updated_at=now() WHERE id=?",left,restored,h.getFirst().get("id"));
        }
      }
      jdbc.update("UPDATE mutual_fund_sip_installments SET status='REVERSED',applied_at=now() WHERE id=?",installment);
      return true;
    }));
  }

  /** Owner override for an installment skipped as already recorded. */
  public boolean applySkipped(UUID user,UUID installment){
    return Boolean.TRUE.equals(tx.execute(s->{
      List<Map<String,Object>> r=jdbc.queryForList("SELECT plan_id,scheme_code,due_date,amount FROM mutual_fund_sip_installments WHERE id=? AND user_id=? AND status='SKIPPED_ALREADY_RECORDED' FOR UPDATE",installment,user);
      if(r.isEmpty())return false;
      long code=((Number)r.getFirst().get("scheme_code")).longValue();
      LocalDate due=((java.sql.Date)r.getFirst().get("due_date")).toLocalDate(),today=LocalDate.now(MarketCalendarService.IST);
      if(jdbc.queryForObject("SELECT count(*) FROM mutual_fund_nav WHERE scheme_code=? AND source_code='AMFI' AND nav>0 AND nav_date>=? AND nav_date<=?",Integer.class,code,due,today)==0)return false;
      BigDecimal amount=(BigDecimal)r.getFirst().get("amount");
      jdbc.update("DELETE FROM mutual_fund_sip_installments WHERE id=?",installment);
      // Reuse the booking path with a temporary one-shot plan view: restore the schedule afterwards.
      UUID plan=(UUID)r.getFirst().get("plan_id");
      if(plan==null)return false;
      List<Map<String,Object>> pl=jdbc.queryForList("SELECT next_installment_date,monthly_amount,active FROM mutual_fund_sip_plans WHERE id=? FOR UPDATE",plan);
      if(pl.isEmpty())return false;
      Object keepNext=pl.getFirst().get("next_installment_date"),keepAmount=pl.getFirst().get("monthly_amount"),keepActive=pl.getFirst().get("active");
      jdbc.update("UPDATE mutual_fund_sip_plans SET next_installment_date=?,monthly_amount=?,active=true WHERE id=?",java.sql.Date.valueOf(due),amount,plan);
      boolean done=applyOne(plan,today,true);
      jdbc.update("UPDATE mutual_fund_sip_plans SET next_installment_date=?,monthly_amount=?,active=? WHERE id=?",keepNext,keepAmount,keepActive,plan);
      return done;
    }));
  }

  /**
   * Builds the holding from the SIP's own history: one installment per month from the start date, each at the
   * official NAV of its due date (or the next published NAV). An existing holding is only replaced on request.
   */
  public Map<String,Object> backfill(UUID user,UUID planId,boolean replace){
    return tx.execute(s->{
      LocalDate today=LocalDate.now(MarketCalendarService.IST);
      List<Map<String,Object>> rows=jdbc.queryForList("SELECT scheme_code,monthly_amount,start_date FROM mutual_fund_sip_plans WHERE id=? AND user_id=? FOR UPDATE",planId,user);
      if(rows.isEmpty())return Map.<String,Object>of("status","PLAN_NOT_FOUND");
      long code=((Number)rows.getFirst().get("scheme_code")).longValue();
      BigDecimal amount=(BigDecimal)rows.getFirst().get("monthly_amount");
      LocalDate start=((java.sql.Date)rows.getFirst().get("start_date")).toLocalDate();
      if(start.isAfter(today))return Map.<String,Object>of("status","NOT_STARTED");
      TreeMap<LocalDate,BigDecimal> navs=new TreeMap<>();
      for(Map<String,Object> n:jdbc.queryForList("SELECT nav_date,nav FROM mutual_fund_nav WHERE scheme_code=? AND source_code='AMFI' AND nav>0 AND nav_date>=? AND nav_date<=? ORDER BY nav_date",code,start,today))
        navs.put(((java.sql.Date)n.get("nav_date")).toLocalDate(),(BigDecimal)n.get("nav"));
      List<Object[]> built=new ArrayList<>();
      BigDecimal units=BigDecimal.ZERO,invested=BigDecimal.ZERO;
      LocalDate due=start;int guard=0;
      while(!due.isAfter(today)&&guard++<400){
        Map.Entry<LocalDate,BigDecimal> e=navs.ceilingEntry(due);
        if(e==null)break; // official NAV not published yet: the scheduler completes it later
        BigDecimal u=amount.divide(e.getValue(),3,RoundingMode.DOWN);
        if(u.signum()>0){BigDecimal cost=u.multiply(e.getValue());units=units.add(u);invested=invested.add(cost);
          built.add(new Object[]{due,e.getKey(),e.getValue(),cost.setScale(2,RoundingMode.HALF_UP),u});}
        due=nextDue(due,start.getDayOfMonth());
      }
      if(built.isEmpty())return Map.<String,Object>of("status","NO_NAV");
      BigDecimal average=invested.divide(units,6,RoundingMode.HALF_UP);
      Map<String,Object> result=new LinkedHashMap<>();
      result.put("installments",built.size());result.put("units",units);result.put("average_cost",average);
      result.put("invested",invested.setScale(2,RoundingMode.HALF_UP));result.put("first_due_date",start);
      boolean holds=jdbc.queryForObject("SELECT count(*) FROM personal_holdings WHERE user_id=? AND symbol=? AND asset_type='MUTUAL_FUND'",Integer.class,user,Long.toString(code))>0;
      if(holds&&!replace){result.put("status","HOLDING_KEPT");return result;}
      jdbc.update("DELETE FROM mutual_fund_sip_installments WHERE user_id=? AND scheme_code=?",user,code);
      for(Object[] b:built)jdbc.update("""
        INSERT INTO mutual_fund_sip_installments(user_id,plan_id,scheme_code,due_date,nav_date,nav,amount,units,status)
        VALUES (?,?,?,?,?,?,?,?,'APPLIED')""",user,planId,code,b[0],b[1],b[2],b[3],b[4]);
      jdbc.update("""
        INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost,last_price,previous_close,price_as_of,notes,price_source)
        SELECT ?,?,'MUTUAL_FUND',?,?,n.nav,n.previous_nav,n.nav_date::timestamp AT TIME ZONE 'Asia/Kolkata',left(s.scheme_name,500),'AMFI_NAV'
        FROM mutual_fund_schemes s JOIN LATERAL (
          SELECT nav,nav_date,lead(nav) OVER (ORDER BY nav_date DESC) previous_nav FROM mutual_fund_nav
          WHERE scheme_code=s.scheme_code AND source_code='AMFI' AND nav>0 AND nav_date<=? ORDER BY nav_date DESC LIMIT 1) n ON true
        WHERE s.scheme_code=?
        ON CONFLICT(user_id,symbol,asset_type) DO UPDATE SET quantity=EXCLUDED.quantity,average_cost=EXCLUDED.average_cost,
          last_price=EXCLUDED.last_price,previous_close=EXCLUDED.previous_close,price_as_of=EXCLUDED.price_as_of,
          price_source=EXCLUDED.price_source,updated_at=now(),units_changed_at=now()""",
        user,Long.toString(code),units,average,today,code);
      // Next installment is the first due date after the last one recorded; keep the plan's saved date at its start so a
      // still-unpublished NAV is recorded later instead of being skipped as pre-existing.
      jdbc.update("UPDATE mutual_fund_sip_plans SET next_installment_date=?,updated_at=?::date::timestamptz WHERE id=?",due,start,planId);
      result.put("status","BUILT");result.put("next_installment_date",due);
      return result;
    });
  }

  static LocalDate nextDue(LocalDate due,int anchorDay){
    YearMonth m=YearMonth.from(due).plusMonths(1);
    return m.atDay(Math.min(anchorDay,m.lengthOfMonth()));
  }
  private void advance(UUID plan,LocalDate next){
    jdbc.update("UPDATE mutual_fund_sip_plans SET next_installment_date=? WHERE id=?",next,plan);
  }
}
