package com.trading.market;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.sql.Timestamp;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/** Batch 4: unattended, owner-local monitoring of existing equity holdings.
 *
 * Runs from the existing server scheduler, so it needs no browser. It reads only the owner's immutable decision
 * revisions (written by HeldStockDecisionService), compares each new revision with the one before, and turns real
 * changes into persistent, deduplicated events. State lives in the database, so a restart repeats nothing.
 * Reuses user_notification_history and its read state for delivery. Makes no network call and no broker call. */
@Service
public class HeldStockAutomationService {
  static final Duration VALIDITY=Duration.ofMinutes(8);          // same validity the decision service gives a plan
  static final Duration PENDING_EXPIRY=Duration.ofHours(48);
  static final Duration ACK_COOLDOWN=Duration.ofDays(7);
  static final Duration URGENT_FLAP_WINDOW=Duration.ofHours(6);
  static final Duration STALE_AFTER=Duration.ofMinutes(45);
  static final int OUTAGE_AFTER_FAILURES=3;
  static final int MAX_REVISIONS_PER_RUN=50;
  static final String SOURCE="ATLAS_HELD_STOCK_AUTOMATION";

  private final JdbcTemplate db;
  private final ObjectMapper json;
  private final TransactionTemplate tx;
  private final int briefingHour;

  public HeldStockAutomationService(JdbcTemplate db,ObjectMapper json,PlatformTransactionManager manager,
      @Value("${atlas.automation.briefing-hour-ist:18}") int briefingHour){
    this.db=db;this.json=json;this.tx=new TransactionTemplate(manager);this.briefingHour=Math.max(0,Math.min(23,briefingHour));
  }

  /** Scheduler entry. Independent owners continue if one fails. */
  public int runDue(){return runDue(Instant.now());}

  int runDue(Instant now){
    var owners=db.queryForList("""
      SELECT u.id FROM atlas_users u
      LEFT JOIN held_stock_automation_state s ON s.user_id=u.id
      WHERE EXISTS(SELECT 1 FROM held_stock_decision_revisions r WHERE r.user_id=u.id)
        AND (s.next_attempt_at IS NULL OR s.next_attempt_at<=?)
      ORDER BY s.last_run_at NULLS FIRST,u.id LIMIT 10
      """,UUID.class,Timestamp.from(now));
    int processed=0;
    for(UUID owner:owners){
      try{process(owner,now);processed++;}
      catch(RuntimeException ex){fail(owner,now,ex);}
    }
    return processed;
  }

  // ---------------------------------------------------------------- one owner

  record Revision(long id,Instant generated,Instant checked,String inputs,JsonNode plan) {}

  void process(UUID owner,Instant now){
    db.update("INSERT INTO held_stock_automation_state(user_id) VALUES(?) ON CONFLICT DO NOTHING",owner);
    Long processed=db.queryForObject("SELECT last_processed_revision FROM held_stock_automation_state WHERE user_id=?",Long.class,owner);
    Revision latest=revisions(owner,"ORDER BY id DESC LIMIT 1").stream().findFirst().orElse(null);
    if(latest==null)return;
    var prefs=preferences(owner);
    boolean fresh=!latest.checked().isAfter(now)&&Duration.between(latest.checked(),now).compareTo(VALIDITY)<=0&&sameDay(latest.checked(),now);
    int holdings=latest.plan().path("holdings").size();

    tx.executeWithoutResult(status->{
      db.queryForObject("SELECT id FROM atlas_users WHERE id=? FOR UPDATE",UUID.class,owner);
      Long again=db.queryForObject("SELECT last_processed_revision FROM held_stock_automation_state WHERE user_id=?",Long.class,owner);
      var created=new ArrayList<Long>();
      if(again==null){
        // First sight of this owner's history is a baseline. Nothing in it is a change.
      }else if(latest.id()>again){
        Revision before=revisions(owner,"AND id=?",again).stream().findFirst().orElse(null);
        var next=revisions(owner,"AND id>? ORDER BY id LIMIT "+MAX_REVISIONS_PER_RUN,again);
        Revision last=before;
        for(Revision r:next){
          if(last!=null)for(var c:HeldStockChangeDetector.detect(last.plan(),r.plan()))
            register(owner,last,r,c,now,fresh&&r.id()==latest.id(),created);
          last=r;
        }
        // Bounded catch-up: continue from where we stopped; the rest is handled by the next run.
        if(last!=null)setProcessed(owner,last.id(),now);
      }
      if(again==null)setProcessed(owner,latest.id(),now);
      Long nowProcessed=db.queryForObject("SELECT last_processed_revision FROM held_stock_automation_state WHERE user_id=?",Long.class,owner);
      if(nowProcessed!=null&&nowProcessed==latest.id()){
        promotePending(owner,latest,fresh,now);
        zones(owner,latest,fresh,now,created);
        expire(owner,now);
      }
      assignGroups(owner,holdings,now);
      deliverUrgent(owner,prefs,now);
      health(owner,latest,now);
      briefings(owner,prefs,holdings,now);
      db.update("UPDATE held_stock_automation_state SET last_run_at=?,last_success_at=?,consecutive_failures=0,next_attempt_at=NULL,last_error_class=NULL WHERE user_id=?",
        Timestamp.from(now),Timestamp.from(now),owner);
    });
  }

  private void setProcessed(UUID owner,long revision,Instant now){
    db.update("UPDATE held_stock_automation_state SET last_processed_revision=? WHERE user_id=?",revision,owner);
  }

  /** Provider or database failure: back off, remember only the class, never private content. */
  private void fail(UUID owner,Instant now,RuntimeException ex){
    int failures=Optional.ofNullable(db.queryForObject("SELECT consecutive_failures FROM held_stock_automation_state WHERE user_id=?",Integer.class,owner)).orElse(0)+1;
    long minutes=Math.min(360,1L<<Math.min(failures,9));
    db.update("""
      INSERT INTO held_stock_automation_state(user_id,last_run_at,consecutive_failures,next_attempt_at,last_error_class)
      VALUES(?,?,?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET last_run_at=EXCLUDED.last_run_at,consecutive_failures=EXCLUDED.consecutive_failures,
        next_attempt_at=EXCLUDED.next_attempt_at,last_error_class=EXCLUDED.last_error_class
      """,owner,Timestamp.from(now),failures,Timestamp.from(now.plus(Duration.ofMinutes(minutes))),ex.getClass().getSimpleName());
    if(failures>=OUTAGE_AFTER_FAILURES)try{tx.executeWithoutResult(s->setHealth(owner,"OUTAGE",now));}catch(RuntimeException ignored){}
  }

  // ---------------------------------------------------------------- events

  private void register(UUID owner,Revision from,Revision to,HeldStockChangeDetector.Change c,Instant now,boolean freshNow,List<Long> created){
    String dedupe=("chg:"+c.identity()+":"+c.kind()+":"+c.signature().substring(0,24));
    boolean info="INFO".equals(c.severity());
    // Evidence gate: an actionable event needs a fresh plan and current price evidence, otherwise it waits for revalidation.
    boolean gated=!info&&!(freshNow&&currentPrice(to.plan(),c.holdingId())&&reliable(to.plan(),c.holdingId()));
    String state=gated?"PENDING_REVALIDATION":"OPEN";
    var summary=new LinkedHashMap<String,Object>();
    summary.put("symbol",c.symbol());summary.put("kind_label",HeldStockChangeDetector.label(c.kind()));
    summary.put("what_changed",c.what());summary.put("why_it_matters",c.why());summary.put("review_next",c.next());
    summary.put("evidence_references",c.evidence());summary.put("from_action",c.fromAction());summary.put("to_action",c.toAction());
    summary.put("sector_key",c.sectorKey());summary.put("revision_from",from.id());summary.put("revision_to",to.id());
    // A stance that swings back before anyone was told about the first move cancels it. Neither side is delivered.
    if(HeldStockChangeDetector.DECISION_CHANGE.equals(c.kind())&&cancelsEarlier(owner,c)){
      return;
    }
    Long id=insertEvent(owner,c.holdingId(),c.identity(),c.kind(),c.severity(),c.signature(),dedupe,from.id(),to.id(),now,summary,state);
    if(id==null)return;                                  // already recorded: persistent deduplication
    created.add(id);
    supersede(owner,c.identity(),c.kind(),id);
  }

  private boolean cancelsEarlier(UUID owner,HeldStockChangeDetector.Change c){
    int n=db.update("""
      UPDATE held_stock_change_events SET state='EXPIRED',recovered_at=now()
      WHERE user_id=? AND identity_key=? AND kind=? AND notified_at IS NULL AND state IN ('OPEN','PENDING_REVALIDATION')
        AND summary->>'from_action'=? AND summary->>'to_action'=?
      """,owner,c.identity(),c.kind(),c.toAction(),c.fromAction());
    return n>0;
  }

  private Long insertEvent(UUID owner,long holding,String identity,String kind,String severity,String signature,String dedupe,
                           Long from,long to,Instant now,Map<String,Object> summary,String state){
    var ids=db.queryForList("""
      INSERT INTO held_stock_change_events(user_id,holding_id,identity_key,kind,severity,signature,dedupe_key,from_revision,to_revision,
        detected_at,summary,state)
      VALUES(?,?,?,?,?,?,?,?,?,?,?::jsonb,?) ON CONFLICT(user_id,dedupe_key) DO NOTHING RETURNING id
      """,Long.class,owner,holding,identity,kind,severity,signature,dedupe,from,to,Timestamp.from(now),encode(summary),state);
    return ids.isEmpty()?null:ids.get(0);
  }

  /** A newer event for the same holding and kind replaces the earlier open one. History stays. */
  private void supersede(UUID owner,String identity,String kind,long newId){
    db.update("""
      UPDATE held_stock_change_events SET state='SUPERSEDED',superseded_by=?
      WHERE user_id=? AND identity_key=? AND kind=? AND id<>? AND state IN ('OPEN','PENDING_REVALIDATION')
      """,newId,owner,identity,kind,newId);
  }

  /** A held-back event goes live only if the latest plan is fresh and still shows the same stance. */
  private void promotePending(UUID owner,Revision latest,boolean fresh,Instant now){
    var pending=db.queryForList("""
      SELECT id,holding_id,kind,identity_key,detected_at,summary->>'to_action' AS to_action
      FROM held_stock_change_events WHERE user_id=? AND state='PENDING_REVALIDATION' ORDER BY id
      """,owner);
    for(var row:pending){
      long id=((Number)row.get("id")).longValue(),holding=((Number)row.get("holding_id")).longValue();
      JsonNode h=holding(latest.plan(),holding);
      boolean standing=h!=null&&(row.get("to_action")==null||row.get("to_action").equals(h.path("primary_action").asText()));
      if(!standing){db.update("UPDATE held_stock_change_events SET state='EXPIRED',recovered_at=? WHERE id=?",Timestamp.from(now),id);continue;}
      if(fresh&&currentPrice(latest.plan(),holding)&&reliable(latest.plan(),holding))
        db.update("UPDATE held_stock_change_events SET state='OPEN' WHERE id=?",id);
    }
  }

  private void expire(UUID owner,Instant now){
    db.update("UPDATE held_stock_change_events SET state='EXPIRED' WHERE user_id=? AND state='PENDING_REVALIDATION' AND detected_at<?",
      owner,Timestamp.from(now.minus(PENDING_EXPIRY)));
  }

  // ---------------------------------------------------------------- price zones

  private void zones(UUID owner,Revision latest,boolean fresh,Instant now,List<Long> created){
    // A stale plan or stale price advances nothing, so a crossing is never counted from an old quote.
    if(!fresh)return;
    for(JsonNode h:latest.plan().path("holdings")){
      long holding=h.path("holding_id").asLong();
      if(!currentPrice(latest.plan(),holding))continue;
      BigDecimal mark=num(h.path("position").path("verified_mark_inr"));
      JsonNode pricePlan=h.path("price_plan");
      if(mark==null||!pricePlan.isObject())continue;
      String identity=HeldStockChangeDetector.identity(h);
      for(HeldStockZones.Zone zone:HeldStockZones.Zone.values()){
        var bounds=HeldStockZones.bounds(pricePlan,zone);
        var rows=db.queryForList("SELECT side,cooldown_until FROM held_stock_zone_states WHERE user_id=? AND identity_key=? AND zone=?",
          owner,identity,zone.name());
        if(bounds==null){if(!rows.isEmpty())db.update("DELETE FROM held_stock_zone_states WHERE user_id=? AND identity_key=? AND zone=?",owner,identity,zone.name());continue;}
        HeldStockZones.State prior=rows.isEmpty()?null:new HeldStockZones.State(HeldStockZones.Side.valueOf((String)rows.get(0).get("side")),
          rows.get(0).get("cooldown_until")==null?null:((Timestamp)rows.get(0).get("cooldown_until")).toInstant());
        var step=HeldStockZones.step(zone,bounds,prior,mark,now);
        db.update("""
          INSERT INTO held_stock_zone_states(user_id,identity_key,zone,side,changed_at,cooldown_until,last_revision)
          VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(user_id,identity_key,zone) DO UPDATE SET side=EXCLUDED.side,
            changed_at=CASE WHEN held_stock_zone_states.side<>EXCLUDED.side THEN EXCLUDED.changed_at ELSE held_stock_zone_states.changed_at END,
            cooldown_until=EXCLUDED.cooldown_until,last_revision=EXCLUDED.last_revision
          """,owner,identity,zone.name(),step.next().side().name(),Timestamp.from(now),
          step.next().cooldownUntil()==null?null:Timestamp.from(step.next().cooldownUntil()),latest.id());
        if(step.exited())db.update("""
          UPDATE held_stock_change_events SET state='RECOVERED',recovered_at=?
          WHERE user_id=? AND identity_key=? AND kind=? AND summary->>'zone'=? AND state IN ('OPEN','PENDING_REVALIDATION','ACKNOWLEDGED')
          """,Timestamp.from(now),owner,identity,HeldStockChangeDetector.PRICE_ZONE_CROSSING,zone.name());
        if(!step.crossing())continue;
        if(!reliable(latest.plan(),holding))continue;
        String session=pricePlan.path("price_date").asText(now.atZone(MarketCalendarService.IST).toLocalDate().toString());
        String symbol=h.path("symbol").asText("");
        var summary=new LinkedHashMap<String,Object>();
        summary.put("symbol",symbol);summary.put("kind_label","price zone crossing");summary.put("zone",zone.name());
        summary.put("what_changed","The validated price reached the "+zoneLabel(zone)+" published in the plan ("+session+").");
        summary.put("why_it_matters","The plan was revalidated against current evidence at "+now+". Its current stance is "+
          HeldStockChangeDetector.label(h.path("primary_action").asText())+". A price level alone never changes the stance.");
        summary.put("review_next","Open the holding and read the plan's conditions. This is an observation, not an instruction to trade.");
        summary.put("evidence_references",List.of(Map.of("id","price","as_of",session)));
        summary.put("sector_key",HeldStockChangeDetector.sectorKey(h));summary.put("revision_to",latest.id());
        String signature=HeldStockChangeDetector.sha("zone|"+identity+"|"+zone+"|"+session);
        Long id=insertEvent(owner,holding,identity,HeldStockChangeDetector.PRICE_ZONE_CROSSING,"MATERIAL",signature,
          "zone:"+identity+":"+zone+":"+session,null,latest.id(),now,summary,"OPEN");
        if(id!=null){created.add(id);supersede(owner,identity,HeldStockChangeDetector.PRICE_ZONE_CROSSING+"",id);}
      }
    }
  }
  private static String zoneLabel(HeldStockZones.Zone z){
    return switch(z){case ENTRY->"reviewed entry range";case TARGET->"reviewed target range";case RISK->"risk review level";};
  }

  // ---------------------------------------------------------------- grouping, immediate delivery

  private void assignGroups(UUID owner,int holdings,Instant now){
    LocalDate day=now.atZone(MarketCalendarService.IST).toLocalDate();
    var items=eventItems(owner,"state='OPEN' AND notified_at IS NULL AND group_key IS NULL");
    var groups=HeldStockBriefing.groups(items,holdings,day);
    for(var e:groups.entrySet())db.update("UPDATE held_stock_change_events SET group_key=? WHERE id=? AND user_id=?",e.getValue(),e.getKey(),owner);
  }

  private void deliverUrgent(UUID owner,Map<String,Object> prefs,Instant now){
    if(!Boolean.TRUE.equals(prefs.get("immediate_enabled")))return;
    var rows=db.queryForList("""
      SELECT id,identity_key,kind,summary::text AS summary,signature FROM held_stock_change_events
      WHERE user_id=? AND severity='URGENT' AND state='OPEN' AND notified_at IS NULL ORDER BY id
      """,owner);
    for(var row:rows){
      long id=((Number)row.get("id")).longValue();
      JsonNode s=decode((String)row.get("summary"));
      // A second urgent item for the same holding and kind inside the flap window goes to the briefing instead.
      Integer recent=db.queryForObject("""
        SELECT count(*) FROM held_stock_change_events WHERE user_id=? AND identity_key=? AND kind=? AND severity='URGENT'
          AND notified_at IS NOT NULL AND notified_at>? AND id<>?
        """,Integer.class,owner,row.get("identity_key"),row.get("kind"),Timestamp.from(now.minus(URGENT_FLAP_WINDOW)),id);
      if(recent!=null&&recent>0)continue;
      String message=s.path("what_changed").asText()+" "+s.path("why_it_matters").asText()+" Next: "+s.path("review_next").asText()+
        " Research only, not a trade instruction.";
      UUID notification=notify(owner,"Held stock needs timely review: "+s.path("symbol").asText(),message,"held-auto:event:"+id,
        now,Map.of("event_ids",List.of(id),"kind",row.get("kind"),"symbol",s.path("symbol").asText(),"symbols",List.of(s.path("symbol").asText()),"evidence_references",s.path("evidence_references")));
      db.update("UPDATE held_stock_change_events SET notified_at=?,notification_id=?,cooldown_until=? WHERE id=?",
        Timestamp.from(now),notification,Timestamp.from(now.plus(URGENT_FLAP_WINDOW)),id);
    }
  }

  // ---------------------------------------------------------------- status, briefings

  private void health(UUID owner,Revision latest,Instant now){
    boolean stale=Duration.between(latest.checked(),now).compareTo(STALE_AFTER)>0;
    String current=Optional.ofNullable(db.queryForObject("SELECT health FROM held_stock_automation_state WHERE user_id=?",String.class,owner)).orElse("OK");
    if(stale&&"OK".equals(current))setHealth(owner,"STALE",now);
    else if(!stale&&!"OK".equals(current))setHealth(owner,"OK",now);        // recovery: silent, noted in the next briefing
  }

  private void setHealth(UUID owner,String health,Instant now){
    String previous=Optional.ofNullable(db.queryForObject("SELECT health FROM held_stock_automation_state WHERE user_id=?",String.class,owner)).orElse("OK");
    if(previous.equals(health))return;
    db.update("UPDATE held_stock_automation_state SET health=?,health_since=? WHERE user_id=?",health,Timestamp.from(now),owner);
    if("OK".equals(health))return;
    LocalDate day=now.atZone(MarketCalendarService.IST).toLocalDate();
    // Shown once at portfolio level, at most once a day, never one message per holding.
    Integer already=db.queryForObject("SELECT count(*) FROM held_stock_automation_state WHERE user_id=? AND health_notified_date=?",Integer.class,owner,java.sql.Date.valueOf(day));
    if(already!=null&&already>0)return;
    notify(owner,"Held-stock monitoring is "+("STALE".equals(health)?"behind":"unavailable"),
      "STALE".equals(health)?"The decision plans for your equity holdings have not refreshed recently, so no change alerts are being raised. This clears by itself when the research jobs recover."
        :"Held-stock monitoring failed several times and is retrying with a delay. No change alerts are being raised until it recovers.",
      "held-auto:health:"+health+":"+day,now,Map.of("health",health));
    db.update("UPDATE held_stock_automation_state SET health_notified_date=? WHERE user_id=?",java.sql.Date.valueOf(day),owner);
  }

  private void briefings(UUID owner,Map<String,Object> prefs,int holdings,Instant now){
    ZonedDateTime local=now.atZone(MarketCalendarService.IST);
    if(local.getHour()<briefingHour)return;
    LocalDate day=local.toLocalDate();
    if(Boolean.TRUE.equals(prefs.get("daily_briefing_enabled")))daily(owner,holdings,day,now);
    if(Boolean.TRUE.equals(prefs.get("weekly_summary_enabled"))&&local.getDayOfWeek()==DayOfWeek.SUNDAY)weekly(owner,day,now);
  }

  private void daily(UUID owner,int holdings,LocalDate day,Instant now){
    Integer exists=db.queryForObject("SELECT count(*) FROM held_stock_briefings WHERE user_id=? AND kind='DAILY' AND period_start=?",Integer.class,owner,java.sql.Date.valueOf(day));
    if(exists!=null&&exists>0)return;
    var items=eventItems(owner,"state='OPEN' AND notified_at IS NULL AND severity IN ('MATERIAL','URGENT')");
    if(items.isEmpty())return;                                  // a quiet day produces nothing at all
    var groups=new HashMap<Long,String>();
    var rows=db.queryForList("SELECT id,group_key FROM held_stock_change_events WHERE user_id=? AND state='OPEN' AND notified_at IS NULL AND group_key IS NOT NULL",owner);
    for(var r:rows)groups.put(((Number)r.get("id")).longValue(),(String)r.get("group_key"));
    var lines=HeldStockBriefing.lines(items,groups);
    String message=HeldStockBriefing.message(lines,null);
    var content=new LinkedHashMap<String,Object>();
    content.put("date",day.toString());content.put("lines",lines);
    content.put("event_ids",items.stream().map(HeldStockBriefing.Item::eventId).toList());
    content.put("symbols",items.stream().map(HeldStockBriefing.Item::symbol).filter(x->x!=null&&!x.isBlank()).distinct().toList());content.put("holdings_monitored",holdings);
    UUID notification=notify(owner,"Daily portfolio briefing",message,"held-auto:daily:"+day,now,content);
    db.update("INSERT INTO held_stock_briefings(user_id,kind,period_start,content,notification_id) VALUES(?,'DAILY',?,?::jsonb,?) ON CONFLICT DO NOTHING",
      owner,java.sql.Date.valueOf(day),encode(content),notification);
    var ids=new ArrayList<Long>();for(var l:lines)ids.addAll((List<Long>)l.get("event_ids"));
    for(long id:ids)db.update("UPDATE held_stock_change_events SET notified_at=?,notification_id=? WHERE id=? AND user_id=?",Timestamp.from(now),notification,id,owner);
  }

  private void weekly(UUID owner,LocalDate day,Instant now){
    LocalDate start=day.with(DayOfWeek.MONDAY);
    Integer exists=db.queryForObject("SELECT count(*) FROM held_stock_briefings WHERE user_id=? AND kind='WEEKLY' AND period_start=?",Integer.class,owner,java.sql.Date.valueOf(start));
    if(exists!=null&&exists>0)return;
    var counts=db.queryForList("""
      SELECT kind,count(*) AS n,count(DISTINCT identity_key) AS holdings FROM held_stock_change_events
      WHERE user_id=? AND detected_at>=? AND severity<>'INFO' AND state<>'EXPIRED' GROUP BY kind ORDER BY kind
      """,owner,Timestamp.from(start.atStartOfDay(MarketCalendarService.IST).toInstant()));
    var outcomes=db.queryForObject("SELECT count(*) FROM held_stock_decision_outcomes WHERE user_id=? AND computed_at>=?",Integer.class,owner,
      Timestamp.from(start.atStartOfDay(MarketCalendarService.IST).toInstant()));
    if(counts.isEmpty()&&(outcomes==null||outcomes==0))return;
    int total=counts.stream().mapToInt(r->((Number)r.get("n")).intValue()).sum();
    var content=new LinkedHashMap<String,Object>();
    content.put("week_start",start.toString());content.put("by_kind",counts);content.put("outcomes_matured",outcomes);
    String text="This week: "+total+" recorded development"+(total==1?"":"s")+(counts.isEmpty()?"":" ("+String.join(", ",counts.stream().map(r->
      ((Number)r.get("n")).intValue()+" "+HeldStockChangeDetector.label((String)r.get("kind"))).toList())+")")+
      (outcomes!=null&&outcomes>0?"; "+outcomes+" past decision"+(outcomes==1?"":"s")+" reached their review horizon":"")+". Research only, not a trade instruction.";
    UUID notification=notify(owner,"Weekly portfolio summary",text,"held-auto:weekly:"+start,now,content);
    db.update("INSERT INTO held_stock_briefings(user_id,kind,period_start,content,notification_id) VALUES(?,'WEEKLY',?,?::jsonb,?) ON CONFLICT DO NOTHING",
      owner,java.sql.Date.valueOf(start),encode(content),notification);
  }

  // ---------------------------------------------------------------- owner actions

  /** Acknowledge one event of the signed-in owner. A different, later event on the same holding stays visible. */
  public boolean acknowledge(UUID owner,long eventId){return acknowledge(owner,eventId,Instant.now());}
  boolean acknowledge(UUID owner,long eventId,Instant now){
    int n=db.update("""
      UPDATE held_stock_change_events SET state='ACKNOWLEDGED',acknowledged_at=?,cooldown_until=?
      WHERE id=? AND user_id=? AND state IN ('OPEN','PENDING_REVALIDATION')
      """,Timestamp.from(now),Timestamp.from(now.plus(ACK_COOLDOWN)),eventId,owner);
    if(n>0)db.update("UPDATE user_notification_history SET read_at=COALESCE(read_at,?) WHERE user_id=? AND id=(SELECT notification_id FROM held_stock_change_events WHERE id=?) "+
      "AND (SELECT count(*) FROM held_stock_change_events e WHERE e.notification_id=user_notification_history.id AND e.state IN ('OPEN','PENDING_REVALIDATION'))=0",
      Timestamp.from(now),owner,eventId);
    return n>0;
  }

  public Map<String,Object> preferences(UUID owner){
    var rows=db.queryForList("SELECT immediate_enabled,daily_briefing_enabled,weekly_summary_enabled FROM held_stock_automation_preferences WHERE user_id=?",owner);
    if(rows.isEmpty()){
      var d=new LinkedHashMap<String,Object>();d.put("immediate_enabled",true);d.put("daily_briefing_enabled",true);d.put("weekly_summary_enabled",false);return d;
    }
    return new LinkedHashMap<>(rows.get(0));
  }
  public Map<String,Object> setPreferences(UUID owner,boolean immediate,boolean daily,boolean weekly){
    db.update("""
      INSERT INTO held_stock_automation_preferences(user_id,immediate_enabled,daily_briefing_enabled,weekly_summary_enabled,updated_at)
      VALUES(?,?,?,?,now()) ON CONFLICT(user_id) DO UPDATE SET immediate_enabled=EXCLUDED.immediate_enabled,
        daily_briefing_enabled=EXCLUDED.daily_briefing_enabled,weekly_summary_enabled=EXCLUDED.weekly_summary_enabled,updated_at=now()
      """,owner,immediate,daily,weekly);
    return preferences(owner);
  }

  public Map<String,Object> overview(UUID owner){
    var state=db.queryForList("SELECT health,health_since,last_run_at,last_success_at,consecutive_failures,next_attempt_at,last_error_class FROM held_stock_automation_state WHERE user_id=?",owner);
    var events=db.queryForList("""
      SELECT id,identity_key,kind,severity,state,detected_at,notified_at,group_key,acknowledged_at,summary::text AS summary
      FROM held_stock_change_events WHERE user_id=? ORDER BY id DESC LIMIT 60
      """,owner).stream().map(r->{var m=new LinkedHashMap<String,Object>(r);m.put("summary",decode((String)r.get("summary")));return (Map<String,Object>)m;}).toList();
    var out=new LinkedHashMap<String,Object>();
    out.put("scope","OWNER_LOCAL_EQUITY_HOLDINGS");out.put("research_only",true);
    out.put("automation",state.isEmpty()?Map.of("health","NOT_STARTED"):state.get(0));
    out.put("preferences",preferences(owner));out.put("events",events);
    out.put("briefings",db.queryForList("SELECT kind,period_start,content::text AS content,created_at FROM held_stock_briefings WHERE user_id=? ORDER BY period_start DESC LIMIT 14",owner)
      .stream().map(r->{var m=new LinkedHashMap<String,Object>(r);m.put("content",decode((String)r.get("content")));return (Map<String,Object>)m;}).toList());
    return out;
  }

  // ---------------------------------------------------------------- helpers

  private List<HeldStockBriefing.Item> eventItems(UUID owner,String where){
    return db.queryForList("SELECT id,identity_key,kind,severity,summary::text AS summary FROM held_stock_change_events WHERE user_id=? AND "+where+" ORDER BY id",owner)
      .stream().map(r->{
        JsonNode s=decode((String)r.get("summary"));
        return new HeldStockBriefing.Item(((Number)r.get("id")).longValue(),(String)r.get("identity_key"),s.path("symbol").asText(""),
          (String)r.get("kind"),(String)r.get("severity"),s.path("sector_key").isTextual()?s.path("sector_key").asText():null,
          s.path("what_changed").asText(),s.path("why_it_matters").asText(),s.path("review_next").asText());
      }).toList();
  }

  private UUID notify(UUID owner,String title,String message,String dedupe,Instant now,Map<String,Object> details){
    var ids=db.queryForList("""
      INSERT INTO user_notification_history(user_id,event_type,title,message,source_code,source_reference,occurred_at,details,dedupe_key,
        delivery_channel,delivery_status)
      VALUES(?,'PORTFOLIO_RISK',?,?,?,?,?,?::jsonb,?,'IN_APP','DELIVERED')
      ON CONFLICT DO NOTHING RETURNING id
      """,UUID.class,owner,title,message,SOURCE,dedupe,Timestamp.from(now),encode(details),dedupe);
    if(!ids.isEmpty())return ids.get(0);
    return db.queryForList("SELECT id FROM user_notification_history WHERE user_id=? AND dedupe_key=?",UUID.class,owner,dedupe).stream().findFirst().orElse(null);
  }

  /** The owner's immutable revisions. `clause` continues the WHERE (AND ...) or orders; the owner is always the first parameter. */
  private List<Revision> revisions(UUID owner,String clause,Object... extra){
    Object[] params=new Object[extra.length+1];params[0]=owner;System.arraycopy(extra,0,params,1,extra.length);
    var list=new ArrayList<Revision>();
    for(var r:db.queryForList("SELECT id,generated_at,checked_at,owner_inputs,plan::text AS plan FROM held_stock_decision_revisions WHERE user_id=? "+clause,params))
      list.add(new Revision(((Number)r.get("id")).longValue(),((Timestamp)r.get("generated_at")).toInstant(),
        ((Timestamp)r.get("checked_at")).toInstant(),(String)r.get("owner_inputs"),decode((String)r.get("plan"))));
    return list;
  }

  static JsonNode holding(JsonNode plan,long holdingId){
    for(JsonNode h:plan.path("holdings"))if(h.path("holding_id").asLong()==holdingId)return h;
    return null;
  }
  /** The price record of this holding is current (fresh status). Stale quotes never gate an actionable event. */
  static boolean currentPrice(JsonNode plan,long holdingId){
    JsonNode h=holding(plan,holdingId);
    if(h==null)return false;
    for(JsonNode ref:h.path("evidence_references"))if("price".equals(ref.path("id").asText()))return "FRESH".equals(ref.path("status").asText());
    return false;
  }
  static boolean reliable(JsonNode plan,long holdingId){
    JsonNode h=holding(plan,holdingId);
    if(h==null)return false;
    String r=h.path("confidence").path("evidence_reliability").asText();
    return !"INSUFFICIENT_EVIDENCE".equals(r)&&!"CONFLICTING".equals(r);
  }
  private static BigDecimal num(JsonNode n){
    if(n==null||!n.isNumber()&&!n.isTextual())return null;
    try{BigDecimal v=new BigDecimal(n.asText());return v.signum()>0?v:null;}catch(NumberFormatException e){return null;}
  }
  private static boolean sameDay(Instant a,Instant b){
    return a.atZone(MarketCalendarService.IST).toLocalDate().equals(b.atZone(MarketCalendarService.IST).toLocalDate());
  }
  private String encode(Object value){
    try{return json.writeValueAsString(value);}catch(JsonProcessingException e){throw new IllegalStateException("Automation record serialization failed");}
  }
  private JsonNode decode(String value){
    try{return json.readTree(value);}catch(JsonProcessingException e){throw new IllegalStateException("Automation record unreadable");}
  }
}
