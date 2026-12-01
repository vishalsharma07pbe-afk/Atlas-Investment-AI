package com.atlas.sms;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.provider.Telephony;
import org.json.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.X509Certificate;
import java.security.cert.CertificateException;
import java.time.LocalDate;
import java.util.*;
import java.util.function.BooleanSupplier;
import javax.net.ssl.*;
import java.net.URL;
import java.io.*;

/** One bounded scan, durable outbox before transmission, checkpoint only after receipt. */
final class Sync {
    private static final long HOUR=3600000L, DAY=24*HOUR;
    static boolean allowed(Context c){return c.checkSelfPermission(Manifest.permission.READ_SMS)==PackageManager.PERMISSION_GRANTED;}
    static void guard(Context c,BooleanSupplier active)throws Exception{
        if(!active.getAsBoolean()||!allowed(c))throw new InterruptedException("Permission or consent unavailable");
    }
    static JSONObject current(Store s,String generation)throws Exception{
        JSONObject j=s.read();
        if(j==null||!j.getBoolean("enabled")||!generation.equals(j.getString("generation")))throw new InterruptedException("Consent paused");
        return j;
    }
    static class WindowLimit extends Exception{}
    static JSONArray scan(Context c,Config cfg,long begin,long end,BooleanSupplier active)throws Exception{
        Set<String> senders=new LinkedHashSet<>();for(SmsParser.Rule r:cfg.rules)senders.add(r.sender);
        String placeholders=String.join(",",Collections.nCopies(senders.size(),"?"));
        ArrayList<String> args=new ArrayList<>();args.add(Long.toString(begin));args.add(Long.toString(end));args.addAll(senders);
        String selection="date>=? AND date<? AND address COLLATE NOCASE IN ("+placeholders+")";
        JSONArray entries=new JSONArray();int count=0;
        guard(c,active);
        try(Cursor meta=c.getContentResolver().query(Telephony.Sms.Inbox.CONTENT_URI,new String[]{"_id","address","date"},selection,args.toArray(new String[0]),"date ASC, _id ASC")){
            if(meta==null)throw new IOException("SMS source unavailable");
            while(meta.moveToNext()){
                guard(c,active);
                if(++count>500)throw new WindowLimit();
                long id=meta.getLong(0),received=meta.getLong(2);String sender=meta.getString(1);
                if(sender==null||received<begin||received>=end||cfg.rules.stream().noneMatch(r->r.sender.equalsIgnoreCase(sender)))continue;
                try(Cursor body=c.getContentResolver().query(Telephony.Sms.Inbox.CONTENT_URI,new String[]{"body"},"_id=? AND address=? AND date=?",new String[]{Long.toString(id),sender,Long.toString(received)},null)){
                    if(body==null||!body.moveToFirst())throw new IOException("Approved source changed during scan");
                    SmsParser.Observation o=SmsParser.extract(sender,body.getString(0),id,received,cfg.rules,cfg.eventKey,LocalDate.now(Config.INDIA));
                    if(body.moveToNext())throw new IOException("Ambiguous source identity");
                    if(o!=null)entries.put(new JSONObject().put("id",o.id).put("date",o.date).put("paise",o.paise).put("kind",o.kind).put("method",o.method).put("category","Review").put("source","Sanitized payment notice").put("status","Pending").put("confidence","Reported"));
                }
            }
        }
        return entries;
    }
    static String hash(byte[] bytes)throws Exception{
        byte[] d=MessageDigest.getInstance("SHA-256").digest(bytes);StringBuilder b=new StringBuilder();
        for(byte v:d)b.append(String.format(Locale.ROOT,"%02x",v&255));return b.toString();
    }
    static void deliver(Config cfg,String packet)throws Exception{
        byte[] raw=packet.getBytes(StandardCharsets.UTF_8);
        if(raw.length==0||raw.length>512000)throw new IOException("Packet limit");
        // Trust only the owner-pinned, currently valid server leaf. Default hostname
        // verification is retained (the certificate must contain the private IP SAN).
        X509TrustManager trust=new X509TrustManager(){
            public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
            public void checkClientTrusted(X509Certificate[] chain,String auth)throws CertificateException{throw new CertificateException("Client trust unsupported");}
            public void checkServerTrusted(X509Certificate[] chain,String auth)throws CertificateException{
                try{if(chain==null||chain.length==0||!MessageDigest.isEqual(hash(chain[0].getEncoded()).getBytes(StandardCharsets.US_ASCII),cfg.pin.getBytes(StandardCharsets.US_ASCII)))throw new CertificateException("Pin mismatch");chain[0].checkValidity();}
                catch(Exception e){throw new CertificateException("Pinned certificate rejected");}
            }
        };
        SSLContext tls=SSLContext.getInstance("TLS");tls.init(null,new TrustManager[]{trust},new SecureRandom());
        HttpsURLConnection conn=(HttpsURLConnection)new URL(cfg.endpoint).openConnection(java.net.Proxy.NO_PROXY);
        try{
            conn.setSSLSocketFactory(tls.getSocketFactory());conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(10000);conn.setReadTimeout(15000);
            conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Authorization","Bearer "+cfg.token);conn.setRequestProperty("Content-Type","application/json");
            conn.setFixedLengthStreamingMode(raw.length);
            try(OutputStream out=conn.getOutputStream()){out.write(raw);}
            if(conn.getResponseCode()!=200)throw new IOException("Receiver rejected");
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            try(InputStream in=conn.getInputStream()){byte[] buf=new byte[256];int n;while((n=in.read(buf))!=-1){if(out.size()+n>4096)throw new IOException("Receipt limit");out.write(buf,0,n);}}
            JSONObject ack=new JSONObject(out.toString("UTF-8"));Config.exact(ack,"sha256","retained");
            if(!hash(raw).equals(ack.getString("sha256"))||ack.getInt("retained")!=new JSONObject(packet).getJSONArray("entries").length)throw new IOException("Durable receipt mismatch");
        }finally{conn.disconnect();}
    }
    static void run(Context c,BooleanSupplier active)throws Exception{
        guard(c,active);Store store=new Store(c);String generation;JSONObject state;
        synchronized(Store.LOCK){state=store.read();if(state==null||!state.getBoolean("enabled"))return;generation=state.getString("generation");}
        Config cfg=new Config(state.getJSONObject("config"));
        String pending=state.optString("pending","");long through=state.getLong("through"),end=state.optLong("pendingThrough",through);
        if(pending.isEmpty()){
            long now=System.currentTimeMillis();if(through>=now)return;
            long begin=Math.max(cfg.start,through-12*HOUR);
            end=Math.min(now,through+DAY);
            JSONArray rows;
            while(true){
                try{rows=scan(c,cfg,begin,end,active);break;}
                catch(WindowLimit e){if(end-through<=HOUR)throw e;end=through+Math.max(HOUR,(end-through)/2);}
            }
            if(rows.length()>0)pending=new JSONObject().put("schema_version",2).put("currency","INR").put("entries",rows).toString();
            synchronized(Store.LOCK){
                guard(c,active);state=current(store,generation);
                if(pending.isEmpty()){state.put("through",end).put("lastSuccess",now).put("status","No approved observations in scanned window");store.write(state);return;}
                state.put("pending",pending).put("pendingThrough",end).put("status","Encrypted batch awaiting local archive");store.write(state);
            }
        }
        synchronized(Store.LOCK){guard(c,active);current(store,generation);}
        deliver(cfg,pending);
        synchronized(Store.LOCK){
            guard(c,active);state=current(store,generation);
            if(!pending.equals(state.optString("pending")))throw new IOException("Outbox changed");
            state.put("through",end).put("pending","").put("pendingThrough",end).put("lastSuccess",System.currentTimeMillis()).put("status","Durable local archive receipt received");store.write(state);
        }
    }
}
