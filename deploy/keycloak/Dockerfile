# Keycloak with doorman's login theme and its require-app-member step, for every realm doorman runs on.
# The step is compiled here against Keycloak's own jars, with nothing downloaded; no jar is kept in the repository.
ARG KEYCLOAK=quay.io/keycloak/keycloak:26.8.2

FROM ${KEYCLOAK} AS keycloak

FROM eclipse-temurin:21-jdk AS step
COPY --from=keycloak /opt/keycloak/lib/lib/main/ /keycloak/
COPY require-app-member/ /step/
RUN javac --release 21 -nowarn -cp '/keycloak/*' -d /classes /step/src/doorman/*.java \
 && cp -r /step/META-INF /classes/ \
 && jar --create --file /require-app-member.jar -C /classes .

FROM ${KEYCLOAK}
COPY --from=step /require-app-member.jar /opt/keycloak/providers/
COPY themes/doorman/ /opt/keycloak/themes/doorman/
RUN /opt/keycloak/bin/kc.sh build --db=postgres --health-enabled=true
