package com.atlas.sms;

import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.util.*;
import java.util.regex.Pattern;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/** Exact allowlisted templates only. Never emit sender, SMS body or provider ID. */
public final class SmsParser {
    private static final Pattern SECURITY=Pattern.compile("\\b(?:otp|one[\\s-]*time|passcode|password|pin|cvv|verification|verify|authentication|login|sign[\\s-]*in|security code|aadhaar|aadhar|pan)\\b",Pattern.CASE_INSENSITIVE);
    private static final Pattern UNSAFE=Pattern.compile("https?://|www\\.|[\\r\\n]|[A-Z]{5}\\d{4}[A-Z]",Pattern.CASE_INSENSITIVE);
    private static final Set<String> METHODS=Collections.unmodifiableSet(new HashSet<>(Arrays.asList("UPI","Bank","Debit card","Credit card","Credit card UPI","NEFT","IMPS","RTGS","Bank auto debit")));
    public static final class Rule {
        final String sender, direction, method;
        final Pattern pattern;
        public Rule(String sender,String template,String direction,String method) {
            if(sender==null||!sender.matches("(?:[A-Za-z0-9-]{2,32})")||
                !(sender.matches("[0-9]{3,8}")||sender.matches(".*[A-Za-z].*"))||
                !("debit".equals(direction)||"credit".equals(direction))||!METHODS.contains(method)||
                template==null||template.length()<15||template.length()>180||SECURITY.matcher(template).find())throw new IllegalArgumentException("Unsupported approved template");
            this.sender=sender;this.direction=direction;this.method=method;
            String[] parts=template.replace("{amount}","\u0001{amount}\u0001").replace("{date}","\u0001{date}\u0001").replace("{masked_id}","\u0001{masked_id}\u0001").split("\u0001",-1);
            int amounts=0,dates=0,masked=0;
            StringBuilder regex=new StringBuilder();
            for(String part:parts){
                if(part.equals("{amount}")){amounts++;regex.append("(?<amount>(?:0|[1-9]\\d{0,8})(?:\\.\\d{1,2})?)");}
                else if(part.equals("{date}")){dates++;regex.append("(?<date>20\\d{2}-\\d{2}-\\d{2})");}
                else if(part.equals("{masked_id}")){masked++;regex.append("(?:[Xx*]{2,12}[0-9]{2,4})");}
                else{if(!part.matches("[A-Za-z ₹.,:;()/\\-]*"))throw new IllegalArgumentException("Unsupported template literal");regex.append(Pattern.quote(part));}
            }
            if(amounts!=1||dates!=1||masked>1)throw new IllegalArgumentException("Exactly one amount and date required");
            pattern=Pattern.compile(regex.toString());
        }
    }
    public static final class Observation {
        public final String id,date,kind,method;
        public final long paise;
        Observation(String id,String date,long paise,String kind,String method){this.id=id;this.date=date;this.paise=paise;this.kind=kind;this.method=method;}
    }
    public static String stableId(byte[] key,long row,long received)throws Exception{
        if(key.length!=32||row<0||received<0)throw new IllegalArgumentException("Invalid event identity");
        Mac h=Mac.getInstance("HmacSHA256");
        h.init(new SecretKeySpec(key,"HmacSHA256"));
        byte[] b=h.doFinal(("android-sms-v1\0"+row+"\0"+received).getBytes(StandardCharsets.UTF_8));
        b[6]=(byte)((b[6]&15)|64);b[8]=(byte)((b[8]&63)|128);
        ByteBuffer bytes=ByteBuffer.wrap(b);
        return new UUID(bytes.getLong(),bytes.getLong()).toString();
    }
    public static Observation extract(String sender,String body,long row,long received,List<Rule> rules,byte[] key,LocalDate today)throws Exception{
        if(sender==null||body==null||body.length()>4096||SECURITY.matcher(body).find()||UNSAFE.matcher(body).find())return null;
        Observation found=null;
        for(Rule rule:rules){
            if(!rule.sender.equalsIgnoreCase(sender))continue;
            var match=rule.pattern.matcher(body.trim());
            if(!match.matches())continue;
            if(found!=null)return null;
            try{
                LocalDate date=LocalDate.parse(match.group("date"));
                long amount=new java.math.BigDecimal(match.group("amount")).movePointRight(2).longValueExact();
                if(date.isAfter(today)||amount<=0||amount>100000000000L)return null;
                found=new Observation(stableId(key,row,received),date.toString(),amount,rule.direction.equals("debit")?"Unclassified debit":"Unclassified credit",rule.method);
            }catch(java.time.DateTimeException|ArithmeticException ex){return null;}
        }
        return found;
    }
}
