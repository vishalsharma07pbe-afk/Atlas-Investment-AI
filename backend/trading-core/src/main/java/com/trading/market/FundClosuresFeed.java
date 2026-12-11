package com.trading.market;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.InputStream;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;

/** Reads validated survivorship counts from the intelligence service. No owner data is sent. Any failure means "no file". */
final class FundClosuresFeed {
  private FundClosuresFeed(){}
  static JsonNode fetch(HttpClient client,String baseUrl,String token,ObjectMapper json){
    return fetch(client,baseUrl,"/api/v1/internal/fund-closures/survivorship",token,json);
  }
  static JsonNode fetch(HttpClient client,String baseUrl,String path,String token,ObjectMapper json){
    if(token==null||token.length()<32)return null;
    try{
      var request=HttpRequest.newBuilder(URI.create(baseUrl+path))
        .timeout(Duration.ofSeconds(3)).header("X-Atlas-Service-Token",token).GET().build();
      var response=client.send(request,HttpResponse.BodyHandlers.ofInputStream());
      try(InputStream body=response.body()){
        if(response.statusCode()!=200)return null;
        byte[] bytes=body.readNBytes(1_000_001);
        if(bytes.length>1_000_000)return null;
        JsonNode data=json.readTree(bytes);
        return data!=null&&data.isObject()?data:null;
      }
    }catch(InterruptedException ex){Thread.currentThread().interrupt();return null;}
    catch(Exception ex){return null;}
  }
}
