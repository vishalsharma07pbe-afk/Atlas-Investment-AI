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
          List<String> keys=jdbc.queryForList("""
            SELECT m.instrument_key FROM upstox_instrument_map m JOIN exchanges e ON e.code=m.exchange_code
            JOIN instruments i ON i.exchange_id=e.id AND i.symbol=m.trading_symbol AND i.isin=m.isin
            WHERE upper(m.trading_symbol)=upper(?) AND m.isin ~ '^IN[A-Z0-9]{10}$'
              AND m.instrument_type IN ('EQ','EQUITY') AND i.active AND i.series='EQ'
              AND i.listing_status='ACTIVE' AND i.instrument_type IN ('EQ','EQUITY','STOCK')
              AND NOT EXISTS(SELECT 1 FROM instruments other JOIN exchanges venue ON venue.id=other.exchange_id
                WHERE venue.code IN ('NSE','BSE') AND upper(other.symbol)=upper(m.trading_symbol)
                  AND other.active AND other.series='EQ' AND other.listing_status='ACTIVE'
                  AND other.isin IS DISTINCT FROM m.isin)
            ORDER BY CASE WHEN m.exchange_code='NSE' THEN 0 ELSE 1 END,m.instrument_key LIMIT 1
            """,String.class,symbol);
          if(keys.isEmpty()){skipped.add(issue(symbol,"INSTRUMENT_NOT_MAPPED"));continue;}
          String key=keys.get(0);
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
              // Never mark a possibly unfinished current-day candle complete.
              LocalDate end=today.minusDays(1);
              Map<String,Object> history=jdbc.queryForMap("""
                SELECT count(c.*) candle_count,max(c.candle_time)::date latest_date
                FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
                LEFT JOIN market_candles c ON c.instrument_id=i.id AND c.timeframe='1d'
                  AND c.is_complete AND c.quality_status IN ('VALIDATED_MANUAL','PROVIDER_VALIDATED')
                JOIN upstox_instrument_map m ON m.exchange_code=e.code AND m.trading_symbol=i.symbol AND m.isin=i.isin
                AND i.series='EQ' AND i.active AND i.listing_status='ACTIVE'
                WHERE m.instrument_key=? GROUP BY i.id
                """,key);
              long count=((Number)history.get("candle_count")).longValue();
              Object raw=history.get("latest_date");
              LocalDate latest=raw instanceof java.sql.Date d?d.toLocalDate():raw instanceof LocalDate d?d:null;
              if(count<21||latest==null||latest.isBefore(today.minusDays(5)))
                historySynced+=upstox.dailyCandles(user,key,today.minusMonths(6),end);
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
