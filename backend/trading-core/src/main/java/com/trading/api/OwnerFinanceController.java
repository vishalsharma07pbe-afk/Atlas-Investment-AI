package com.trading.api;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.Base64;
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

/** Owner-authorized encrypted snapshot transport. Never decrypts, logs or sends
 * financial data to the intelligence service. The existing browser ledger
 * validator remains the authority for decrypted contents. */
@RestController
@RequestMapping("/api/v1/finance/snapshot")
public class OwnerFinanceController {
  private static final long MAX_REVISION=9007199254740991L;
  private final JdbcTemplate db;
  private final ObjectMapper json;
  public OwnerFinanceController(JdbcTemplate db,ObjectMapper json){this.db=db;this.json=json;}
  private ResponseEntity<Map<String,Object>> snapshot(UUID owner){
    var rows=db.queryForList("SELECT revision,envelope FROM owner_financial_snapshots WHERE user_id=?",owner);
    Map<String,Object> body=new LinkedHashMap<>();
    body.put("revision",rows.isEmpty()?0:rows.getFirst().get("revision"));
    body.put("envelope",rows.isEmpty()?null:rows.getFirst().get("envelope"));
    return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(body);
  }
  @GetMapping public ResponseEntity<Map<String,Object>> read(){return snapshot(AuthSecurity.currentUser());}
  private static ResponseStatusException invalid(){return new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid encrypted finance snapshot");}
  private static byte[] bytes(JsonNode n){
    if(!n.isTextual())throw invalid();
    try{
      String text=n.asText();
      byte[] decoded=Base64.getDecoder().decode(text);
      if(!Base64.getEncoder().encodeToString(decoded).equals(text))throw invalid();
      return decoded;
    }catch(IllegalArgumentException e){throw invalid();}
  }
  private String envelope(JsonNode n){
    if(n.isNull())return null;
    if(!n.isTextual()||n.asText().length()>8000000)throw invalid();
    String value=n.asText();
    try{
      JsonNode e=json.reader().with(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY)
        .with(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).readTree(value);
      if(!e.isObject()||e.size()!=4||!e.path("version").isIntegralNumber()||e.path("version").asLong()!=1
        ||bytes(e.path("salt")).length!=16||bytes(e.path("iv")).length!=12||bytes(e.path("ciphertext")).length<16)throw invalid();
      return value;
    }catch(com.fasterxml.jackson.core.JsonProcessingException ex){throw invalid();}
  }
  @PutMapping @Transactional
  public ResponseEntity<Map<String,Object>> replace(@RequestBody JsonNode body){
    UUID owner=AuthSecurity.currentUser();
    if(body==null||!body.isObject()||body.size()!=2||!body.has("revision")||!body.has("envelope")
      ||!body.path("revision").isIntegralNumber()||!body.path("revision").canConvertToLong())throw invalid();
    long expected=body.path("revision").asLong();
    if(expected<0||expected>=MAX_REVISION)throw invalid();
    String value=envelope(body.path("envelope"));
    int changed=expected==0
      ?db.update("INSERT INTO owner_financial_snapshots(user_id,revision,envelope) VALUES (?,1,?) ON CONFLICT(user_id) DO NOTHING",owner,value)
      :db.update("UPDATE owner_financial_snapshots SET revision=revision+1,envelope=?,updated_at=clock_timestamp() WHERE user_id=? AND revision=?",value,owner,expected);
    if(changed!=1)throw new ResponseStatusException(HttpStatus.CONFLICT,"Finance snapshot changed; reopen before saving");
    if(value==null){
      // Revoke the encrypted inbox and write-only capability in the same transaction.
      // Keep the revision tombstone so a stale publisher cannot recreate the snapshot.
      db.update("UPDATE owner_financial_inboxes SET revision=revision+1,public_spki=NULL,recipient_hash=NULL,envelope=NULL,updated_at=clock_timestamp() WHERE user_id=? AND recipient_hash IS NOT NULL",owner);
      db.update("DELETE FROM owner_finance_publishers WHERE user_id=?",owner);
    }
    return snapshot(owner);
  }
}
