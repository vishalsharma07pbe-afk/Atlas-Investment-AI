package com.trading.market;

import java.time.LocalDate;
import java.util.*;

/** Batch 4: groups related developments and writes the briefing text. Pure. Never carries quantities, cost or P&L. */
final class HeldStockBriefing {
  private HeldStockBriefing() {}

  /** A market-wide development needs at least this many holdings AND this share of the portfolio. */
  static final int MARKET_MIN_HOLDINGS=3;
  static final double MARKET_MIN_SHARE=0.30;
  static final int SECTOR_MIN_HOLDINGS=2;

  record Item(long eventId,String identity,String symbol,String kind,String severity,String sectorKey,String what,String why,String next) {}

  /** Group key for each event id. Company-specific events (results, filings, governance, a stance change) are never grouped,
   * so a genuine company event stays visible on its own. Only shared causes combine: the same sector, or the whole market. */
  static Map<Long,String> groups(List<Item> items,int portfolioHoldings,LocalDate day){
    Map<Long,String> out=new HashMap<>();
    Map<String,List<Item>> byKind=new TreeMap<>();
    for(Item i:items)if(!HeldStockChangeDetector.COMPANY_SPECIFIC.contains(i.kind())&&!"URGENT".equals(i.severity())
        &&!HeldStockChangeDetector.EVIDENCE_LOST.equals(i.kind()))byKind.computeIfAbsent(i.kind(),k->new ArrayList<>()).add(i);
    for(var entry:byKind.entrySet()){
      var holdings=new TreeSet<String>();
      for(Item i:entry.getValue())holdings.add(i.identity());
      boolean market=holdings.size()>=MARKET_MIN_HOLDINGS&&holdings.size()>=Math.ceil(portfolioHoldings*MARKET_MIN_SHARE)
        &&(HeldStockChangeDetector.TECHNICAL.equals(entry.getKey())||HeldStockChangeDetector.PRICE_ZONE_CROSSING.equals(entry.getKey()));
      if(market){for(Item i:entry.getValue())out.put(i.eventId(),"market:"+entry.getKey()+":"+day);continue;}
      Map<String,Set<String>> bySector=new TreeMap<>();
      for(Item i:entry.getValue())if(i.sectorKey()!=null)bySector.computeIfAbsent(i.sectorKey(),k->new TreeSet<>()).add(i.identity());
      for(var s:bySector.entrySet())if(s.getValue().size()>=SECTOR_MIN_HOLDINGS)
        for(Item i:entry.getValue())if(s.getKey().equals(i.sectorKey()))
          out.put(i.eventId(),"sector:"+HeldStockChangeDetector.sha(s.getKey()).substring(0,12)+":"+entry.getKey()+":"+day);
    }
    return out;
  }

  /** One briefing line per group or per ungrouped event. */
  static List<Map<String,Object>> lines(List<Item> items,Map<Long,String> groupKeys){
    var lines=new ArrayList<Map<String,Object>>();
    Map<String,List<Item>> grouped=new TreeMap<>();
    var single=new ArrayList<Item>();
    for(Item i:items){String g=groupKeys.get(i.eventId());if(g==null)single.add(i);else grouped.computeIfAbsent(g,k->new ArrayList<>()).add(i);}
    for(var e:grouped.entrySet()){
      var first=e.getValue().get(0);
      var symbols=new TreeSet<String>();e.getValue().forEach(i->symbols.add(i.symbol()));
      boolean market=e.getKey().startsWith("market:");
      lines.add(line(e.getKey(),market?"MARKET":"SECTOR",first.kind(),symbols,
        (market?"A market-wide development touches ":"A shared sector development touches ")+symbols.size()+" holdings ("+String.join(", ",symbols)+"): "+HeldStockChangeDetector.label(first.kind())+".",
        market?"Several holdings moved on the same read, so the cause is probably broader than any one company.":"Holdings in the same sector share the same cause, so it is shown once.",
        first.next(),e.getValue().stream().map(Item::eventId).toList()));
    }
    for(Item i:single)
      lines.add(line(null,"HOLDING",i.kind(),Set.of(i.symbol()),i.symbol()+": "+i.what(),i.why(),i.next(),List.of(i.eventId())));
    lines.sort(Comparator.comparing((Map<String,Object> m)->!"HOLDING".equals(m.get("scope")))
      .thenComparing(m->String.valueOf(m.get("what_changed"))));
    return lines;
  }

  private static Map<String,Object> line(String group,String scope,String kind,Collection<String> symbols,String what,String why,String next,List<Long> ids){
    var m=new LinkedHashMap<String,Object>();
    m.put("scope",scope);m.put("group_key",group);m.put("kind",kind);m.put("holdings",new ArrayList<>(new TreeSet<>(symbols)));
    m.put("what_changed",what);m.put("why_it_matters",why);m.put("review_next",next);m.put("event_ids",ids);
    return m;
  }

  /** Message text, short enough for the notification list. The detail stays in the line structure. */
  static String message(List<Map<String,Object>> lines,String status){
    var sb=new StringBuilder();
    sb.append(lines.size()).append(lines.size()==1?" development":" developments").append(" worth a look.");
    int shown=0;
    for(var l:lines){if(shown++>=5)break;sb.append(" ").append(l.get("what_changed"));}
    if(lines.size()>5)sb.append(" And ").append(lines.size()-5).append(" more.");
    if(status!=null)sb.append(" ").append(status);
    sb.append(" Research only, not a trade instruction.");
    String text=sb.toString();
    return text.length()>1800?text.substring(0,1797)+"...":text;
  }
}
