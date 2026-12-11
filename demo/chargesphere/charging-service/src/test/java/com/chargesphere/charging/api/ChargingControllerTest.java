package com.chargesphere.charging.api;

import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.chargesphere.charging.event.EnergyConsumedEvent;
import com.chargesphere.charging.kafka.ChargingEventProducer;
import java.math.BigDecimal;
import java.time.Instant;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(ChargingController.class)
class ChargingControllerTest {

    @Autowired
    private MockMvc mockMvc;

    @MockBean
    private ChargingEventProducer chargingEventProducer;

    @Test
    void postSessionPublishesEventAndReturnsAccepted() throws Exception {
        EnergyConsumedEvent event = new EnergyConsumedEvent(
                "ST-01",
                "SESS-25",
                new BigDecimal("25000"),
                "Wh",
                Instant.parse("2026-12-11T10:00:00Z")
        );
        when(chargingEventProducer.publishEnergyConsumed(
                "ST-01", "SESS-25", new BigDecimal("25")))
                .thenReturn(event);

        mockMvc.perform(post("/api/charging/sessions")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("""
                                {
                                  "stationId": "ST-01",
                                  "sessionId": "SESS-25",
                                  "energy": 25
                                }
                                """))
                .andExpect(status().isAccepted())
                .andExpect(jsonPath("$.stationId").value("ST-01"))
                .andExpect(jsonPath("$.sessionId").value("SESS-25"))
                .andExpect(jsonPath("$.energy").value(25000))
                .andExpect(jsonPath("$.unit").value("Wh"));
    }

    @Test
    void postSessionRejectsMissingFields() throws Exception {
        mockMvc.perform(post("/api/charging/sessions")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"stationId\":\"\",\"sessionId\":\"SESS-1\",\"energy\":10}"))
                .andExpect(status().isBadRequest());
    }

    @Test
    void healthEndpointReportsUnit() throws Exception {
        mockMvc.perform(get("/api/charging/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.service").value("charging-service"))
                .andExpect(jsonPath("$.unit").value("Wh"));
    }
}
