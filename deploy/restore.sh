#!/bin/sh
set -eu
: "${PGDATABASE:?Set PGDATABASE to a new empty database}"
unset FOLIO_DATABASE_URL
exec python snapshots.py restore "${1:?Specify a trusted archive}"
