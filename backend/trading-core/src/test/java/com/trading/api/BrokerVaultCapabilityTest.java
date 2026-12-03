package com.trading.api;

import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.server.ResponseStatusException;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class BrokerVaultCapabilityTest {
  @AfterEach void clear(){SecurityContextHolder.clearContext();}

  @Test void missingKeyDisablesCredentialStorageWithoutExposingOrCreatingOne(){
    var controller=new BrokerVaultController(null,"");
    SecurityContextHolder.getContext().setAuthentication(
        new UsernamePasswordAuthenticationToken(UUID.randomUUID(),null,List.of()));
    var capability=controller.capability();
    assertThat(capability.get("credential_storage")).isEqualTo("UNAVAILABLE_MASTER_KEY");
    assertThat(capability.get("manual_holdings_supported")).isEqualTo(true);
    assertThat(capability.toString()).doesNotContain("accessToken","masterKey");
    assertThatThrownBy(()->controller.store(new BrokerVaultController.TokenInput(
        "synthetic-test-token",OffsetDateTime.now().plusDays(1))))
        .isInstanceOf(ResponseStatusException.class)
        .hasMessageContaining("503 SERVICE_UNAVAILABLE");
  }
}
