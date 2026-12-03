package com.trading.market;
import java.net.*;
import java.net.http.*;
import java.time.Duration;
import java.util.zip.GZIPInputStream;
import java.io.*;
import java.nio.charset.StandardCharsets;
import org.springframework.stereotype.Service;
@Service public class FeedHttp {
 private final HttpClient publicClient=client(HttpClient.Redirect.NORMAL);
 private final HttpClient authorizedClient=client(HttpClient.Redirect.NEVER);
 private static HttpClient client(HttpClient.Redirect redirects){
  return HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(10))
      .followRedirects(redirects).build();
 }
 public static final class ProviderHttpException extends IOException {
  private final int status;
  private final long retryAfterSeconds;
  public ProviderHttpException(int status){this(status,0);}
  public ProviderHttpException(int status,long retryAfterSeconds){super("Provider HTTP "+status);this.status=status;this.retryAfterSeconds=Math.max(0,Math.min(3600,retryAfterSeconds));}
  public long retryAfterSeconds(){return retryAfterSeconds;}
  public int status(){return status;}
  public String reason(){return switch(status){
   case 401->"UPSTOX_REAUTHORIZATION_REQUIRED";
   case 403->"UPSTOX_ACCESS_OR_ENTITLEMENT_REJECTED";
   case 429->"PROVIDER_RATE_LIMITED";
   default->"PROVIDER_HTTP_FAILED";
  };}
 }
 static long numericRetryAfter(String value){
  if(value==null||!value.matches("[0-9]{1,18}"))return 0;
  try{return Math.min(3600,Long.parseLong(value));}catch(NumberFormatException ex){return 0;}
 }
 static HttpRequest request(String url,String token){
  URI uri=URI.create(url);
  if(!"https".equals(uri.getScheme()))throw new IllegalArgumentException("HTTPS required");
  // Stable truthful identification for the Upstox REST and public registry
  // clients. Other providers retain their existing request behavior.
  boolean upstox="api.upstox.com".equalsIgnoreCase(uri.getHost())||"assets.upstox.com".equalsIgnoreCase(uri.getHost());
  HttpRequest.Builder b=HttpRequest.newBuilder(uri).timeout(Duration.ofSeconds(25))
    .header("Accept",upstox&&!url.endsWith(".gz")?"application/json":"application/json,text/plain,*/*").GET();
  if(upstox)b.header("User-Agent","ATLAS/2.0");
  if("api.upstox.com".equalsIgnoreCase(uri.getHost())&&"/v3/user/get-funds-and-margin".equals(uri.getPath()))
   b.header("Api-Version","3.0");
  if(token!=null)b.header("Authorization","Bearer "+token);
  return b.build();
 }
 public byte[] get(String url,String token,int maxBytes) throws Exception{
  HttpResponse<InputStream> response=(token==null?publicClient:authorizedClient)
      .send(request(url,token),HttpResponse.BodyHandlers.ofInputStream());
  try(InputStream raw=response.body()){
   if(response.statusCode()!=200)throw new ProviderHttpException(response.statusCode(),numericRetryAfter(response.headers().firstValue("Retry-After").orElse(null)));
   InputStream stream=url.endsWith(".gz")?new GZIPInputStream(raw):raw;
   try(stream){byte[] bytes=stream.readNBytes(maxBytes+1);if(bytes.length>maxBytes)throw new IOException("Provider response too large");return bytes;}
  }
 }
 public String text(String url,String token,int maxBytes)throws Exception{return new String(get(url,token,maxBytes),StandardCharsets.UTF_8);}
}
