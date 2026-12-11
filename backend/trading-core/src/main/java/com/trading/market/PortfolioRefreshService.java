package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

/** Shared read-only provider refresh for authenticated requests and background work.
 * Every write uses the explicit holding owner; no synthetic authentication context.
 */
@Service
public class PortfolioRefreshService {
  private final JdbcTemplate jdbc;
  private final UpstoxFeedService upstox;

  public PortfolioRefreshService(JdbcTemplate jdbc,UpstoxFeedService upstox){
    this.jdbc=jdbc;this.upstox=upstox;
  }

  public Map<String,Object> refreshUser(UUID user,boolean includeHistory){
    return refresh(jdbc.queryForList("""
      SELECT id,user_id,symbol,asset_type FROM personal_holdings
      WHERE user_id=? ORDER BY asset_type,symbol LIMIT 200
      """,user),includeHistory);
  }

  /** Explicit fund-only refresh uses the dated local NAV store and never
   * touches stock quotes, subscriptions or provider credentials. */
  public Map<String,Object> refreshFunds(UUID user){
    return refresh(jdbc.queryForList("""
      SELECT id,user_id,symbol,asset_type FROM personal_holdings
      WHERE user_id=? AND asset_type='MUTUAL_FUND' ORDER BY symbol LIMIT 200
      """,user),false);
  }

  /** At most ten holdings per pass, oldest attempts first. Mark attempts before
   * provider access so failures cannot starve other holdings or cause tight loops.
   * This is intended for the single local backend instance.
   */
  public Map<String,Object> refreshDue(int requestedLimit){
    int limit=Math.max(1,Math.min(10,requestedLimit));
    List<Map<String,Object>> rows=jdbc.queryForList("""
      WITH due AS (
        SELECT h.id FROM personal_holdings h
        WHERE (h.last_auto_refresh_attempt_at IS NULL
          OR h.last_auto_refresh_attempt_at < now()-interval '15 minutes')
          AND (h.asset_type='MUTUAL_FUND' OR ?)
        ORDER BY h.last_auto_refresh_attempt_at ASC NULLS FIRST,h.id
        LIMIT ? FOR UPDATE SKIP LOCKED
      )
      UPDATE personal_holdings h SET last_auto_refresh_attempt_at=now()
      FROM due WHERE h.id=due.id RETURNING h.id,h.user_id,h.symbol,h.asset_type
      """,upstox.hasConfiguredMarketToken(),limit);
    return refresh(rows,true);
  }

  private Map<String,Object> refresh(List<Map<String,Object>> rows,boolean includeHistory){
    int updated=0,historySynced=0;
    List<Map<String,String>> skipped=new ArrayList<>();
    Map<UUID,String> rejectedOwners=new HashMap<>();
    for(Map<String,Object> row:rows){
      long id=((Number)row.get("id")).longValue();
      UUID user=(UUID)row.get("user_id");
      String symbol=String.valueOf(row.get("symbol"));
      try{
        if("EQUITY".equals(row.get("asset_type"))){
          if(rejectedOwners.containsKey(user)){skipped.add(issue(symbol,rejectedOwners.get(user)));continue;}
          var mappings=jdbc.queryForList("""
            SELECT i.id,i.exchange,m.instrument_key FROM (SELECT CAST(? AS text) AS symbol) p
            """+PortfolioEquityIdentity.JOIN+"""
            JOIN upstox_instrument_map m ON m.exchange_code=i.exchange AND m.trading_symbol=i.symbol
              AND m.isin=i.isin AND m.instrument_key=i.exchange||'_EQ|'||i.isin
              AND m.instrument_type IN ('EQ','EQUITY')
            """,symbol);
          if(mappings.size()!=1){skipped.add(issue(symbol,"INSTRUMENT_NOT_MAPPED"));continue;}
          var mapping=mappings.get(0);
          String key=(String)mapping.get("instrument_key");
          JsonNode quote=upstox.quote(user,key);
          if(!quote.path("ltp").isNumber()||quote.path("ltp").decimalValue().signum()<=0)
            throw new IllegalStateException("INVALID_QUOTE");
          BigDecimal price=quote.path("ltp").decimalValue();
          BigDecimal previous=quote.path("previous_close").isNumber()?quote.path("previous_close").decimalValue():null;
          if(previous!=null&&previous.signum()<=0)previous=null;
          Instant observed=Instant.parse(quote.path("as_of").asText());
          if(observed.isAfter(Instant.now()))throw new IllegalStateException("INVALID_QUOTE_TIME");
          var stamp=java.sql.Timestamp.from(observed);
          updated+=jdbc.update("""
            UPDATE personal_holdings SET last_price=?,previous_close=?,price_as_of=?,updated_at=now()
            WHERE id=? AND user_id=? AND symbol=? AND asset_type='EQUITY'
            AND (price_as_of IS NULL OR price_as_of<=?)
            """,price,previous,stamp,id,user,symbol,stamp);
          if(includeHistory){
            try{
              LocalDate today=LocalDate.now(MarketCalendarService.IST);
              // Use the exact published previous session without touching today.
              LocalDate end=new MarketCalendarService(jdbc).lastTradingDay((String)mapping.get("exchange"),today);
              Map<String,Object> history=jdbc.queryForMap("""
                SELECT count(*) AS candle_count,max((c.candle_time AT TIME ZONE 'Asia/Kolkata')::date) AS latest_date
                FROM market_candles c WHERE c.instrument_id=? AND c.timeframe='1d' AND c.is_complete
                  AND c.quality_status IN ('VALIDATED_MANUAL','PROVIDER_VALIDATED')
                  AND (c.candle_time AT TIME ZONE 'Asia/Kolkata')::date<=?
                """,mapping.get("id"),end);
              long count=((Number)history.get("candle_count")).longValue();
              Object raw=history.get("latest_date");
              LocalDate latest=raw instanceof java.sql.Date d?d.toLocalDate():raw instanceof LocalDate d?d:null;
              if(count<21||latest==null||latest.isBefore(end)){
                LocalDate start=count<21||latest==null?today.minusMonths(6):latest.plusDays(1);
                historySynced+=upstox.dailyCandles(user,key,start,end);
              }
            }catch(FeedHttp.ProviderHttpException ex){
              if(Set.of(401,403,429).contains(ex.status()))rejectedOwners.put(user,ex.reason());
              skipped.add(issue(symbol,ex.reason()));
            }catch(Exception ex){skipped.add(issue(symbol,"HISTORY_SYNC_FAILED"));}
          }
        }else if(symbol.matches("[0-9]{1,18}")){
          List<Map<String,Object>> nav=jdbc.queryForList("""
            SELECT n.nav,n.nav_date FROM mutual_fund_nav n
            JOIN mutual_fund_schemes s ON s.scheme_code=n.scheme_code
            WHERE s.scheme_code=? AND n.source_code='AMFI' AND n.nav>0
              AND n.nav_date<=(now() AT TIME ZONE 'Asia/Kolkata')::date
            ORDER BY n.nav_date DESC LIMIT 2
            """,Long.parseLong(symbol));
          if(nav.isEmpty()){skipped.add(issue(symbol,"OFFICIAL_AMFI_NAV_UNAVAILABLE"));continue;}
          Object latest=nav.get(0).get("nav");
          Object rawDate=nav.get(0).get("nav_date");
          LocalDate navDate=rawDate instanceof java.sql.Date d?d.toLocalDate():rawDate instanceof LocalDate d?d:null;
          if(!(latest instanceof BigDecimal amount)||amount.signum()<=0||navDate==null||navDate.isAfter(LocalDate.now(MarketCalendarService.IST))){skipped.add(issue(symbol,"INVALID_NAV_OBSERVATION"));continue;}
          Object previous=nav.size()>1?nav.get(1).get("nav"):null;
          if(!(previous instanceof BigDecimal amountPrevious)||amountPrevious.signum()<=0)previous=null;
          updated+=jdbc.update("""
            UPDATE personal_holdings SET last_price=?,previous_close=?,price_as_of=?::date::timestamp AT TIME ZONE 'Asia/Kolkata',updated_at=now()
            WHERE id=? AND user_id=? AND symbol=? AND asset_type='MUTUAL_FUND'
            AND (price_as_of IS NULL OR (price_as_of AT TIME ZONE 'Asia/Kolkata')::date<=?::date)
            AND NOT EXISTS(SELECT 1 FROM mutual_fund_nav n
              WHERE n.scheme_code=CAST(personal_holdings.symbol AS bigint)
                AND n.source_code='AMFI' AND n.nav>0
                AND n.nav_date<= (now() AT TIME ZONE 'Asia/Kolkata')::date
                AND n.nav_date>?::date)
            """,nav.get(0).get("nav"),previous,nav.get(0).get("nav_date"),id,user,symbol,nav.get(0).get("nav_date"),nav.get(0).get("nav_date"));
        }else skipped.add(issue(symbol,"SCHEME_CODE_REQUIRED"));
      }catch(FeedHttp.ProviderHttpException ex){
        if(Set.of(401,403,429).contains(ex.status()))rejectedOwners.put(user,ex.reason());
        skipped.add(issue(symbol,ex.reason()));
      }catch(Exception ex){
        // Never expose arbitrary exception messages, URLs, or provider credentials.
        String reason="Market-data credential unavailable".equals(ex.getMessage())?
          "MARKET_DATA_CREDENTIAL_UNAVAILABLE":"PROVIDER_REFRESH_FAILED";
        skipped.add(issue(symbol,reason));
      }
    }
    Map<String,Object> result=new LinkedHashMap<>();
    result.put("updated",updated);result.put("history_synced",historySynced);
    result.put("total",rows.size());result.put("skipped",skipped);
    result.put("refreshed_at",Instant.now());
    return result;
  }

  private static Map<String,String> issue(String symbol,String reason){
    return Map.of("symbol",symbol,"reason",reason);
  }
}
