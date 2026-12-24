#!/bin/sh
# Every night, after 01:00 UTC: check the audit chain and the ledger, and erase the companies whose
# 30 days after a confirmed deletion are over (ADR-0092). These jobs use the schema-owner role.
set -u
run() {
  echo "$(date -u +%FT%TZ) $*"
  DB_ROLE=owner python manage.py "$@" || echo "$(date -u +%FT%TZ) FAILED: $*"
}
night=""
while true; do
  today="$(date -u +%F)"
  if [ "$(date -u +%H)" -ge 1 ] && [ "$night" != "$today" ]; then
    run audit_verify
    run ledger_integrity_check
    run tenancy_purge_workspaces
    night="$today"
  fi
  sleep 300
done
