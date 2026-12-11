package com.neuroaudit;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.scheduling.annotation.EnableAsync;

/** Entrypoint for the NeuroAudit Spring Boot API control plane. */
@SpringBootApplication
@EnableAsync
@ConfigurationPropertiesScan
public class NeuroAuditApplication {

    public static void main(String[] args) {
        SpringApplication.run(NeuroAuditApplication.class, args);
    }
}
