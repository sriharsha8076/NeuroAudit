FROM maven:3.9.9-eclipse-temurin-17-alpine AS build
WORKDIR /workspace

COPY pom.xml .
COPY charging-service/pom.xml charging-service/pom.xml
COPY billing-service/pom.xml billing-service/pom.xml
RUN mvn -B -pl charging-service -am dependency:go-offline

COPY charging-service/src charging-service/src
RUN mvn -B -pl charging-service package -DskipTests

FROM eclipse-temurin:17-jre-alpine
WORKDIR /app
COPY --from=build /workspace/charging-service/target/charging-service-*.jar app.jar
EXPOSE 8081
ENTRYPOINT ["java", "-jar", "/app/app.jar"]
