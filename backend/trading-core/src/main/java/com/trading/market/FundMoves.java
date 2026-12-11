package com.trading.market;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.*;
import java.time.*;
import java.time.temporal.ChronoUnit;
import java.util.*;

/** Phase B1: FADING, rung 1 and the rung 5 fund path. Rung 7 is built as disabled. Rungs 2, 3, 4, 6 and the mix path
 * need numbers typed in by the owner and are not built. No fund the owner does not hold is ever named.
 * Reads the finished review; writes only the coach card, a small counter per fund and a short move list. Research only. */
final class FundMoves {
  private FundMoves(){}

  private record Sip(BigDecimal monthly,boolean confirmed,String name){}
  private static final class F {
    Map<String,Object> h;String code,category,tag,name,cell;boolean exact,fading;int count;
    List<Map<String,Object>> raising=List.of();BigDecimal sip=BigDecimal.ZERO;boolean sipConfirmed;
    Map<String,Object> move;String reason;int rung=1;boolean noComparison;
  }

  @SuppressWarnings("unchecked")
  static Map<String,Object> attach(Map<String,Object> report,JsonNode previous,ObjectMapper json,Instant now){
    if(!(report.get("holdings") instanceof List<?> raw))return report;
    LocalDate today=now.atZone(MarketCalendarService.IST).toLocalDate();
    Map<String,JsonNode> old=new HashMap<>();
    for(var h:previous.path("holdings")){String k=key(h.path("id"),h.path("exact_scheme_code"),h.path("symbol"));if(k!=null)old.put(k,h);}
    Map<String,Sip> sips=new HashMap<>();
    if(report.get("sip_comparison") instanceof Map<?,?> sc&&sc.get("items") instanceof List<?> items)
      for(Object o:items)if(o instanceof Map<?,?> m&&m.get("scheme_code") instanceof Number n&&m.get("monthly_installment") instanceof BigDecimal amount)
        sips.merge(Long.toString(n.longValue()),new Sip(amount,!"SCHEDULE_CONFIRMATION_REQUIRED".equals(m.get("status")),clean(m.get("scheme_name"))),
          (a,b)->new Sip(a.monthly().add(b.monthly()),a.confirmed()&&b.confirmed(),a.name()));
    List<Map<String,Object>> holdings=new ArrayList<>();
    List<F> funds=new ArrayList<>();
    for(Object item:raw){
      if(!(item instanceof Map<?,?> m)){continue;}
      var h=new LinkedHashMap<String,Object>((Map<String,Object>)m);
      holdings.add(h);
      if(!"MUTUAL_FUND".equals(h.get("asset_type"))||!(h.get("coach_card") instanceof Map<?,?> cardRaw))continue;
      var f=new F();f.h=h;
      String code=h.get("exact_scheme_code")==null?"":String.valueOf(h.get("exact_scheme_code"));
      f.exact=key(json.valueToTree(h.get("id")),json.valueToTree(code),json.valueToTree(h.get("symbol")))!=null;
      f.code=f.exact?code:null;
      var card=new LinkedHashMap<String,Object>((Map<String,Object>)cardRaw);
      h.put("coach_card",card);
      var health=card.get("health") instanceof Map<?,?> hm?(Map<String,Object>)hm:Map.<String,Object>of();
      f.tag=String.valueOf(health.get("tag"));
      f.category=h.get("scheme_category") instanceof String c&&!c.isBlank()?c.strip():null;
      funds.add(f);f.name="";
      if(!f.exact)continue;
      boolean concern="WATCH".equals(f.tag);
      boolean comparable=cardRaw.get("periods") instanceof List<?> ps&&ps.stream().anyMatch(x->x instanceof Map<?,?> pm&&"COMPARED".equals(pm.get("status")));
      var review=!comparable||!Set.of("STRONG","STEADY","WATCH").contains(f.tag)?FundMoveState.Review.NO_COMPARISON
          :concern?FundMoveState.Review.CONCERN:FundMoveState.Review.OK;
      JsonNode prior=old.get(key(json.valueToTree(h.get("id")),json.valueToTree(code),json.valueToTree(h.get("symbol"))));
      var baseline=FundMoveState.next(prior==null?null:prior.path("move_baseline"),code,review,today);
      if(baseline!=null)h.put("move_baseline",baseline);
      f.noComparison=review==FundMoveState.Review.NO_COMPARISON;
      f.count=baseline==null||f.noComparison?0:(Integer)baseline.get("concern_reviews");
      List<Map<String,Object>> events=h.get("fund_events") instanceof List<?> l?(List<Map<String,Object>>)l:List.of();
      f.raising=events.stream().filter(e->Boolean.TRUE.equals(e.get("raises_watch"))).toList();
      boolean sourced=f.raising.stream().anyMatch(e->FundMoveRules.FADING_EVENT_TYPES.contains(String.valueOf(e.get("type")))&&eventAge(e,today)>=0
          &&eventAge(e,today)<=FundMoveRules.EVENT_DAYS);
      f.fading=concern&&sourced&&f.count>=FundMoveRules.FADING_REVIEWS;
      Sip sip=sips.get(code);
      if(sip!=null&&sip.monthly().signum()>0){f.sip=sip.monthly();f.sipConfirmed=sip.confirmed();}
      f.name=name(h,sip,code);
      if(f.fading)f.tag="FADING";
    }
    // Rung 5 fund path (cell 5-A) or rung 1 with the reason a change is not suggested yet.
    for(F f:funds){
      f.cell="1-A";
      if(!f.exact||(f.noComparison&&!"TOO_EARLY".equals(f.tag))||f.tag.equals("null")||!Set.of("STRONG","STEADY","WATCH","FADING","TOO_EARLY").contains(f.tag)){f.cell="1-C";f.reason=FundMoveRules.NOT_ENOUGH;continue;}
      if(!("WATCH".equals(f.tag)||"FADING".equals(f.tag)))continue;
      f.cell="1-B";
      if(f.count<FundMoveRules.REDIRECT_REVIEWS){f.reason=FundMoveRules.WAIT_SECOND;continue;}
      if(f.sip.signum()<=0){f.reason=FundMoveRules.NO_SIP;continue;}
      if(!f.sipConfirmed){f.reason=FundMoveRules.SIP_UNCONFIRMED;continue;}
      F target=target(f,funds);
      if(target==null){f.reason=FundMoveRules.NO_TARGET;continue;}
      BigDecimal amount=f.sip.multiply(BigDecimal.valueOf(FundMoveRules.MAX_REDIRECT_PERCENT)).divide(BigDecimal.valueOf(100)).setScale(0,RoundingMode.DOWN);
      if(amount.signum()<=0){f.reason=FundMoveRules.AMOUNT_TOO_SMALL;continue;}
      f.cell="5-A";f.rung=5;
      f.move=new LinkedHashMap<>();
      f.move.put("target",target);f.move.put("amount",amount);
    }
    // Selection: lowest rung, then FADING before WATCH, then larger SIP. At most MAX_MOVES.
    List<F> candidates=funds.stream().filter(f->f.rung>1).sorted(Comparator.<F>comparingInt(f->f.rung)
        .thenComparing(f->"FADING".equals(f.tag)?0:1).thenComparing(f->f.sip,Comparator.reverseOrder())
        .thenComparing(f->f.code)).toList();
    Set<F> shown=new HashSet<>(candidates.subList(0,Math.min(FundMoveRules.MAX_MOVES,candidates.size())));
    List<Map<String,Object>> last=new ArrayList<>();
    String review=today.plusMonths(FundMoveRules.REVIEW_MONTHS_CONCERN).toString();
    for(F f:candidates){
      if(shown.contains(f)){
        F t=(F)f.move.get("target");BigDecimal amount=(BigDecimal)f.move.get("amount");
        f.move=redirect(f,t,amount,review,today);
        last.add(new LinkedHashMap<>(Map.of("rung",5,"scheme_code",f.code,"shown_on",today.toString())));
      }else{f.move=null;f.cell="1-B";f.rung=1;f.reason=FundMoveRules.CAP_NOTE;}
    }
    // Write every card.
    for(F f:funds){
      var card=(Map<String,Object>)f.h.get("coach_card");
      if(f.fading)adjustFading(card,f,today);
      var next=new LinkedHashMap<String,Object>((Map<String,Object>)card.getOrDefault("next_move",Map.of()));
      if(f.move!=null){
        next.put("move","REDIRECT_FUTURE_SIP");next.put("text",f.move.get("headline"));next.put("review_on",review);
        next.put("what_would_change_our_view",String.join(" ",FundMoveRules.WOULD_CHANGE));
        card.put("move",f.move);
      }else if(f.reason!=null)card.put("why_no_change",f.reason);
      card.put("next_move",next);
      card.put("ladder",ladder(f));
      card.put("cell",f.cell);
    }
    var out=new LinkedHashMap<>(report);
    out.put("holdings",holdings);
    var summary=new LinkedHashMap<String,Object>();
    summary.put("version",FundMoveRules.VERSION);summary.put("max_moves",FundMoveRules.MAX_MOVES);
    summary.put("moves_shown",last.size());summary.put("last_moves",last);
    summary.put("rung_7",Map.of("status","DISABLED","reason",FundMoveRules.RUNG7_OFF));
    // Public facts for the session "What if" panel. Values already in this review; nothing typed in by the owner ever lands here.
    summary.put("stamp_duty_percent",FundMoveRules.STAMP_DUTY_PERCENT);
    List<Map<String,Object>> facts=new ArrayList<>();
    for(F f:funds){
      if(!f.exact)continue;
      var fact=new LinkedHashMap<String,Object>();
      fact.put("scheme_code",f.code);fact.put("name",f.name);
      fact.put("weight_percent",f.h.get("weight_percent") instanceof Number w&&Double.isFinite(w.doubleValue())&&w.doubleValue()>=0&&w.doubleValue()<=100?w:null);
      fact.put("category",f.category!=null&&f.category.matches("[A-Za-z0-9 &()'.,/-]{1,200}")?f.category:null);
      fact.put("tag",Set.of("STRONG","STEADY","WATCH","FADING","TOO_EARLY").contains(f.tag)?f.tag:"UNKNOWN");
      fact.put("held_ok",!f.noComparison&&("STRONG".equals(f.tag)||"STEADY".equals(f.tag))&&f.raising.isEmpty());
      fact.put("sip_monthly",f.sip.signum()>0?f.sip.toPlainString():null);fact.put("sip_confirmed",f.sip.signum()>0&&f.sipConfirmed);
      facts.add(fact);
    }
    summary.put("funds",facts);
    out.put("fund_moves",summary);
    return out;
  }

  /** Same category, exact identity, held now, Strong or Steady, no unresolved event. Never a fund the owner does not hold. */
  private static F target(F source,List<F> funds){
    if(source.category==null)return null;
    return funds.stream().filter(t->t!=source&&t.exact&&!t.code.equals(source.code)&&source.category.equals(t.category)
        &&("STRONG".equals(t.tag)||"STEADY".equals(t.tag))&&t.raising.isEmpty())
      .min(Comparator.<F>comparingInt(t->"STRONG".equals(t.tag)?0:1).thenComparing(t->t.code)).orElse(null);
  }

  @SuppressWarnings("unchecked")
  private static void adjustFading(Map<String,Object> card,F f,LocalDate today){
    var event=f.raising.stream().filter(e->FundMoveRules.FADING_EVENT_TYPES.contains(String.valueOf(e.get("type"))))
      .min(Comparator.comparing((Map<String,Object> e)->String.valueOf(e.get("type")))).orElseThrow();
    // no date here: the first view holds one date, the next check. The event date sits in the numbers and the sources.
    String why=FundMoveRules.EVENT_PHRASE.get(String.valueOf(event.get("type")))+FundMoveRules.FADING_WHY_TAIL;
    card.put("health",Map.of("tag","FADING","headline",FundMoveRules.FADING_HEADLINE,"why",why));
    var move=new LinkedHashMap<String,Object>((Map<String,Object>)card.getOrDefault("next_move",Map.of()));
    move.put("review_on",today.plusMonths(FundMoveRules.REVIEW_MONTHS_CONCERN).toString());
    card.put("next_move",move);
  }

  private static Map<String,Object> redirect(F from,F to,BigDecimal amount,String review,LocalDate today){
    var m=new LinkedHashMap<String,Object>();
    String headline=FundMoveRules.redirectHeadline(from.name,to.name);
    m.put("rung",5);m.put("kind","REDIRECT_FUTURE_SIP");m.put("headline",headline);
    m.put("from_scheme_code",from.code);m.put("to_scheme_code",to.code);m.put("to_health",to.tag);
    m.put("monthly_amount_up_to",amount.toPlainString());m.put("share_of_sip_percent_up_to",FundMoveRules.MAX_REDIRECT_PERCENT);
    String duty=amount.multiply(new BigDecimal(FundMoveRules.STAMP_DUTY_PERCENT)).movePointLeft(2).setScale(2,RoundingMode.HALF_UP).toPlainString();
    m.put("costs",List.of(FundMoveRules.stampDuty(amount.toPlainString(),duty),FundMoveRules.NO_SALE));
    m.put("do_nothing",FundMoveRules.doNothing(from.name,review));
    m.put("what_would_change_our_view",FundMoveRules.WOULD_CHANGE);
    m.put("review_on",review);
    List<Map<String,Object>> sources=new ArrayList<>();
    sources.add(Map.of("name",FundMoveRules.COMPARISON_SOURCE,"date",today.toString()));
    for(var e:from.raising){
      if(!FundMoveRules.FADING_EVENT_TYPES.contains(String.valueOf(e.get("type"))))continue;
      var src=e.get("source") instanceof Map<?,?> s?s:Map.of();
      var entry=new LinkedHashMap<String,Object>();
      entry.put("name",FundMoveRules.EVENT_SOURCE_PREFIX+FundMoveRules.EVENT_PHRASE.getOrDefault(String.valueOf(e.get("type")),"Change reported"));
      if(src.get("url") instanceof String url)entry.put("url",url);
      entry.put("date",eventDate(e));
      sources.add(entry);
    }
    m.put("sources",sources);
    return m;
  }

  private static Map<String,Object> ladder(F f){
    List<Map<String,Object>> rungs=new ArrayList<>();
    for(int i=1;i<=7;i++){
      String state;
      if(i==7)state="OFF";
      else if(i==2||i==3||i==4||i==6)state="NEEDS_YOUR_NUMBERS";
      else state=i==f.rung?"CURRENT":"NOT_NOW";
      var r=new LinkedHashMap<String,Object>();
      r.put("rung",i);r.put("label",FundMoveRules.RUNG_LABELS.get(i-1));r.put("state",state);
      if(i==7)r.put("reason",FundMoveRules.RUNG7_OFF);
      if("NEEDS_YOUR_NUMBERS".equals(state))r.put("reason",FundMoveRules.NEEDS_NUMBERS);
      rungs.add(r);
    }
    return Map.of("current",f.rung,"head",FundMoveRules.LADDER_HEAD,"rungs",rungs);
  }

  private static long eventAge(Map<String,Object> e,LocalDate today){
    boolean owner="OWNER_ATTESTED".equals(e.get("origin"));
    var src=e.get("source") instanceof Map<?,?> s?s:Map.of();
    try{
      var d=LocalDate.parse(String.valueOf(owner?src.get("effective_date"):e.get("detected_on")));
      return d.isAfter(today)?-1:ChronoUnit.DAYS.between(d,today);
    }catch(RuntimeException ex){return -1;}
  }
  private static String eventDate(Map<String,Object> e){
    var src=e.get("source") instanceof Map<?,?> s?s:Map.of();
    Object d="OWNER_ATTESTED".equals(e.get("origin"))&&src.get("effective_date")!=null?src.get("effective_date"):src.get("document_date");
    return d instanceof String s&&s.matches("\\d{4}-\\d{2}-\\d{2}")?s:"an unstated date";
  }
  private static String key(JsonNode id,JsonNode code,JsonNode symbol){
    String c=code.asText("");
    if(!id.isIntegralNumber()||!c.matches("[1-9][0-9]{5,8}"))return null;
    if(symbol!=null&&symbol.isTextual()&&!symbol.asText().isEmpty()&&!symbol.asText().equals(c))return null;
    return id.asText()+":"+c;
  }
  /** Names come from data, so keep only plain characters and a short length. */
  private static String clean(Object raw){
    if(!(raw instanceof String s))return null;
    String t=s.replaceAll("[^A-Za-z0-9 &()'-]"," ").replaceAll("\\s+"," ").strip();
    return t.isEmpty()?null:t.length()>80?t.substring(0,80).strip():t;
  }
  private static String name(Map<String,Object> h,Sip sip,String code){
    String n=h.get("fund_history_evidence") instanceof Map<?,?> m?clean(m.get("scheme_name")):null;
    if(n==null&&sip!=null)n=sip.name();
    return n!=null?n:"scheme "+code;
  }
}
