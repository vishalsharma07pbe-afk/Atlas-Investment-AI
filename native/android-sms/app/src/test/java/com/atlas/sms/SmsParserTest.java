package com.atlas.sms;
import org.junit.Test;
import static org.junit.Assert.*;
import java.util.*;
import java.time.LocalDate;

public class SmsParserTest {
 @Test public void exactOnlyAndStableReplay()throws Exception{
    byte[] key=new byte[32];LocalDate today=LocalDate.of(2026,12,1);
    var rule=new SmsParser.Rule("TESTBANK","INR {amount} debited on {date}.","debit","UPI");
    var a=SmsParser.extract("TESTBANK","INR 150.25 debited on 2026-11-29.",5,6,List.of(rule),key,today);
    assertNotNull(a);assertEquals(15025L,a.paise);assertEquals("Unclassified debit",a.kind);
    assertEquals(a.id,SmsParser.stableId(key,5,6));assertNotEquals(a.id,SmsParser.stableId(key,5,7));
    for(String body:List.of("OTP 123456","INR 150.25 debited on 2026-11-29. https://example.com","INR 150.25 debited on 2026-02-30.","INR 150.25 debited on 2026-12-02.","INR 0 debited on 2026-11-29.","INR 150.25 debited on 2026-11-29. account 1234"))assertNull(SmsParser.extract("TESTBANK",body,5,6,List.of(rule),key,today));
    assertNull(SmsParser.extract("OTHER","INR 150.25 debited on 2026-11-29.",5,6,List.of(rule),key,today));
    assertNull(SmsParser.extract("TESTBANK","INR 150.25 debited on 2026-11-29.",5,6,List.of(rule,rule),key,today));
 }
 @Test(expected=IllegalArgumentException.class) public void rejectsSecurityTemplate(){
    new SmsParser.Rule("TESTBANK","OTP {amount} on {date}.","credit","Bank");
 }
 @Test(expected=IllegalArgumentException.class) public void rejectsRawAccountLiteral(){
    new SmsParser.Rule("TESTBANK","INR {amount} account 1234 on {date}.","credit","Bank");
 }
}
