package com.trading.market;

import java.io.*;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.zip.ZipInputStream;

/** Strict raw cash-equity UDiFF archive adapter. No broker credentials or adjusted prices. */
final class ExchangeDailyArchive {
 private ExchangeDailyArchive(){}
 static final int MAX_BYTES=8_000_000, MAX_CSV=16_000_000;
 static final LocalDate FIRST_DAY=LocalDate.of(2024,7,8);
 private static final List<String> REQUIRED=List.of("TradDt","BizDt","Sgmt","Src","FinInstrmTp","ISIN","TckrSymb",
   "SctySrs","OpnPric","HghPric","LwPric","ClsPric","TtlTradgVol");
 record Bar(String isin,String symbol,BigDecimal open,BigDecimal high,BigDecimal low,BigDecimal close,long volume,BigDecimal previousClose){}
 static String filename(String venue,LocalDate day){
  if(!Set.of("NSE","BSE").contains(venue)||day.isBefore(FIRST_DAY))throw invalid();
  return "BhavCopy_"+venue+"_CM_0_0_0_"+day.format(DateTimeFormatter.BASIC_ISO_DATE)+"_F_0000"+
   (venue.equals("NSE")?".csv.zip":".CSV");
 }
 static String url(String venue,LocalDate day){
  String file=filename(venue,day);
  return (venue.equals("NSE")?"https://nsearchives.nseindia.com/content/cm/":
    "https://www.bseindia.com/download/BhavCopy/Equity/")+file;
 }
 static boolean authorized(boolean enabled,String until,java.time.Instant now){
  if(!enabled||until==null||until.isBlank())return false;
  try{return java.time.OffsetDateTime.parse(until).toInstant().isAfter(now);}
  catch(java.time.DateTimeException ex){return false;}
 }
 static List<Bar> parse(String venue,LocalDate day,byte[] payload)throws IOException{
  String name=filename(venue,day);
  if(payload==null||payload.length==0||payload.length>MAX_BYTES)throw invalid();
  byte[] csv=payload;
  if(venue.equals("NSE")){
   try(var zip=new ZipInputStream(new ByteArrayInputStream(payload))){
    var entry=zip.getNextEntry();
    if(entry==null||entry.isDirectory()||!entry.getName().equals(name.substring(0,name.length()-4)))throw invalid();
    csv=zip.readNBytes(MAX_CSV+1);
    if(csv.length>MAX_CSV||zip.getNextEntry()!=null)throw invalid();
   }
  }
  String raw=StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(csv)).toString();
  if(raw.startsWith("\uFEFF"))raw=raw.substring(1);
  String[] lines=raw.split("\\R",-1);
  if(lines.length<2||lines.length>50_001)throw invalid();
  var headers=fields(lines[0]);Map<String,Integer> index=new HashMap<>();
  for(int i=0;i<headers.size();i++){
   String header=headers.get(i);
   // A trailing unnamed publisher field is harmless; repeated named fields are not.
   if(!header.isEmpty()&&index.putIfAbsent(header,i)!=null)throw invalid();
  }
  if(!index.keySet().containsAll(REQUIRED))throw invalid();
  var bars=new ArrayList<Bar>();Set<String> seen=new HashSet<>();
  for(int i=1;i<lines.length;i++){
   if(lines[i].isBlank())continue;
   var cells=fields(lines[i]);if(cells.size()!=headers.size())throw invalid();
   java.util.function.Function<String,String> get=k->cells.get(index.get(k));
   if(!day.toString().equals(get.apply("TradDt"))||!day.toString().equals(get.apply("BizDt"))
       ||!venue.equals(get.apply("Src"))||!"CM".equals(get.apply("Sgmt")))throw invalid();
   String series=get.apply("SctySrs"),isin=get.apply("ISIN");
   if(!"STK".equals(get.apply("FinInstrmTp"))||
       !(venue.equals("NSE")?"EQ".equals(series):Set.of("A","B").contains(series))||
       !isin.matches("INE[A-Z0-9]{8}[0-9]"))continue;
   if(!validIsin(isin)||!seen.add(isin))throw invalid();
   String symbol=get.apply("TckrSymb");
   if(!symbol.matches("[A-Za-z0-9._&-]{1,50}"))throw invalid();
   String volumeText=get.apply("TtlTradgVol");
   if(!volumeText.matches("[0-9]{1,15}"))throw invalid();
   long volume=Long.parseLong(volumeText);
   // A nontraded security does not establish a candle.
   if(volume==0)continue;
   BigDecimal op=price(get.apply("OpnPric")),hi=price(get.apply("HghPric")),
     lo=price(get.apply("LwPric")),cl=price(get.apply("ClsPric"));
   if(hi.compareTo(op.max(cl).max(lo))<0||lo.compareTo(op.min(cl))>0)throw invalid();
   String prior=index.containsKey("PrvsClsgPric")?get.apply("PrvsClsgPric"):"";
   BigDecimal previous=null;
   if(!prior.isBlank()&&prior.matches("[0-9]{1,12}(\\.[0-9]{1,6})?")&&new BigDecimal(prior).signum()>0)
    previous=price(prior);
   bars.add(new Bar(isin,symbol,op,hi,lo,cl,volume,previous));
  }
  if(bars.isEmpty())throw invalid();
  return List.copyOf(bars);
 }
 private static boolean validIsin(String isin){
  StringBuilder digits=new StringBuilder();
  for(char c:isin.toCharArray())digits.append(c>='A'&&c<='Z'?Integer.toString(c-'A'+10):String.valueOf(c));
  int sum=0;boolean twice=false;
  for(int i=digits.length()-1;i>=0;i--){int n=digits.charAt(i)-'0';if(twice)n*=2;sum+=n/10+n%10;twice=!twice;}
  return sum%10==0;
 }
 private static BigDecimal price(String value){
  if(!value.matches("[0-9]{1,12}(\\.[0-9]{1,6})?"))throw invalid();
  BigDecimal p=new BigDecimal(value);if(p.signum()<=0)throw invalid();return p;
 }
 // RFC-style single-line CSV; newlines inside fields and malformed quoting fail closed.
 static List<String> fields(String line){
  var out=new ArrayList<String>();var field=new StringBuilder();boolean quoted=false,closed=false;
  for(int i=0;i<line.length();i++){
   char c=line.charAt(i);
   if(quoted){
    if(c=='"'){if(i+1<line.length()&&line.charAt(i+1)=='"'){field.append('"');i++;}else{quoted=false;closed=true;}}
    else field.append(c);
   }else if(c==','){out.add(field.toString().trim());field.setLength(0);closed=false;}
   else if(c=='"'&&field.length()==0&&!closed)quoted=true;
   else if(closed||c=='"')throw invalid();
   else field.append(c);
  }
  if(quoted)throw invalid();out.add(field.toString().trim());return out;
 }
 private static IllegalArgumentException invalid(){return new IllegalArgumentException("INVALID_EXCHANGE_ARCHIVE");}
}
