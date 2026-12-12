package com.trading.market;
import com.fasterxml.jackson.databind.*;
import com.trading.api.*;
import java.math.*;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
@Service public class UpstoxFeedService {
 private final JdbcTemplate jdbc;private final FeedHttp http;private final VersionedVaultReader vault;
 private final ObjectMapper json=new ObjectMapper();
 @org.springframework.beans.factory.annotation.Value("${UPSTOX_ACCESS_TOKEN:}") String analyticsToken="";
 @org.springframework.beans.factory.annotation.Value("${MARKET_DATA_USAGE_RIGHTS_CONFIRMED:false}") boolean marketRights;
 @org.springframework.beans.factory.annotation.Value("${MARKET_DATA_ENTITLEMENT_CONFIRMED:false}") boolean marketEntitlement;
 boolean hasConfiguredMarketToken(){return marketRights&&marketEntitlement&&analyticsToken!=null&&!analyticsToken.isBlank();}
 // Market data access is distinct from account-specific holdings sync.
 private String marketToken(){
  if(!hasConfiguredMarketToken())throw new IllegalStateException("Market-data credential unavailable");
  return analyticsToken;
 }
 public UpstoxFeedService(JdbcTemplate jdbc,FeedHttp http,VersionedVaultReader vault){this.jdbc=jdbc;this.http=http;this.vault=vault;}
 private static final String MASTER="https://assets.upstox.com/market-quote/instruments/exchange/";
 static final String NSE_TICK_MASTER_REVISION="UPSTOX_INSTRUMENT_MASTER_NSE_TICK_V1";
 enum MasterFailure { INVALID_JSON, INVALID_ENVELOPE, DUPLICATE_KEY, NO_VALID_EQUITIES, REGISTRY_WRITE_FAILED, MAPPING_WRITE_FAILED, IDENTITY_CONFLICT }
 static final class MasterImportException extends IllegalStateException{
  private final String code;
  MasterImportException(String exchange,MasterFailure failure){
   super("UPSTOX_"+exchange+"_MASTER_"+failure.name());
   if(!Set.of("NSE","BSE").contains(exchange))throw new IllegalArgumentException("exchange");
   code="UPSTOX_"+exchange+"_MASTER_"+failure.name();
  }
  String code(){return code;}
 }
 @Transactional(rollbackFor=Exception.class)
 public int syncMaster()throws Exception{
  int count=0;
  for(String exchange:List.of("NSE","BSE")){
   // NSE's valid decompressed BOD JSON is currently larger than 40 MB. Keep a
   // strict ceiling, then retain only cash-equity identifiers used by holdings.
   byte[] payload=http.get(MASTER+exchange+".json.gz",null,60_000_000);
   JsonNode root;
   try{root=json.readTree(payload);}
   catch(java.io.IOException ex){throw new MasterImportException(exchange,MasterFailure.INVALID_JSON);}
   if(root==null||!root.isArray()||root.isEmpty())throw new MasterImportException(exchange,MasterFailure.INVALID_ENVELOPE);
   int accepted=0;
   Set<String> seen=new HashSet<>();
   // Retain the observed roster, not an inferred historical constituent list.
   boolean retainRoster=marketRights&&marketEntitlement;
   List<Object[]> roster=new ArrayList<>();
   OffsetDateTime observedAt=OffsetDateTime.now(ZoneOffset.UTC);
   for(JsonNode item:root){
    String key=item.path("instrument_key").asText(""),symbol=item.path("trading_symbol").asText("");
    String type=item.path("instrument_type").asText("");
    boolean equity=Set.of("EQ","EQUITY").contains(type)||("BSE".equals(exchange)&&Set.of("A","B").contains(type));
    if(!equity||
       !exchange.equals(item.path("exchange").asText(""))||!symbol.matches("[A-Za-z0-9._&-]{1,50}"))continue;
    String displayName=item.path("name").asText(item.path("short_name").asText(""));
    if(displayName.isBlank())displayName=null;
    else if(displayName.length()>240)displayName=displayName.substring(0,240);
    String isin=item.path("isin").asText("");
    if(!validEquityIdentity(exchange,key,isin))continue;
    if(key.matches("BSE_EQ[|][0-9]{1,10}")&&!key.equals("BSE_EQ|"+item.path("exchange_token").asText("")))continue;
    if(!seen.add(key))throw new MasterImportException(exchange,MasterFailure.DUPLICATE_KEY);
    boolean refreshNseTick=retainRoster&&"NSE".equals(exchange);
    BigDecimal tick=refreshNseTick&&"NSE_EQ".equals(item.path("segment").asText())?nseCashTickInr(item.path("tick_size")):null;
    String revision=refreshNseTick?NSE_TICK_MASTER_REVISION:"UPSTOX_INSTRUMENT_MASTER";
    Object[] observation={key,isin,symbol,type,securityType(item),false};
    if(retainRoster)roster.add(observation);
    // Do not relabel existing historical observations to a different security.
    int mapped;
    try{
     // An exchange can rename a security without changing its ISIN. The
     // existing exchange/ISIN identity owns the instrument ID and history.
     var identities=jdbc.queryForList("""
       SELECT i.id,i.series FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
       WHERE e.code=? AND i.isin=? AND (i.symbol<>? OR i.series IS DISTINCT FROM 'EQ')
       FOR UPDATE OF i
       """,exchange,isin,symbol);
     if(!identities.isEmpty()){
      if(identities.size()!=1||!"EQ".equals(identities.getFirst().get("series")))continue;
      mapped=jdbc.update("""
        UPDATE instruments i SET symbol=?,security_name=COALESCE(?,i.security_name),
          tick_size=CASE WHEN ? THEN ? ELSE i.tick_size END,
          instrument_type='EQ',listing_status='ACTIVE',active=true,
          source='UPSTOX',source_revision=?,updated_at=now()
        WHERE i.id=? AND i.isin=? AND i.series='EQ'
          AND NOT EXISTS(SELECT 1 FROM instruments other WHERE other.exchange_id=i.exchange_id
            AND other.symbol=? AND other.series='EQ' AND other.id<>i.id)
        """,symbol,displayName,refreshNseTick,tick,revision,identities.getFirst().get("id"),isin,symbol);
     }else mapped=jdbc.update("""
      INSERT INTO instruments(exchange_id,symbol,series,isin,security_name,instrument_type,tick_size,
        listing_status,active,source,source_revision,updated_at)
      VALUES ((SELECT id FROM exchanges WHERE code=?),?,'EQ',?,?,?,?,'ACTIVE',true,
        'UPSTOX',?,now())
      ON CONFLICT(exchange_id,symbol,series) DO UPDATE SET
        isin=EXCLUDED.isin,security_name=COALESCE(EXCLUDED.security_name,instruments.security_name),
        tick_size=CASE WHEN ? THEN EXCLUDED.tick_size ELSE instruments.tick_size END,
        instrument_type=EXCLUDED.instrument_type,listing_status='ACTIVE',active=true,
        source='UPSTOX',source_revision=EXCLUDED.source_revision,updated_at=now()
      WHERE instruments.isin=EXCLUDED.isin OR (instruments.isin IS NULL AND NOT EXISTS(
        SELECT 1 FROM market_candles c WHERE c.instrument_id=instruments.id))
      """,exchange,symbol,isin,displayName,"EQ",tick,revision,refreshNseTick);}
    catch(org.springframework.dao.DataAccessException ex){throw new MasterImportException(exchange,MasterFailure.REGISTRY_WRITE_FAILED);}
    if(mapped!=1)continue;
    int written;
    try{written=jdbc.update("""
      INSERT INTO upstox_instrument_map(instrument_key,exchange_code,isin,trading_symbol,instrument_type,display_name,security_type,security_observed_at)
      VALUES (?,?,?,?,?,?,?,now())
      ON CONFLICT(instrument_key) DO UPDATE SET isin=EXCLUDED.isin,trading_symbol=EXCLUDED.trading_symbol,
        instrument_type=EXCLUDED.instrument_type,display_name=EXCLUDED.display_name,updated_at=now(),
        security_type=EXCLUDED.security_type,security_observed_at=EXCLUDED.security_observed_at
      WHERE upstox_instrument_map.exchange_code=EXCLUDED.exchange_code
        AND (upstox_instrument_map.isin IS NULL OR upstox_instrument_map.isin=EXCLUDED.isin)
      """,key,exchange,isin,symbol,"EQ",displayName,securityType(item));}
    catch(org.springframework.dao.DataAccessException ex){throw new MasterImportException(exchange,MasterFailure.MAPPING_WRITE_FAILED);}
    if(written!=1)throw new MasterImportException(exchange,MasterFailure.IDENTITY_CONFLICT);
    observation[5]=true;
    count++;accepted++;
   }
   if(accepted==0)throw new MasterImportException(exchange,MasterFailure.NO_VALID_EQUITIES);
   if(retainRoster)captureMasterRoster(exchange,payload,observedAt,roster);
  }
  return count;
 }
 /** Both venue captures and the registry writes share the master import transaction.
  * A missing key is an observed roster difference, not a delisting event. */
 void captureMasterRoster(String exchange,byte[] payload,OffsetDateTime observedAt,List<Object[]> roster)throws java.security.NoSuchAlgorithmException{
  if(!marketRights||!marketEntitlement)return;
  if(!Set.of("NSE","BSE").contains(exchange)||roster.isEmpty()||roster.size()>20000)
    throw new IllegalArgumentException("MASTER_ROSTER_BOUND");
  String digest=HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(payload));
  LocalDate day=observedAt.atZoneSameInstant(MarketCalendarService.IST).toLocalDate();
  UUID capture=UUID.randomUUID();
  long mapped=roster.stream().filter(v->Boolean.TRUE.equals(v[5])).count();
  int inserted=jdbc.update("""
    INSERT INTO market_listing_master_receipts(id,exchange,observed_on,observed_at,source_sha256,observed_count,mapped_count)
    VALUES (?,?,?,?,?,?,?) ON CONFLICT(exchange,observed_on,source_sha256) DO NOTHING
    """,capture,exchange,day,observedAt,digest,roster.size(),mapped);
  if(inserted==1){
    List<Object[]> args=new ArrayList<>(roster.size());
    for(Object[] row:roster)args.add(new Object[]{capture,row[0],row[1],row[2],row[3],row[4],row[5]});
    int[] written=jdbc.batchUpdate("""
      INSERT INTO market_listing_master_observations(capture_id,instrument_key,isin,symbol,provider_type,security_type,registry_mapped)
      VALUES (?,?,?,?,?,?,?)
      """,args);
    if(written.length!=args.size()||Arrays.stream(written).anyMatch(n->n!=1&&n!=java.sql.Statement.SUCCESS_NO_INFO))
      throw new IllegalStateException("MASTER_ROSTER_INCOMPLETE");
  }
  jdbc.update("DELETE FROM market_listing_master_receipts WHERE observed_on<?",day.minusDays(1100));
 }
 static String securityType(JsonNode item){
  String type=item.path("security_type").asText("");
  return Set.of("NORMAL","SME","RELIST","PCA","IPO").contains(type)?type:"UNKNOWN";
 }
 // The NSE cash BOD master carries whole paise. The registry stores INR.
 // An unfamiliar unit or segment cannot supply an executable price increment.
 static BigDecimal nseCashTickInr(JsonNode value){
  if(!value.isNumber()||!Double.isFinite(value.asDouble()))return null;
  BigDecimal paise=value.decimalValue().stripTrailingZeros();
  if(paise.signum()<=0||paise.compareTo(BigDecimal.valueOf(1000))>0||paise.scale()>0)return null;
  return paise.movePointLeft(2);
 }
 static boolean validEquityIdentity(String exchange,String key,String isin){
  return isin.matches("IN[A-Z0-9]{9}[0-9]") && (
    ("NSE".equals(exchange)&&key.equals("NSE_EQ|"+isin))||
    ("BSE".equals(exchange)&&(key.equals("BSE_EQ|"+isin)||key.matches("BSE_EQ\\|[0-9]{1,10}"))));
 }
 public List<Map<String,Object>> search(String q){
  String term=q.trim();if(term.length()<1||term.length()>100)throw new IllegalArgumentException("Search must be 1..100 characters");
  return jdbc.queryForList("""
    WITH matches AS (
      SELECT instrument_key,exchange_code,isin,trading_symbol,instrument_type,display_name,updated_at,
        row_number() OVER (PARTITION BY lower(trading_symbol) ORDER BY
          CASE WHEN exchange_code='NSE' THEN 0 ELSE 1 END,instrument_key) exchange_preference
      FROM upstox_instrument_map
      WHERE trading_symbol ILIKE ? OR isin ILIKE ? OR display_name ILIKE ?
    )
    SELECT instrument_key,exchange_code,isin,trading_symbol,instrument_type,display_name,updated_at
    FROM matches WHERE exchange_preference=1
    ORDER BY CASE
      WHEN lower(trading_symbol)=lower(?) THEN 0
      WHEN lower(trading_symbol) LIKE lower(?) THEN 1
      WHEN lower(display_name) LIKE lower(?) THEN 2
      ELSE 3 END,
      CASE WHEN exchange_code='NSE' THEN 0 ELSE 1 END,
      length(trading_symbol),trading_symbol
    LIMIT 20
    ""","%"+term+"%","%"+term+"%","%"+term+"%",term,term+"%",term+"%");
 }
 private String token(UUID user){String t=vault.decrypt(user,"UPSTOX");if(t==null||t.isBlank())throw new IllegalStateException("Upstox credential unavailable");return t;}
 private static int fiscalYear(LocalDate day){return day.getYear()-(day.getMonthValue()<4?1:0);}
 private static void validateCompletedTradeDate(LocalDate day){
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  if(day==null||!day.isBefore(today)||day.isBefore(LocalDate.of(fiscalYear(today)-2,4,1)))
    throw new IllegalArgumentException("Choose a completed date within the last three financial years");
 }
 private ObjectReader accountStatementReader(){
  return json.reader().with(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS,
      DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY,DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
 }
 JsonNode readAccountEvidence(String path,String credential,int limit)throws Exception{
  String response=http.text("https://api.upstox.com"+path,credential,limit);
  try{
   JsonNode body=accountStatementReader().readTree(response);
   if(body!=null&&"success".equals(body.path("status").asText())
       &&(body.path("errors").isMissingNode()||body.path("errors").isNull()))return body;
  }catch(com.fasterxml.jackson.core.JsonProcessingException invalid){
   // A parser diagnostic may include private fields from the provider body.
  }
  throw new IllegalStateException("Broker account evidence unavailable");
 }
 String requiredAccountCredential(UUID owner){return token(owner);}
 public Map<String,Object> compareHistoricalFills(UUID owner,LocalDate day)throws Exception{
  validateCompletedTradeDate(day);
  var fills=historicalFills(day,token(owner));
  var journal=jdbc.queryForList("""
      SELECT symbol,transaction_type,quantity,unit_price,cash_amount,source_reference
      FROM portfolio_transactions WHERE user_id=? AND transaction_date=? AND asset_type='EQUITY'
      AND transaction_type IN ('BUY','SELL') ORDER BY id LIMIT 5001
      """,owner,day);
  return fills.compare(journal);
 }
 record ReportedExecutions(String account,List<BrokerFillComparison.Execution> fills){}
 ReportedExecutions readEquityExecutions(UUID owner,LocalDate day)throws Exception{
  validateCompletedTradeDate(day);
  String credential=token(owner);
  return new ReportedExecutions(accountIdentity(credential),historicalFills(day,credential).completeExecutions());
 }
 private String accountIdentity(String credential)throws Exception{
  JsonNode profile=readAccountEvidence("/v2/user/profile",credential,65_536);
  JsonNode identity=profile.path("data").path("user_id");
  if(!"UPSTOX".equals(profile.path("data").path("broker").asText())
      ||!identity.isTextual()||!identity.textValue().matches("[A-Za-z0-9_-]{1,64}"))
    throw new IllegalStateException("Broker account identity unavailable");
  return identity.textValue();
 }

 record RealizedEquity(String account,List<BrokerRealizedEquity.Line> lines){}
 RealizedEquity readRealizedEquity(UUID owner,LocalDate day)throws Exception{
  validateCompletedTradeDate(day);
  String credential=token(owner),account=accountIdentity(credential);
  String window=equityReportWindow(day);
  String base="/v2/trade/profit-loss/";
  var initial=BrokerRealizedEquity.metadata(readAccountEvidence(base+"metadata"+window,credential,65_536));
  var report=new BrokerRealizedEquity(day,initial);
  for(int page=1;page<=initial.pages();page++)
   report.accept(readAccountEvidence(base+"data"+window+"&page_number="+page+"&page_size="+initial.pageSize(),credential,2_000_000),page);
  var current=BrokerRealizedEquity.metadata(readAccountEvidence(base+"metadata"+window,credential,65_536));
  return new RealizedEquity(account,report.complete(current));
 }
 private BrokerFillComparison historicalFills(LocalDate day,String credential)throws Exception{
  var fills=new BrokerFillComparison(day);
  String path="/v2/charges/historical-trades?segment=EQ&start_date="+day+
      "&end_date="+day+"&page_size="+BrokerFillComparison.PAGE_SIZE+"&page_number=";
  for(int page=1;;page++){
    JsonNode body=readAccountEvidence(path+page,credential,2_000_000);
    if(!fills.accept(body))break;
  }
  return fills;
 }
 public Map<String,Object> reportEquityCharges(UUID owner,LocalDate day)throws Exception{
  validateCompletedTradeDate(day);
  String path="/v2/trade/profit-loss/charges"+equityReportWindow(day);
  JsonNode body=readAccountEvidence(path,token(owner),65_536);
  JsonNode breakdown=body.path("data").path("charges_breakdown");
  BigDecimal total=reportedCharge(breakdown.path("total"));
  BigDecimal parts=reportedCharge(breakdown.path("brokerage"));
  JsonNode taxes=breakdown.path("taxes"),charges=breakdown.path("charges");
  for(String name:List.of("gst","stt","stamp_duty"))parts=parts.add(reportedCharge(taxes.path(name)));
  for(String name:List.of("transaction","clearing","others","sebi_turnover","demat_transaction"))
    parts=parts.add(reportedCharge(charges.path(name)));
  // IPFT is explicitly nullable in the publisher's response. The total
  // still has to reconcile to the numeric components actually reported.
  if(!charges.path("ipft").isNull())parts=parts.add(reportedCharge(charges.path("ipft")));
  if(total.subtract(parts).abs().compareTo(new BigDecimal("0.01"))>0)
    throw new IllegalStateException("Broker charge components do not reconcile");
  return Map.of("status","BROKER_EQ_CHARGES_REPORTED","report_date",day,"currency","INR","total",total,
      "settlement_verified",false);
 }
 private static String equityReportWindow(LocalDate day){
  int year=fiscalYear(day);
  String fy=String.format(Locale.ROOT,"%02d%02d",year%100,(year+1)%100);
  String date=BrokerRealizedEquity.DATE_FORMAT.format(day);
  return "?segment=EQ&financial_year="+fy+"&from_date="+date+"&to_date="+date;
 }
 public Map<String,Object> reportBrokerCash(UUID owner)throws Exception{
  String credential=token(owner);
  JsonNode funds=readAccountEvidence("/v3/user/get-funds-and-margin",credential,65_536).path("data");
  JsonNode cash=funds.path("available_to_trade").path("cash_available_to_trade");
  BigDecimal cashAvailable=brokerCash(cash.path("total"));
  BigDecimal stockSaleCredit=brokerCash(cash.path("cash").path("amount_from_stock_sale"));
  if(stockSaleCredit.signum()<0)throw new IllegalStateException("Invalid stock sale credit");
  JsonNode neft=readAccountEvidence("/v2/user/payments/payout/modes",credential,65_536).path("data").path("neft");
  String mode=neft.path("status").asText();
  if(!Set.of("ENABLED","DISABLED").contains(mode)||!"INR".equals(neft.path("currency").asText())
      ||!neft.path("eligible").isBoolean())throw new IllegalStateException("Invalid broker cash eligibility");
  var result=new LinkedHashMap<String,Object>();
  result.put("status","BROKER_CASH_REPORTED");
  result.put("currency","INR");
  result.put("observed_at",Instant.now());
  result.put("cash_available_to_trade",cashAvailable);
  result.put("stock_sale_credit",stockSaleCredit);
  result.put("withdrawable_amount",null);
  if(neft.path("eligible").asBoolean()){
    BigDecimal minimum=brokerCash(neft.path("min_amount")),maximum=brokerCash(neft.path("max_amount"));
    BigDecimal available=brokerCash(neft.path("eligible_amount"));
    if(!"ENABLED".equals(mode)||minimum.signum()<=0||maximum.compareTo(minimum)<0||available.compareTo(minimum)<0)
      throw new IllegalStateException("Inconsistent broker cash eligibility");
    result.put("withdrawable_amount",available.min(maximum));
  }
  result.put("settlement_verified",false);
  return result;
 }
 private static BigDecimal brokerCash(JsonNode value){
  if(!value.isNumber())throw new IllegalStateException("Missing broker cash amount");
  BigDecimal amount=value.decimalValue();
  if(amount.abs().compareTo(BigDecimal.TEN.pow(12))>=0||amount.stripTrailingZeros().scale()>8)
    throw new IllegalStateException("Invalid broker cash amount");
  return amount;
 }
 private static BigDecimal reportedCharge(JsonNode value){
  if(!value.isNumber())throw new IllegalStateException("Incomplete broker charge components");
  BigDecimal amount=value.decimalValue();
  if(amount.signum()<0||amount.compareTo(BigDecimal.TEN.pow(12))>=0||amount.stripTrailingZeros().scale()>8)
    throw new IllegalStateException("Invalid broker charge component");
  return amount;
 }
 public JsonNode quote(UUID user,String key)throws Exception{
  if(!Integer.valueOf(1).equals(jdbc.queryForObject("""
      SELECT count(*) FROM upstox_instrument_map m JOIN exchanges e ON e.code=m.exchange_code
      JOIN instruments i ON i.exchange_id=e.id AND i.symbol=m.trading_symbol AND i.isin=m.isin
      WHERE m.instrument_key=? AND m.isin ~ '^IN[A-Z0-9]{10}$' AND m.instrument_type IN ('EQ','EQUITY')
        AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
        AND i.instrument_type IN ('EQ','EQUITY','STOCK')
      """,Integer.class,key)))throw new IllegalArgumentException("Exact equity registry mapping required");
  String url="https://api.upstox.com/v3/market-quote/quotes?instrument_key="+URLEncoder.encode(key,StandardCharsets.UTF_8);
  JsonNode body=json.readTree(http.text(url,marketToken(),2_000_000));
  if(!"success".equals(body.path("status").asText()))throw new IllegalStateException("Provider rejected quote");
  JsonNode data=body.path("data");
  if(!data.isObject()||data.size()!=1)throw new IllegalStateException("Invalid quote response");
  JsonNode quote=data.elements().next();
  if(!key.equals(quote.path("instrument_token").asText(""))||!quote.path("last_price").isNumber())
    throw new IllegalStateException("Quote identity or price invalid");
  BigDecimal ltp=quote.path("last_price").decimalValue();
  if(ltp.signum()<=0)throw new IllegalStateException("Invalid price");
  // The V3 timestamp is response generation time, not last trade time.
  Instant received=Instant.now(),timestamp,responseTime;
  try{
    String tradeTime=quote.path("last_trade_time").asText("");
    if(!tradeTime.matches("[0-9]{13}"))throw new IllegalArgumentException();
    timestamp=Instant.ofEpochMilli(Long.parseLong(tradeTime));
    responseTime=OffsetDateTime.parse(quote.path("timestamp").asText()).toInstant();
    if(timestamp.isAfter(received)||timestamp.isAfter(responseTime)||responseTime.isAfter(received.plusSeconds(5)))
      throw new IllegalArgumentException();
  }catch(RuntimeException ex){throw new IllegalStateException("Provider quote timestamp invalid");}
  BigDecimal previousClose=quote.path("prev_close_price").isNumber()?quote.path("prev_close_price").decimalValue():null;
  if(previousClose!=null&&previousClose.signum()<=0)previousClose=null;
  jdbc.update("""
    INSERT INTO upstox_market_quotes(instrument_key,ltp,source_code,quoted_at) VALUES (?,?,'UPSTOX',?)
    ON CONFLICT(instrument_key) DO UPDATE SET ltp=EXCLUDED.ltp,quoted_at=EXCLUDED.quoted_at,received_at=now()
    WHERE upstox_market_quotes.quoted_at<EXCLUDED.quoted_at
    """,key,ltp,java.sql.Timestamp.from(timestamp));
  var result=json.createObjectNode().put("instrument_key",key).put("ltp",ltp).put("as_of",timestamp.toString())
    .put("received_at",received.toString()).put("source","UPSTOX").put("timestamp_basis","LAST_TRADE_TIME");
  if(previousClose!=null)result.put("previous_close",previousClose);
  var daily=quote.path("ohlc");
  if(daily.path("ts").isIntegralNumber()&&daily.path("close").isNumber()
      &&daily.path("low").isNumber()&&daily.path("high").isNumber()){
    Instant candle=Instant.ofEpochMilli(daily.path("ts").asLong());
    LocalDate date=candle.atZone(MarketCalendarService.IST).toLocalDate();
    BigDecimal close=daily.path("close").decimalValue(),low=daily.path("low").decimalValue(),high=daily.path("high").decimalValue();
    if(!candle.isAfter(timestamp)&&date.equals(timestamp.atZone(MarketCalendarService.IST).toLocalDate())
        &&low.signum()>0&&low.compareTo(close)<=0&&close.compareTo(high)<=0)
      result.putObject("daily_close").put("date",date.toString()).put("price",close);
  }
  return result;
 }
 public int intradayCandles(UUID user,String key,String timeframe,LocalDate from,LocalDate to)throws Exception{
  if(!Set.of("1minute","15minute").contains(timeframe))throw new IllegalArgumentException("Unsupported timeframe");
  if(from.isAfter(to)||from.isBefore(LocalDate.now().minusDays(30)))throw new IllegalArgumentException("Invalid intraday range");
  return ingestCandles(marketToken(),key,from,to,timeframe);
 }
 // A fully rejected response must retain its audit receipt; unexpected
 // exceptions still roll back the transaction and release the identity lock.
 private static final class NoValidCandlesException extends IllegalStateException {
  NoValidCandlesException(){super("Provider returned no valid candles");}
 }
 @Transactional(rollbackFor=Exception.class,noRollbackFor=NoValidCandlesException.class)
 public int dailyCandles(UUID user,String key,LocalDate from,LocalDate to)throws Exception{
  return ingestCandles(marketToken(),key,from,to,"1d");
 }
 /** Operator-configured market-data credential only; never exposed through an HTTP endpoint. */
 @Transactional(rollbackFor=Exception.class,noRollbackFor=NoValidCandlesException.class)
 int discoveryDailyCandles(String accessToken,String key,LocalDate from,LocalDate to)throws Exception{
  if(accessToken==null||accessToken.isBlank())throw new IllegalStateException("Discovery credential unavailable");
  if(!to.isBefore(LocalDate.now(MarketCalendarService.IST)))throw new IllegalArgumentException("Only completed prior dates are allowed");
  return ingestCandles(accessToken,key,from,to,"1d");
 }
 static final String PRICE_BASIS="UPSTOX_V3_PRICE_ADJUSTED_V1";
 @org.springframework.beans.factory.annotation.Value("${ATLAS_UPSTOX_PRICE_ADJUSTED_NSE_CONFIRMED:false}") boolean adjustedNse;
 @org.springframework.beans.factory.annotation.Value("${ATLAS_UPSTOX_PRICE_ADJUSTED_BSE_CONFIRMED:false}") boolean adjustedBse;
 boolean adjustedDiscoveryEnabled(String exchange){
  return marketRights&&marketEntitlement&&("NSE".equals(exchange)?adjustedNse:"BSE".equals(exchange)&&adjustedBse);
 }
 record PriceBar(Instant time,LocalDate date,BigDecimal open,BigDecimal high,BigDecimal low,BigDecimal close,long volume){}
 // A provider price-adjusted window is NOT a dividend-reinvested total-return series.
 // Validate the complete response before writing any row; never infer the basis
 // from the size of a price jump or relabel previously stored bytes.
 static List<PriceBar> validatedPriceWindow(JsonNode body,LocalDate from,LocalDate to){
  return validatedDailyWindow(body,from,to,true);
 }
 static List<PriceBar> validatedDailyWindow(JsonNode body,LocalDate from,LocalDate to,boolean adjusted){
  if(!"success".equals(body.path("status").asText()))throw new IllegalArgumentException("INVALID_PRICE_WINDOW");
  JsonNode rows=body.path("data").path("candles");
  if(!rows.isArray()||rows.size()>850||(adjusted&&rows.isEmpty()))throw new IllegalArgumentException("INVALID_PRICE_WINDOW");
  TreeMap<LocalDate,PriceBar> result=new TreeMap<>();
  for(JsonNode row:rows){
   if(!row.isArray()||row.size()<6)throw new IllegalArgumentException("INVALID_PRICE_BAR");
   OffsetDateTime time=OffsetDateTime.parse(row.get(0).asText());
   var local=time.atZoneSameInstant(MarketCalendarService.IST);
   LocalDate date=local.toLocalDate();
   if((adjusted&&!local.toLocalTime().equals(LocalTime.MIDNIGHT))||date.isBefore(from)||date.isAfter(to))throw new IllegalArgumentException("INVALID_PRICE_DATE");
   for(int i=1;i<=4;i++)if(!row.get(i).isNumber())throw new IllegalArgumentException("INVALID_PRICE_OHLC");
   BigDecimal o=row.get(1).decimalValue(),h=row.get(2).decimalValue(),l=row.get(3).decimalValue(),c=row.get(4).decimalValue();
   if(l.signum()<=0||h.compareTo(o)<0||h.compareTo(c)<0||l.compareTo(o)>0||l.compareTo(c)>0||h.compareTo(l)<0||
      !row.get(5).isIntegralNumber()||!row.get(5).canConvertToLong()||row.get(5).asLong()<0)throw new IllegalArgumentException("INVALID_PRICE_OHLCV");
   if(result.putIfAbsent(date,new PriceBar(time.toInstant(),date,o,h,l,c,row.get(5).asLong()))!=null)throw new IllegalArgumentException("DUPLICATE_PRICE_DATE");
  }
  if(adjusted&&!result.lastKey().equals(to))throw new IllegalArgumentException("MISSING_TARGET_SESSION");
  return List.copyOf(result.values());
 }
 /** Fenced raw daily recovery. A valid partial response may fill older
  * dates, but the scheduler still requires the target date for success.
  * No partial write of a malformed or conflicting response is allowed. */
 @Transactional(rollbackFor=Exception.class)
 public int discoveryClaimedRawWindow(String accessToken,String key,String exchange,long instrument,UUID claim,LocalDate from,LocalDate to)throws Exception{
  if(!hasConfiguredMarketToken()||!analyticsToken.equals(accessToken)||!Set.of("NSE","BSE").contains(exchange)
      ||key==null||!key.startsWith(exchange+"_EQ|")||from.isBefore(to.minusMonths(15))||from.isAfter(to)
      ||!to.isBefore(LocalDate.now(MarketCalendarService.IST)))
    throw new IllegalStateException("RAW_WINDOW_NOT_AUTHORIZED");
  String url="https://api.upstox.com/v3/historical-candle/"+URLEncoder.encode(key,StandardCharsets.UTF_8)+"/days/1/"+to+"/"+from;
  var bars=validatedDailyWindow(json.readTree(http.text(url,accessToken,8_000_000)),from,to,false);
  // Never accept a late response after the instrument identity or lease has
  // changed. Serialize with adjusted writes and manual imports on the row.
  var mapped=jdbc.queryForList("""
    SELECT i.id,i.listed_on,i.delisted_on FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    JOIN discovery_quote_universe m ON m.instrument_id=i.id AND m.exchange=e.code AND m.isin=i.isin
    JOIN discovery_history_attempts a ON a.instrument_id=i.id
    WHERE i.id=? AND e.code=? AND m.instrument_key=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
      AND a.claim_token=? AND a.status='RUNNING' AND a.target_session=? AND a.next_attempt_at>now()
    FOR UPDATE OF i,a
    """,instrument,exchange,key,claim,to);
  if(mapped.size()!=1)throw new IllegalStateException("RAW_WINDOW_CLAIM_LOST");
  if(bars.isEmpty())return 0;
  var identity=mapped.getFirst();
  LocalDate listed=asLocalDate(identity.get("listed_on")),delisted=asLocalDate(identity.get("delisted_on"));
  if(bars.stream().anyMatch(b->(listed!=null&&b.date().isBefore(listed))||(delisted!=null&&!b.date().isBefore(delisted))))
    throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code='UPSTOX'",Long.class);
  if(Boolean.TRUE.equals(jdbc.queryForObject("""
    SELECT EXISTS(SELECT 1 FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND adjustment_status='ADJUSTED')
    """,Boolean.class,instrument)))throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
  var existing=jdbc.queryForList("""
    SELECT candle_time,source_id,quality_status,adjustment_status,open,high,low,close,volume,
      EXISTS(SELECT 1 FROM exchange_archive_observations obs JOIN data_sources ds ON ds.id=obs.source_id
       WHERE obs.instrument_id=c.instrument_id AND obs.session_date=(c.candle_time AT TIME ZONE 'Asia/Kolkata')::date
         AND obs.source_id=c.source_id AND obs.ingestion_run_id=c.ingestion_run_id
         AND ((ds.source_code=? AND c.source_revision=?) OR (ds.source_code='GROWW' AND c.source_revision='GROWW_REVIEWED_RAW_V1'))
         AND (obs.open,obs.high,obs.low,obs.close,obs.volume)=(c.open,c.high,c.low,c.close,c.volume)) AS retained_archive
    FROM market_candles c WHERE instrument_id=? AND timeframe='1d'
      AND candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
      AND candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
    FOR UPDATE OF c
    """,exchange+"_BHAVCOPY",exchange+"_UDIFF_RAW_V1",instrument,from,to);
  var byDate=new HashMap<LocalDate,PriceBar>();for(var b:bars)byDate.put(b.date(),b);
  verifyRetainedRawPrices(retainedRaw(instrument,exchange,from,to),byDate);
  Set<LocalDate> existingDates=new HashSet<>(),retainedDates=new HashSet<>();
  for(var old:existing){
    Object t=old.get("candle_time");
    Instant at=t instanceof java.sql.Timestamp ts?ts.toInstant():t instanceof OffsetDateTime dt?dt.toInstant():null;
    if(at==null)throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
    LocalDate date=at.atZone(MarketCalendarService.IST).toLocalDate();
    if(!existingDates.add(date))throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
    var incoming=byDate.get(date);
    // Independent archive dates remain untouched. An exact match can be
    // skipped; divergent raw observations must not silently coexist.
    if(incoming!=null&&Boolean.TRUE.equals(old.get("retained_archive"))){
      if(!archiveMatchesRaw(old,incoming))throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
      retainedDates.add(date);continue;
    }
    // Partial responses may omit older stored days; never replace their basis.
    if(incoming!=null&&(!incoming.time().equals(at)||((Number)old.get("source_id")).longValue()!=source
        ||!"PROVIDER_VALIDATED".equals(old.get("quality_status"))||!"RAW_UNADJUSTED".equals(old.get("adjustment_status"))))
      throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
  }
  bars=bars.stream().filter(b->!retainedDates.contains(b.date())).toList();
  if(bars.isEmpty())return 0;
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,source_revision)
    VALUES (?,'upstox-v3-raw-discovery-window','RUNNING',now(),'UPSTOX_V3_RAW_DISCOVERY_V1') RETURNING id
    """,UUID.class,source);
  var args=new ArrayList<Object[]>();
  for(var b:bars)args.add(new Object[]{instrument,java.sql.Timestamp.from(b.time()),source,run,b.open(),b.high(),b.low(),b.close(),b.volume()});
  int[] written=jdbc.batchUpdate("""
    INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
    VALUES (?,'1d',?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
    ON CONFLICT(instrument_id,timeframe,candle_time) DO UPDATE SET open=EXCLUDED.open,high=EXCLUDED.high,low=EXCLUDED.low,close=EXCLUDED.close,volume=EXCLUDED.volume,
      ingestion_run_id=EXCLUDED.ingestion_run_id,is_complete=true,
      received_at=CASE WHEN (market_candles.open,market_candles.high,market_candles.low,market_candles.close,market_candles.volume,market_candles.is_complete)
        IS DISTINCT FROM (EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.is_complete)
        THEN now() ELSE market_candles.received_at END,
      revision=CASE WHEN (market_candles.open,market_candles.high,market_candles.low,market_candles.close,market_candles.volume,market_candles.is_complete)
        IS DISTINCT FROM (EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.is_complete)
        THEN market_candles.revision+1 ELSE market_candles.revision END
    WHERE market_candles.source_id=EXCLUDED.source_id AND market_candles.quality_status='PROVIDER_VALIDATED'
      AND market_candles.adjustment_status='RAW_UNADJUSTED'
    """,args);
  if(written.length!=bars.size()||Arrays.stream(written).anyMatch(n->n!=1))
    throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
  int count=written.length;
  jdbc.update("UPDATE ingestion_runs SET status='SUCCESS',finished_at=now(),records_seen=?,records_written=?,failure_count=0 WHERE id=?",count,count,run);
  jdbc.update("INSERT INTO instrument_source_freshness(instrument_id,source_id,last_synced_at,latest_candle_at) VALUES (?,?,now(),(SELECT max(candle_time) FROM market_candles WHERE instrument_id=? AND timeframe='1d')) ON CONFLICT(instrument_id,source_id) DO UPDATE SET last_synced_at=now(),latest_candle_at=EXCLUDED.latest_candle_at",instrument,source,instrument);
  return count;
 }
 static boolean archiveMatchesRaw(Map<String,Object> old,PriceBar incoming){
   return Boolean.TRUE.equals(old.get("retained_archive"))
      &&"RAW_UNADJUSTED".equals(old.get("adjustment_status"))&&"PROVIDER_VALIDATED".equals(old.get("quality_status"))
      &&sameRawPrices(old,incoming);
 }
 static boolean sameRawPrices(Map<String,Object> old,PriceBar incoming){
   return old.get("open") instanceof BigDecimal o&&o.compareTo(incoming.open())==0
      &&old.get("high") instanceof BigDecimal h&&h.compareTo(incoming.high())==0
      &&old.get("low") instanceof BigDecimal l&&l.compareTo(incoming.low())==0
      &&old.get("close") instanceof BigDecimal c&&c.compareTo(incoming.close())==0
      &&old.get("volume") instanceof Number v&&v.longValue()==incoming.volume();
 }
 private List<Map<String,Object>> retainedRaw(long instrument,String exchange,LocalDate from,LocalDate to){
   return jdbc.queryForList("""
     SELECT obs.session_date,obs.open,obs.high,obs.low,obs.close,obs.volume
     FROM exchange_archive_observations obs JOIN data_sources ds ON ds.id=obs.source_id
     WHERE obs.instrument_id=? AND ds.source_code IN (?,'GROWW') AND obs.session_date BETWEEN ? AND ?
     """,instrument,exchange+"_BHAVCOPY",from,to);
 }
 static void verifyRetainedRawPrices(List<Map<String,Object>> retained,Map<LocalDate,PriceBar> incoming){
   for(var row:retained){
     LocalDate day=asLocalDate(row.get("session_date"));
     if(day==null)throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
     var bar=incoming.get(day);
     if(bar!=null&&!sameRawPrices(row,bar))throw new IllegalStateException("RAW_WINDOW_PROTECTED_OR_CONFLICTING");
   }
 }
 static void verifyRetainedAdjustedCoverage(List<Map<String,Object>> retained,Set<LocalDate> incoming){
   // Raw and adjusted prices have different bases. Compare exact session
   // coverage, not numerical equality or an invented adjustment factor.
   for(var row:retained){
     LocalDate day=asLocalDate(row.get("session_date"));
     if(day==null||!incoming.contains(day))throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE");
   }
 }
 private static LocalDate asLocalDate(Object value){
   return value instanceof java.sql.Date d?d.toLocalDate():value instanceof LocalDate d?d:null;
 }
 /** Complete-window refresh of provider-attested split/bonus/demerger-adjusted
  * daily prices. Operator opt-in, exact venue identity and lease required.
  * No automatic relabeling, no transformation or dividend adjustment. */
 @Transactional(rollbackFor=Exception.class)
 public int discoveryAdjustedWindow(String accessToken,String key,String exchange,long instrument,UUID claim,LocalDate from,LocalDate to)throws Exception{
  if(!adjustedDiscoveryEnabled(exchange)||accessToken==null||accessToken.isBlank()||!accessToken.equals(analyticsToken)
      ||!key.startsWith(exchange+"_EQ|")||!from.equals(to.minusMonths(30))||!to.isBefore(LocalDate.now(MarketCalendarService.IST)))
    throw new IllegalStateException("ADJUSTED_WINDOW_NOT_AUTHORIZED");
  String url="https://api.upstox.com/v3/historical-candle/"+URLEncoder.encode(key,StandardCharsets.UTF_8)+"/days/1/"+to+"/"+from;
  var bars=validatedPriceWindow(json.readTree(http.text(url,accessToken,8_000_000)),from,to);
  // Recheck mapping and lease after the network request; transaction rollback
  // protects the entire existing series if any conflict occurs.
  var mapped=jdbc.queryForList("""
    SELECT i.id,i.listed_on,i.delisted_on FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    JOIN discovery_quote_universe m ON m.instrument_id=i.id AND m.exchange=e.code AND m.isin=i.isin
    JOIN discovery_history_attempts a ON a.instrument_id=i.id
    WHERE i.id=? AND e.code=? AND m.instrument_key=? AND i.active AND i.series='EQ' AND i.listing_status='ACTIVE'
      AND a.claim_token=? AND a.status='RUNNING' AND a.target_session=? AND a.next_attempt_at>now()
    FOR UPDATE OF i,a
    """,instrument,exchange,key,claim,to);
  if(mapped.size()!=1)throw new IllegalStateException("ADJUSTED_WINDOW_CLAIM_LOST");
  var identity=mapped.getFirst();
  LocalDate listed=asLocalDate(identity.get("listed_on")),delisted=asLocalDate(identity.get("delisted_on"));
  if(bars.stream().anyMatch(b->(listed!=null&&b.date().isBefore(listed))||(delisted!=null&&!b.date().isBefore(delisted))))
    throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE");
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code='UPSTOX'",Long.class);
  var existing=jdbc.queryForList("""
    SELECT candle_time,source_id,quality_status,adjustment_status,source_revision,
      EXISTS(SELECT 1 FROM exchange_archive_observations obs JOIN data_sources ds ON ds.id=obs.source_id
       WHERE obs.instrument_id=c.instrument_id AND obs.session_date=(c.candle_time AT TIME ZONE 'Asia/Kolkata')::date
         AND obs.source_id=c.source_id AND obs.ingestion_run_id=c.ingestion_run_id
         AND ((ds.source_code=? AND c.source_revision=?) OR (ds.source_code='GROWW' AND c.source_revision='GROWW_REVIEWED_RAW_V1'))
         AND (obs.open,obs.high,obs.low,obs.close,obs.volume)=(c.open,c.high,c.low,c.close,c.volume)) AS retained_archive
    FROM market_candles c WHERE instrument_id=? AND timeframe='1d'
      AND candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
      AND candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
    FOR UPDATE OF c
    """,exchange+"_BHAVCOPY",exchange+"_UDIFF_RAW_V1",instrument,from,to);
  Set<Instant> times=new HashSet<>();Set<LocalDate> dates=new HashSet<>(),seenDates=new HashSet<>();
  for(var b:bars){times.add(b.time());dates.add(b.date());}
  verifyRetainedAdjustedCoverage(retainedRaw(instrument,exchange,from,to),dates);
  List<Instant> archiveProjections=new ArrayList<>();
  for(var old:existing){
   Object t=old.get("candle_time");
   Instant instant=t instanceof java.sql.Timestamp ts?ts.toInstant():t instanceof OffsetDateTime dt?dt.toInstant():null;
   if(instant==null||!seenDates.add(instant.atZone(MarketCalendarService.IST).toLocalDate()))
     throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE");
   if(Boolean.TRUE.equals(old.get("retained_archive"))){
     // An explicit adjusted-basis acquisition may replace only the chart
     // projection, never the independently retained raw archive evidence.
     if(!"RAW_UNADJUSTED".equals(old.get("adjustment_status"))||
        !"PROVIDER_VALIDATED".equals(old.get("quality_status"))||
        !dates.contains(instant.atZone(MarketCalendarService.IST).toLocalDate()))
       throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE");
     archiveProjections.add(instant);continue;
   }
   if(!times.contains(instant)||((Number)old.get("source_id")).longValue()!=source||
       !"PROVIDER_VALIDATED".equals(old.get("quality_status"))||
       ("ADJUSTED".equals(old.get("adjustment_status"))&&!PRICE_BASIS.equals(old.get("source_revision"))))
     throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE");
  }
  for(Instant projection:archiveProjections){
    if(jdbc.update("""
      DELETE FROM market_candles WHERE instrument_id=? AND timeframe='1d' AND candle_time=?
        AND adjustment_status='RAW_UNADJUSTED' AND quality_status='PROVIDER_VALIDATED'
        AND ((source_revision=? AND source_id=(SELECT id FROM data_sources WHERE source_code=?)) OR (source_revision='GROWW_REVIEWED_RAW_V1' AND source_id=(SELECT id FROM data_sources WHERE source_code='GROWW')))
      """,instrument,java.sql.Timestamp.from(projection),exchange+"_UDIFF_RAW_V1",exchange+"_BHAVCOPY")!=1)
      throw new IllegalStateException("ADJUSTED_WINDOW_PROTECTED_OR_INCOMPLETE");
  }
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,source_revision)
    VALUES (?,'upstox-v3-price-adjusted-window','RUNNING',now(),?) RETURNING id
    """,UUID.class,source,PRICE_BASIS);
  // Batch the already validated full window instead of issuing one JDBC
  // round trip per daily bar. All row-level conflict predicates are retained.
  var args=new ArrayList<Object[]>();
  for(var b:bars)args.add(new Object[]{instrument,java.sql.Timestamp.from(b.time()),source,run,b.open(),b.high(),b.low(),b.close(),b.volume(),PRICE_BASIS});
  int[] writtenRows=jdbc.batchUpdate("""
     INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status,source_revision)
     VALUES (?,'1d',?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','ADJUSTED',?)
     ON CONFLICT(instrument_id,timeframe,candle_time) DO UPDATE SET open=EXCLUDED.open,high=EXCLUDED.high,low=EXCLUDED.low,close=EXCLUDED.close,volume=EXCLUDED.volume,
       ingestion_run_id=EXCLUDED.ingestion_run_id,quality_status=EXCLUDED.quality_status,is_complete=true,
       received_at=CASE WHEN (market_candles.open,market_candles.high,market_candles.low,market_candles.close,market_candles.volume,market_candles.adjustment_status,market_candles.source_revision,market_candles.is_complete)
         IS DISTINCT FROM (EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.adjustment_status,EXCLUDED.source_revision,EXCLUDED.is_complete)
         THEN now() ELSE market_candles.received_at END,adjustment_status='ADJUSTED',source_revision=EXCLUDED.source_revision,
       revision=CASE WHEN (market_candles.open,market_candles.high,market_candles.low,market_candles.close,market_candles.volume,market_candles.adjustment_status,market_candles.source_revision)
         IS DISTINCT FROM (EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.adjustment_status,EXCLUDED.source_revision)
         THEN market_candles.revision+1 ELSE market_candles.revision END
     WHERE market_candles.source_id=EXCLUDED.source_id AND market_candles.quality_status='PROVIDER_VALIDATED'
       AND (market_candles.adjustment_status='RAW_UNADJUSTED' OR market_candles.source_revision=EXCLUDED.source_revision)
     """,args);
  if(writtenRows.length!=bars.size()||Arrays.stream(writtenRows).anyMatch(n->n!=1))
    throw new IllegalStateException("ADJUSTED_WINDOW_WRITE_CONFLICT");
  int count=writtenRows.length;
  jdbc.update("UPDATE ingestion_runs SET status='SUCCESS',finished_at=now(),records_seen=?,records_written=?,failure_count=0 WHERE id=?",count,count,run);
  jdbc.update("INSERT INTO instrument_source_freshness(instrument_id,source_id,last_synced_at,latest_candle_at) VALUES (?,?,now(),(SELECT max(candle_time) FROM market_candles WHERE instrument_id=? AND timeframe='1d')) ON CONFLICT(instrument_id,source_id) DO UPDATE SET last_synced_at=now(),latest_candle_at=EXCLUDED.latest_candle_at",instrument,source,instrument);
  return count;
 }
 /** Current-session operator research, completed bars only; no user vault access. */
 int discoveryIntradayCandles(String accessToken,String key,Instant cutoff)throws Exception{
  if(accessToken==null||accessToken.isBlank())throw new IllegalStateException("Discovery credential unavailable");
  LocalDate day=cutoff.atZone(MarketCalendarService.IST).toLocalDate();
  return ingestCandles(accessToken,key,day,day,"15minute",cutoff);
 }
 private int ingestCandles(String accessToken,String key,LocalDate from,LocalDate to,String timeframe)throws Exception{
  return ingestCandles(accessToken,key,from,to,timeframe,null);
 }
 private int ingestCandles(String accessToken,String key,LocalDate from,LocalDate to,String timeframe,Instant cutoff)throws Exception{
  LocalDate today=LocalDate.now(MarketCalendarService.IST);
  if(from.isAfter(to)||from.isBefore(today.minusYears(10))||to.isAfter(today)||("1d".equals(timeframe)&&!to.isBefore(today)))throw new IllegalArgumentException("Invalid or incomplete date range");
  List<Long> mapped=jdbc.query("""
    SELECT i.id FROM instruments i JOIN exchanges e ON e.id=i.exchange_id
    JOIN upstox_instrument_map m ON m.exchange_code=e.code AND m.trading_symbol=i.symbol AND m.isin=i.isin
    WHERE m.instrument_key=? AND m.isin ~ '^IN[A-Z0-9]{10}$'
      AND m.instrument_type IN ('EQ','EQUITY') AND i.series='EQ' AND i.active
      AND i.listing_status='ACTIVE' AND i.instrument_type IN ('EQ','EQUITY','STOCK')
    """,(rs,n)->rs.getLong(1),key);
  if(mapped.size()!=1)throw new IllegalArgumentException("Exact equity registry mapping required");
  long instrument=mapped.getFirst();
  String interval=timeframe.equals("1d")?"days/1":timeframe.equals("1minute")?"minutes/1":"minutes/15";
  String url="https://api.upstox.com/v3/historical-candle/"+(cutoff==null?"":"intraday/")+URLEncoder.encode(key,StandardCharsets.UTF_8)+"/"+interval+(cutoff==null?"/"+to+"/"+from:"");
  JsonNode body=json.readTree(http.text(url,accessToken,8_000_000));JsonNode candles=body.path("data").path("candles");
  if(!candles.isArray()||!"success".equals(body.path("status").asText()))throw new IllegalStateException("Invalid candle response");
  if(timeframe.equals("1d"))jdbc.queryForObject("SELECT id FROM instruments WHERE id=? FOR UPDATE",Long.class,instrument);
  long source=jdbc.queryForObject("SELECT id FROM data_sources WHERE source_code='UPSTOX'",Long.class);
  UUID run=jdbc.queryForObject("""
    INSERT INTO ingestion_runs(source_id,job_name,status,started_at,source_revision)
    VALUES (?,'upstox-historical-candles','RUNNING',now(),?) RETURNING id
    """,UUID.class,source,"UPSTOX_API:"+key+":"+timeframe+":"+from+":"+to);
  int count=0,rejected=0;
  for(JsonNode row:candles){
   try{
    if(!row.isArray()||row.size()<6)throw new IllegalArgumentException("INVALID_CANDLE_SHAPE");
    OffsetDateTime timestamp=OffsetDateTime.parse(row.get(0).asText());
    if(cutoff!=null){
     var start=timestamp.atZoneSameInstant(MarketCalendarService.IST);
     LocalTime t=start.toLocalTime();
     if(!start.toLocalDate().equals(from)||t.isBefore(LocalTime.of(9,15))||!t.isBefore(LocalTime.of(15,30))
        ||t.getMinute()%15!=0||t.getSecond()!=0||t.getNano()!=0||!row.get(5).isIntegralNumber())throw new IllegalArgumentException("INVALID_SESSION_BAR");
     if(timestamp.toInstant().plusSeconds(15*60).isAfter(cutoff))continue;
     for(int j=1;j<=4;j++)if(!row.get(j).isNumber())throw new IllegalArgumentException("INVALID_OHLC");
    }
    // Manual history also must not overwrite a forming intraday bar as complete.
    if(cutoff==null&&!timeframe.equals("1d")&&timestamp.toInstant()
        .plusSeconds(timeframe.equals("1minute")?60:900).isAfter(Instant.now()))continue;
    for(int j=1;j<=4;j++)if(!row.get(j).isNumber())throw new IllegalArgumentException("INVALID_OHLC");
    BigDecimal open=row.get(1).decimalValue(),high=row.get(2).decimalValue(),low=row.get(3).decimalValue(),close=row.get(4).decimalValue();
    if(open.signum()<=0||high.signum()<=0||low.signum()<=0||close.signum()<=0||
       high.compareTo(open)<0||high.compareTo(close)<0||high.compareTo(low)<0||
       low.compareTo(open)>0||low.compareTo(close)>0)throw new IllegalArgumentException("INVALID_OHLC");
    if(!row.get(5).isIntegralNumber()||!row.get(5).canConvertToLong())throw new IllegalArgumentException("INVALID_VOLUME");
    long volume=row.get(5).asLong();if(volume<0)throw new IllegalArgumentException("INVALID_VOLUME");
    LocalDate tradeDate=timestamp.atZoneSameInstant(MarketCalendarService.IST).toLocalDate();
    if(tradeDate.isBefore(from)||tradeDate.isAfter(to))throw new IllegalArgumentException("CANDLE_OUTSIDE_REQUESTED_RANGE");
    // Do not create a second daily timestamp or replace an independently
    // sourced raw observation through the legacy unclaimed history path.
    if(timeframe.equals("1d")&&Boolean.TRUE.equals(jdbc.queryForObject("""
      SELECT EXISTS(SELECT 1 FROM market_candles WHERE instrument_id=? AND timeframe='1d'
        AND candle_time>=?::date::timestamp AT TIME ZONE 'Asia/Kolkata'
        AND candle_time<(?::date+1)::timestamp AT TIME ZONE 'Asia/Kolkata'
        AND (source_id IS DISTINCT FROM ? OR candle_time<>? OR adjustment_status<>'RAW_UNADJUSTED'))
      """,Boolean.class,instrument,tradeDate,tradeDate,source,java.sql.Timestamp.from(timestamp.toInstant()))))continue;
    int written=jdbc.update("""
      INSERT INTO market_candles(instrument_id,timeframe,candle_time,source_id,ingestion_run_id,open,high,low,close,volume,is_complete,quality_status,adjustment_status)
      VALUES (?,?,?,?,?,?,?,?,?,?,true,'PROVIDER_VALIDATED','RAW_UNADJUSTED')
      ON CONFLICT(instrument_id,timeframe,candle_time) DO UPDATE SET open=EXCLUDED.open,high=EXCLUDED.high,low=EXCLUDED.low,close=EXCLUDED.close,volume=EXCLUDED.volume,source_id=EXCLUDED.source_id,ingestion_run_id=EXCLUDED.ingestion_run_id,quality_status=EXCLUDED.quality_status,is_complete=true,
        received_at=CASE WHEN (market_candles.open,market_candles.high,market_candles.low,market_candles.close,market_candles.volume,market_candles.quality_status,market_candles.is_complete)
          IS DISTINCT FROM (EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.quality_status,EXCLUDED.is_complete)
          THEN now() ELSE market_candles.received_at END,
        revision=CASE WHEN (market_candles.open,market_candles.high,market_candles.low,market_candles.close,market_candles.volume,market_candles.quality_status,market_candles.is_complete)
          IS DISTINCT FROM (EXCLUDED.open,EXCLUDED.high,EXCLUDED.low,EXCLUDED.close,EXCLUDED.volume,EXCLUDED.quality_status,EXCLUDED.is_complete)
          THEN market_candles.revision+1 ELSE market_candles.revision END
      WHERE market_candles.adjustment_status='RAW_UNADJUSTED' AND market_candles.source_id=EXCLUDED.source_id
      """,instrument,timeframe,java.sql.Timestamp.from(timestamp.toInstant()),source,run,open,high,low,close,volume);
    count+=written;
   }catch(RuntimeException ex){
    rejected++;
    jdbc.update("""
      INSERT INTO data_quality_events(instrument_id,source_id,ingestion_run_id,severity,event_type,details)
      VALUES (?,?,?,'ERROR','PROVIDER_CANDLE_REJECTED',jsonb_build_object('reason',?,'timeframe',?))
      """,instrument,source,run,"INVALID_OR_UNWRITABLE_CANDLE",timeframe);
   }
  }
  jdbc.update("UPDATE ingestion_runs SET status=?,finished_at=now(),records_seen=?,records_written=?,failure_count=? WHERE id=?",
    count>0?"SUCCESS":"FAILED",candles.size(),count,rejected,run);
  if(count==0)throw new NoValidCandlesException();
  jdbc.update("INSERT INTO instrument_source_freshness(instrument_id,source_id,last_synced_at,latest_candle_at) VALUES (?,?,now(),(SELECT max(candle_time) FROM market_candles WHERE instrument_id=? AND timeframe=?)) ON CONFLICT(instrument_id,source_id) DO UPDATE SET last_synced_at=now(),latest_candle_at=EXCLUDED.latest_candle_at",instrument,source,instrument,timeframe);
  return count;
 }
 /** Revalidate the persisted claim and credential revision under transaction
  * locks before touching the existing reconciliation path. A changed token,
  * revoked consent or superseded lease cannot authorize an old claim. */
 @Transactional(rollbackFor=Exception.class)
 public int syncClaimedHoldings(UUID user,UUID claim)throws Exception{
  UUID locked=jdbc.queryForObject("SELECT id FROM atlas_users WHERE id=? FOR UPDATE",UUID.class,user);
  if(!user.equals(locked))throw new IllegalStateException("Holding owner unavailable");
  var valid=jdbc.queryForList("""
    SELECT s.user_id FROM broker_holdings_sync s JOIN broker_credentials b
      ON b.user_id=s.user_id AND b.broker_name='UPSTOX'
    WHERE s.user_id=? AND s.enabled AND s.status='RUNNING' AND s.claim_id=?
      AND s.lease_until>now() AND b.token_expires_at>now()
      AND b.updated_at=s.credential_updated_at
    FOR UPDATE OF s,b
    """,UUID.class,user,claim);
  if(valid.size()!=1)throw new IllegalStateException("Holdings sync claim unavailable");
  return syncHoldings(user);
 }
 @Transactional(rollbackFor=Exception.class)
 public int syncHoldings(UUID user)throws Exception{
  UUID locked=jdbc.queryForObject("SELECT id FROM atlas_users WHERE id=? FOR UPDATE",UUID.class,user);
  if(!user.equals(locked))throw new IllegalStateException("Holding owner unavailable");
  JsonNode root=json.readTree(http.text("https://api.upstox.com/v2/portfolio/long-term-holdings",token(user),3_000_000));
  JsonNode rows=root.path("data");
  if(!"success".equals(root.path("status").asText())||!rows.isArray()||rows.size()>2000)
    throw new IllegalStateException("Invalid holdings response");
  record Holding(String symbol,BigDecimal quantity,BigDecimal average){}
  List<Holding> verified=new ArrayList<>();
  Set<String> received=new HashSet<>(),identities=new HashSet<>();
  for(JsonNode item:rows){
   String symbol=item.path("trading_symbol").asText("").toUpperCase(Locale.ROOT);
   String isin=item.path("isin").asText(""),exchange=item.path("exchange").asText(""),key=item.path("instrument_token").asText("");
   JsonNode qty=item.path("quantity"),price=item.path("average_price");
   if(!symbol.matches("[A-Z0-9._&-]{1,50}")||!validEquityIdentity(exchange,key,isin)||
       !qty.isIntegralNumber()||!qty.canConvertToInt()||qty.asInt()<=0||!price.isNumber()||
       price.decimalValue().signum()<0||price.decimalValue().compareTo(new BigDecimal("100000000000000"))>=0||
       !received.add(symbol)||!identities.add(isin))
     throw new IllegalStateException("Incomplete or ambiguous holdings response");
   Integer matches=jdbc.queryForObject("""
     SELECT count(*) FROM upstox_instrument_map m
     JOIN exchanges e ON e.code=m.exchange_code JOIN instruments i
       ON i.exchange_id=e.id AND i.symbol=m.trading_symbol AND i.isin=m.isin
     WHERE m.instrument_key=? AND m.exchange_code=? AND m.isin=? AND upper(m.trading_symbol)=?
       AND m.instrument_type IN ('EQ','EQUITY') AND i.series='EQ' AND i.active
       AND i.listing_status='ACTIVE' AND i.instrument_type IN ('EQ','EQUITY','STOCK')
       AND NOT EXISTS(SELECT 1 FROM instruments other JOIN exchanges venue ON venue.id=other.exchange_id
         WHERE venue.code IN ('NSE','BSE') AND upper(other.symbol)=? AND other.active
           AND other.series='EQ' AND other.listing_status='ACTIVE' AND other.isin IS DISTINCT FROM m.isin)
     """,Integer.class,key,exchange,isin,symbol,symbol);
   if(!Integer.valueOf(1).equals(matches))throw new IllegalStateException("Exact holding identity unavailable");
   verified.add(new Holding(symbol,qty.decimalValue(),price.decimalValue()));
  }
  int count=0;
  for(Holding h:verified){
   int written=jdbc.update("""
     INSERT INTO personal_holdings(user_id,symbol,asset_type,quantity,average_cost,notes)
     VALUES (?,?,'EQUITY',?,?,'UPSTOX_SYNC')
     ON CONFLICT(user_id,symbol,asset_type) DO UPDATE SET quantity=EXCLUDED.quantity,
       average_cost=EXCLUDED.average_cost,notes=EXCLUDED.notes,updated_at=now()
     WHERE personal_holdings.notes='UPSTOX_SYNC'
     """,user,h.symbol(),h.quantity(),h.average());
   if(written!=1)throw new IllegalStateException("Manual holding conflict; reconciliation required");
   count+=written;
  }
  // Only a completely validated successful response can reconcile positions.
  if(received.isEmpty())jdbc.update("DELETE FROM personal_holdings WHERE user_id=? AND asset_type='EQUITY' AND notes='UPSTOX_SYNC'",user);
  else jdbc.update("DELETE FROM personal_holdings WHERE user_id=? AND asset_type='EQUITY' AND notes='UPSTOX_SYNC' AND symbol NOT IN ("+
    String.join(",",Collections.nCopies(received.size(),"?"))+ ")",
    java.util.stream.Stream.concat(java.util.stream.Stream.of(user),received.stream()).toArray());
  return count;
 }
}
