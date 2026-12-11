FROM maven:3.9.9-eclipse-temurin-17-alpine AS build
WORKDIR /workspace

COPY pom.xml .
COPY charging-service/pom.xml charging-service/pom.xml
COPY billing-service/pom.xml billing-service/pom.xml
RUN mvn -B -pl billing-service -am dependency:go-offline

COPY billing-service/src billing-service/src
RUN mvn -B -pl billing-service package -DskipTests

FROM eclipse-temurin:17-jre-alpine
WORKDIR /app
COPY --from=build /workspace/billing-service/target/billing-service-*.jar app.jar
EXPOSE 8082
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
