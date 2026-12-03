package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.*;

/** Gross execution comparison for one closed trading date in one owner's account. */
final class BrokerFillComparison {
  static final int PAGE_SIZE=500, MAX_ROWS=5000;
  private static final BigDecimal PAISE=new BigDecimal("0.01");
  private record Side(String isin,String side){}
  record Execution(String venue,String id,String isin,String side,BigDecimal quantity,BigDecimal price,BigDecimal gross){}
  private record Gross(BigDecimal units,BigDecimal cash){
    Gross add(Gross other){return new Gross(units.add(other.units),cash.add(other.cash));}
  }
  private final LocalDate day;
  private final Map<Side,Gross> gross=new HashMap<>();
  private final Map<String,Execution> executions=new TreeMap<>();
  private int total=-1, nextPage=1;

  BrokerFillComparison(LocalDate day){this.day=day;}
  private static IllegalStateException incomplete(){return new IllegalStateException("Incomplete broker equity execution evidence");}
  private static int integer(JsonNode node){
    if(!node.isIntegralNumber()||!node.canConvertToInt())throw incomplete();
    return node.intValue();
  }
  private static boolean positiveAmount(BigDecimal n){
    return n!=null && n.signum()>0 && n.compareTo(BigDecimal.TEN.pow(14))<0 && n.stripTrailingZeros().scale()<=6;
  }
  private static boolean amountsAgree(BigDecimal quantity,BigDecimal price,BigDecimal cash){
    return positiveAmount(quantity)&&quantity.stripTrailingZeros().scale()<=0&&positiveAmount(price)&&positiveAmount(cash)
        && quantity.multiply(price).subtract(cash).abs().compareTo(PAISE)<=0;
  }

  boolean accept(JsonNode response){
    JsonNode rows=response.path("data"),meta=response.path("meta_data").path("page");
    int count=integer(meta.path("total_records")),pages=integer(meta.path("total_pages"));
    if(!"success".equals(response.path("status").asText())||!response.path("errors").isMissingNode()&&!response.path("errors").isNull()
        ||!rows.isArray()||count<0||count>MAX_ROWS||total>=0&&count!=total||integer(meta.path("page_number"))!=nextPage
        ||integer(meta.path("page_size"))!=PAGE_SIZE||pages!=(count+PAGE_SIZE-1)/PAGE_SIZE && !(count==0&&pages==1)
        ||rows.size()!=Math.min(PAGE_SIZE,count-executions.size()))throw incomplete();
    total=count;
    for(JsonNode r:rows){
      String isin=r.path("isin").asText(""),side=r.path("transaction_type").asText(""),venue=r.path("exchange").asText("");
      String id=r.path("trade_id").textValue(),key=r.path("instrument_token").asText("");
      if(!"EQ".equals(r.path("segment").asText())||!day.toString().equals(r.path("trade_date").asText())
          ||!isin.matches("INE[A-Z0-9]{8}[0-9]")||!UpstoxFeedService.validEquityIdentity(venue,key,isin)
          ||!Set.of("BUY","SELL").contains(side)||id==null||!id.matches("[A-Za-z0-9._-]{1,80}"))throw incomplete();
      if(!r.path("quantity").isNumber()||!r.path("price").isNumber()||!r.path("amount").isNumber())throw incomplete();
      var q=r.get("quantity").decimalValue();var p=r.get("price").decimalValue();var c=r.get("amount").decimalValue();
      if(!amountsAgree(q,p,c))throw incomplete();
      if(executions.putIfAbsent(venue+"|"+id,new Execution(venue,id,isin,side,q,p,c))!=null)throw incomplete();
      gross.merge(new Side(isin,side),new Gross(q,c),Gross::add);
    }
    nextPage++;
    return executions.size()<count;
  }

  List<Execution> completeExecutions(){
    if(executions.size()!=total)throw incomplete();
    return List.copyOf(executions.values());
  }

  Map<String,Object> compare(List<Map<String,Object>> journal){
    if(executions.size()!=total)throw incomplete();
    var recorded=new HashMap<Side,Gross>();
    var refs=new HashSet<String>();int unresolved=0;
    if(journal.size()>MAX_ROWS)throw new IllegalStateException("Journal comparison limit exceeded");
    for(var row:journal){
      String isin=String.valueOf(row.get("symbol")),side=String.valueOf(row.get("transaction_type"));
      if(!isin.matches("INE[A-Z0-9]{8}[0-9]")||!Set.of("BUY","SELL").contains(side)
          ||row.get("source_reference") instanceof String ref && !ref.isBlank() && !refs.add(ref.strip())
          ||!(row.get("quantity") instanceof BigDecimal q)||!(row.get("unit_price") instanceof BigDecimal p)
          ||!(row.get("cash_amount") instanceof BigDecimal c)||!amountsAgree(q,p,c)){unresolved++;continue;}
      recorded.merge(new Side(isin,side),new Gross(q,c),Gross::add);
    }
    Set<Side> identities=new HashSet<>(gross.keySet());identities.addAll(recorded.keySet());
    int matched=0;
    for(Side k:identities){
      Gross broker=gross.get(k),local=recorded.get(k);
      if(broker!=null&&local!=null&&broker.units.compareTo(local.units)==0&&broker.cash.subtract(local.cash).abs().compareTo(PAISE)<=0)matched++;
    }
    String status=unresolved>0||matched!=identities.size()?"RECONCILIATION_REQUIRED":matched==0?"EMPTY_DAY":"GROSS_TOTALS_MATCH";
    return Map.of("status",status,"trade_date",day,"execution_count",executions.size(),"matched_groups",matched,
        "unmatched_groups",identities.size()-matched,"unresolved_journal_rows",unresolved);
  }
}
