package com.atlas.sms;

import org.json.*;
import java.net.URI;
import java.time.*;
import java.util.*;
import android.util.Base64;

final class Config {
    static final ZoneId INDIA=ZoneId.of("Asia/Kolkata");
    final String endpoint,pin,token;
    final byte[] eventKey;
    final long start;
    final List<SmsParser.Rule> rules;
    Config(JSONObject j)throws Exception{
        exact(j,"version","mode","endpoint","certificateSha256","token","eventKey","startDate","rules");
        if(j.getInt("version")!=1||!"approved-test-device".equals(j.getString("mode")))throw new IllegalArgumentException("Test pairing required");
        endpoint=j.getString("endpoint");pin=j.getString("certificateSha256");token=j.getString("token");
        URI uri=new URI(endpoint);
        if(!"https".equals(uri.getScheme())||uri.getUserInfo()!=null||uri.getQuery()!=null||uri.getFragment()!=null||uri.getPort()<1||uri.getPort()>65535||!"/v1/sms/observations".equals(uri.getPath())||!privateIp(uri.getHost())||!pin.matches("[a-f0-9]{64}")||!token.matches("[A-Za-z0-9_-]{43}"))throw new IllegalArgumentException("Invalid private pairing");
        eventKey=Base64.decode(j.getString("eventKey"),Base64.DEFAULT);
        if(eventKey.length!=32)throw new IllegalArgumentException("Invalid event key");
        LocalDate date=LocalDate.parse(j.getString("startDate"));
        LocalDate today=LocalDate.now(INDIA);
        if(date.isBefore(LocalDate.of(2000,1,1))||date.isAfter(today))throw new IllegalArgumentException("Unsupported backfill date");
        start=date.atStartOfDay(INDIA).toInstant().toEpochMilli();
        JSONArray list=j.getJSONArray("rules");
        if(list.length()<1||list.length()>50)throw new IllegalArgumentException("Approved rules required");
        rules=new ArrayList<>();
        for(int i=0;i<list.length();i++){
            JSONObject r=list.getJSONObject(i);exact(r,"sender","template","direction","method");
            rules.add(new SmsParser.Rule(r.getString("sender"),r.getString("template"),r.getString("direction"),r.getString("method")));
        }
    }
    static boolean privateIp(String host){
        if(host==null||!host.matches("\\d{1,3}(\\.\\d{1,3}){3}"))return false;
        String[] p=host.split("\\.");int[] n=new int[4];
        for(int i=0;i<4;i++){n[i]=Integer.parseInt(p[i]);if(n[i]>255||!p[i].equals(Integer.toString(n[i])))return false;}
        return n[0]==10||n[0]==172&&n[1]>=16&&n[1]<=31||n[0]==192&&n[1]==168;
    }
    static void exact(JSONObject j,String...names)throws JSONException{
        Set<String> actual=new HashSet<>();j.keys().forEachRemaining(actual::add);
        if(!actual.equals(new HashSet<>(Arrays.asList(names))))throw new JSONException("Unexpected pairing fields");
    }
}
