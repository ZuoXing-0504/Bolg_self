#!/bin/sh
set -eu
psql -X -v ON_ERROR_STOP=1 --username postgres --dbname postgres <<'SQL'
\getenv password BLOG_PASSWORD
CREATE ROLE folio LOGIN PASSWORD :'password';
CREATE DATABASE folio OWNER folio;
SQL
