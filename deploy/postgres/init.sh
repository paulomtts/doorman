#!/bin/bash
# Runs once, on an empty data volume: a separate database and login for OpenFGA and for doorman.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v openfga_password="$OPENFGA_DB_PASSWORD" -v doorman_password="$DOORMAN_DB_PASSWORD" <<'SQL'
CREATE ROLE openfga LOGIN PASSWORD :'openfga_password';
CREATE DATABASE openfga OWNER openfga;
CREATE ROLE doorman LOGIN PASSWORD :'doorman_password';
CREATE DATABASE doorman OWNER doorman;
REVOKE CONNECT ON DATABASE keycloak, openfga, doorman FROM PUBLIC;
SQL
