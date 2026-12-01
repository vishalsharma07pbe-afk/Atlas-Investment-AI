package com.trading.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class FinancePlanControllerTest {
  @Test void onlyReadOnlyScopedRoutesAreAccepted()throws Exception{
    var json=new ObjectMapper();
    var route=json.readTree("{\"tool\":\"spending\",\"month\":\"2026-11\",\"category\":\"Food\"}");
    assertTrue(FinancePlanController.validRoute(route,"2026-11"));
    assertFalse(FinancePlanController.validRoute(route,"2026-10"));
    assertFalse(FinancePlanController.validRoute(json.readTree("{\"tool\":\"execute\",\"month\":\"2026-11\",\"category\":null}"),"2026-11"));
    assertFalse(FinancePlanController.validRoute(json.readTree("{\"tool\":\"saving\",\"month\":\"2026-11\",\"category\":\"Food\"}"),"2026-11"));
    assertThrows(IllegalStateException.class,()->new FinancePlanController(json,true,""));
  }
}
