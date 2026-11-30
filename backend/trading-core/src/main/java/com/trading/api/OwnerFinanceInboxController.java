package com.trading.api;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.security.KeyFactory;
import java.security.MessageDigest;
import java.security.interfaces.RSAPublicKey;
import java.security.spec.X509EncodedKeySpec;
import java.math.BigInteger;
import java.util.Base64;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Authenticated transport for a cumulative encrypted, already-sanitized
 * payment snapshot. No raw messages, source passwords or private keys.
 * A publisher must retain its approved inputs; replacing a snapshot is not
 * evidence that it has been imported or reconciled by the owner. */
@RestController
@RequestMapping("/api/v1/finance/inbox")
public class OwnerFinanceInboxController {
  private final JdbcTemplate db;
  private final ObjectMapper json;
  private static final long MAX_REVISION=9007199254740991L;
  public OwnerFinanceInboxController(JdbcTemplate db,ObjectMapper json){this.db=db;this.json=json;}
  private static ResponseStatusException invalid(){return new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid encrypted finance inbox");}
  private static ResponseStatusException conflict(){return new ResponseStatusException(HttpStatus.CONFLICT,"Inbox changed or recipient not approved");}
  private Map<String,Object> row(UUID owner){
    var rows=db.queryForList("SELECT revision,public_spki,recipient_hash,envelope FROM owner_financial_inboxes WHERE user_id=?",owner);
    if(!rows.isEmpty())return rows.getFirst();
    Map<String,Object> empty=new LinkedHashMap<>();
    empty.put("revision",0L);empty.put("public_spki",null);empty.put("recipient_hash",null);empty.put("envelope",null);return empty;
  }
  private ResponseEntity<Map<String,Object>> response(UUID owner){
    var r=row(owner);Map<String,Object> out=new LinkedHashMap<>();
    out.put("revision",r.get("revision"));out.put("publicSpki",r.get("public_spki"));
    out.put("recipient",r.get("recipient_hash"));out.put("envelope",r.get("envelope"));
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(out);
  }
  @GetMapping public ResponseEntity<Map<String,Object>> get(){return response(AuthSecurity.currentUser());}
  private long revision(JsonNode body,String field){
    if(body==null||!body.isObject()||body.size()!=2||!body.has(field)||!body.path("revision").isIntegralNumber()||!body.path("revision").canConvertToLong())throw invalid();
    long expected=body.path("revision").asLong();if(expected<0||expected>=MAX_REVISION)throw invalid();return expected;
  }
  private static byte[] bytes(JsonNode n,int limit){
    if(!n.isTextual()||n.asText().length()>limit)throw invalid();
    try{byte[] v=Base64.getDecoder().decode(n.asText());if(!Base64.getEncoder().encodeToString(v).equals(n.asText()))throw invalid();return v;}
    catch(IllegalArgumentException ex){throw invalid();}
  }
  private static String recipient(JsonNode n){
    byte[] der=bytes(n,1024);
    try{
      var key=KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(der));
      if(!(key instanceof RSAPublicKey rsa)||rsa.getModulus().bitLength()!=3072||!rsa.getPublicExponent().equals(BigInteger.valueOf(65537))||!java.util.Arrays.equals(key.getEncoded(),der))throw invalid();
      return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(der));
    }catch(java.security.GeneralSecurityException ex){throw invalid();}
  }
  @PutMapping("/recipient") @Transactional
  public ResponseEntity<Map<String,Object>> register(@RequestBody JsonNode body){
    UUID owner=AuthSecurity.currentUser();long expected=revision(body,"publicSpki");
    String hash=recipient(body.path("publicSpki")),pub=body.path("publicSpki").asText();
    int changed=expected==0
      ?db.update("INSERT INTO owner_financial_inboxes(user_id,revision,public_spki,recipient_hash) VALUES (?,1,?,?) ON CONFLICT(user_id) DO NOTHING",owner,pub,hash)
      :db.update("UPDATE owner_financial_inboxes SET revision=revision+1,public_spki=?,recipient_hash=?,updated_at=clock_timestamp() WHERE user_id=? AND revision=? AND (recipient_hash IS NULL OR recipient_hash=?)",pub,hash,owner,expected,hash);
    if(changed!=1)throw conflict();return response(owner);
  }
  private record EncryptedSnapshot(String raw,String hash){}
  private EncryptedSnapshot checkedSnapshot(JsonNode n){
    if(!n.isTextual()||n.asText().length()>8000000)throw invalid();
    String raw=n.asText(),hash;
    try{
      JsonNode e=json.reader().with(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY).with(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).readTree(raw);
      if(!e.isObject()||e.size()!=6||!"atlas.private.encrypted.payments.v1".equals(e.path("type").asText())
        ||!e.path("version").isIntegralNumber()||!e.path("version").canConvertToLong()||e.path("version").asLong()!=1
        ||!e.path("recipient").isTextual()||!e.path("recipient").asText().matches("[0-9a-f]{64}")
        ||bytes(e.path("nonce"),16).length!=12||bytes(e.path("wrappedKey"),512).length!=384)throw invalid();
      int size=bytes(e.path("ciphertext"),6666700).length;
      if(size<16||size>5000016)throw invalid();hash=e.path("recipient").asText();
    }catch(com.fasterxml.jackson.core.JsonProcessingException ex){throw invalid();}
    return new EncryptedSnapshot(raw,hash);
  }
  private void writeSnapshot(UUID owner,long expected,EncryptedSnapshot snapshot){
    int changed=db.update("UPDATE owner_financial_inboxes SET revision=revision+1,envelope=?,updated_at=clock_timestamp() WHERE user_id=? AND revision=? AND recipient_hash=?",snapshot.raw(),owner,expected,snapshot.hash());
    if(changed!=1)throw conflict();
  }
  @PutMapping("/snapshot") @Transactional
  public ResponseEntity<Map<String,Object>> publish(@RequestBody JsonNode body){
    UUID owner=AuthSecurity.currentUser();long expected=revision(body,"envelope");
    writeSnapshot(owner,expected,checkedSnapshot(body.path("envelope")));return response(owner);
  }
  @DeleteMapping("/recipient") @Transactional
  public ResponseEntity<Map<String,Object>> revoke(@RequestParam long revision){
    UUID owner=AuthSecurity.currentUser();if(revision<1||revision>=MAX_REVISION)throw invalid();
    int changed=db.update("UPDATE owner_financial_inboxes SET revision=revision+1,public_spki=NULL,recipient_hash=NULL,envelope=NULL,updated_at=clock_timestamp() WHERE user_id=? AND revision=? AND recipient_hash IS NOT NULL",owner,revision);
    if(changed!=1)throw conflict();
    db.update("DELETE FROM owner_finance_publishers WHERE user_id=?",owner);
    return response(owner);
  }

  private static ResponseStatusException unauthorizedPublisher(){return new ResponseStatusException(HttpStatus.UNAUTHORIZED,"Invalid or expired publisher");}
  private static String tokenHash(String token){
    if(token==null||!token.matches("[A-Za-z0-9_-]{43}"))throw unauthorizedPublisher();
    try{return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(token.getBytes(java.nio.charset.StandardCharsets.US_ASCII)));}
    catch(java.security.GeneralSecurityException ex){throw new IllegalStateException("Publisher unavailable");}
  }
  private Map<String,Object> lockRecipient(UUID owner){
    var rows=db.queryForList("SELECT revision,public_spki,recipient_hash FROM owner_financial_inboxes WHERE user_id=? FOR UPDATE",owner);
    if(rows.isEmpty()||rows.getFirst().get("recipient_hash")==null)throw conflict();
    return rows.getFirst();
  }
  @PostMapping("/publisher") @Transactional
  public ResponseEntity<Map<String,Object>> issuePublisher(){
    UUID owner=AuthSecurity.currentUser();var inbox=lockRecipient(owner);
    byte[] secret=new byte[32];new java.security.SecureRandom().nextBytes(secret);
    String token=Base64.getUrlEncoder().withoutPadding().encodeToString(secret);
    java.util.Arrays.fill(secret,(byte)0);
    var expires=java.time.Instant.now().plus(java.time.Duration.ofDays(30));
    db.update("""
      INSERT INTO owner_finance_publishers(user_id,token_hash,recipient_hash,expires_at)
      VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
      token_hash=EXCLUDED.token_hash,recipient_hash=EXCLUDED.recipient_hash,expires_at=EXCLUDED.expires_at
      """,owner,tokenHash(token),inbox.get("recipient_hash"),java.sql.Timestamp.from(expires));
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("token",token,"expiresAt",expires.toString()));
  }
  @DeleteMapping("/publisher") @Transactional
  public ResponseEntity<Void> revokePublisher(){
    UUID owner=AuthSecurity.currentUser();
    // Use the same lock order as registration and publication.
    db.queryForList("SELECT revision FROM owner_financial_inboxes WHERE user_id=? FOR UPDATE",owner);
    db.update("DELETE FROM owner_finance_publishers WHERE user_id=?",owner);
    return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build();
  }
  private record Publisher(UUID owner,Map<String,Object> inbox){}
  private Publisher publisher(String token){
    String hash=tokenHash(token);
    var owners=db.queryForList("SELECT user_id FROM owner_finance_publishers WHERE token_hash=? AND expires_at>now()",UUID.class,hash);
    if(owners.size()!=1)throw unauthorizedPublisher();
    UUID owner=owners.getFirst();
    Map<String,Object> inbox;
    try{inbox=lockRecipient(owner);}catch(ResponseStatusException ex){throw unauthorizedPublisher();}
    // Recheck after obtaining the inbox lock: concurrent rotation or revocation
    // must not authorize an in-flight stale credential.
    Integer count=db.queryForObject("SELECT count(*) FROM owner_finance_publishers WHERE user_id=? AND token_hash=? AND recipient_hash=? AND expires_at>now()",Integer.class,owner,hash,inbox.get("recipient_hash"));
    if(count==null||count!=1)throw unauthorizedPublisher();
    return new Publisher(owner,inbox);
  }
  @GetMapping("/publisher/recipient") @Transactional
  public ResponseEntity<Map<String,Object>> publisherRecipient(@RequestHeader(value="X-Atlas-Inbox-Publisher",required=false) String token){
    var p=publisher(token);var i=p.inbox();
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("revision",i.get("revision"),"publicSpki",i.get("public_spki"),"recipient",i.get("recipient_hash")));
  }
  @PutMapping("/publisher/snapshot") @Transactional
  public ResponseEntity<Map<String,Object>> publisherSnapshot(@RequestHeader(value="X-Atlas-Inbox-Publisher",required=false) String token,@RequestBody JsonNode body){
    var p=publisher(token);long expected=revision(body,"envelope");
    writeSnapshot(p.owner(),expected,checkedSnapshot(body.path("envelope")));
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(Map.of("revision",expected+1));
  }
}
