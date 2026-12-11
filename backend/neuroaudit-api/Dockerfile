FROM eclipse-temurin:17-jdk-alpine AS builder
WORKDIR /build

COPY .mvn/ .mvn/
COPY mvnw pom.xml ./
RUN chmod +x mvnw && ./mvnw -B dependency:go-offline

COPY src/ src/
RUN ./mvnw -B package -DskipTests

FROM eclipse-temurin:17-jre-alpine
WORKDIR /app

RUN addgroup -S neuroaudit && adduser -S neuroaudit -G neuroaudit \
    && mkdir -p /app/data/uploads \
    && chown -R neuroaudit:neuroaudit /app

COPY --from=builder --chown=neuroaudit:neuroaudit /build/target/neuroaudit-api-*.jar /app/app.jar

USER neuroaudit
EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=6 \
  CMD wget -qO- http://127.0.0.1:8080/actuator/health | grep -q '"status":"UP"' || exit 1

ENTRYPOINT ["java", "-jar", "/app/app.jar"]
