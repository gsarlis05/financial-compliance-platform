#!/usr/bin/env bash
# The Invoicing & Payroll app on your own computer (docs/user-guide/invoicing-and-payroll-app.md).
#
#   scripts/local/invoicepay.sh install --email you@example.com   first time: build, start, sign-in
#   scripts/local/invoicepay.sh start | stop | status | logs [service]
#   scripts/local/invoicepay.sh backup                            database, sign-in data, secrets
#   scripts/local/invoicepay.sh restore backups/invoicepay-....tar.gz   replace everything
#   scripts/local/invoicepay.sh upgrade                           backup, rebuild, migrate
#   scripts/local/invoicepay.sh verify                            audit chain and ledger checks
#
# Everything runs in Docker and listens on 127.0.0.1 only. Nothing is sent anywhere.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIR="$ROOT/deploy/invoicepay"
ENV_FILE="$DIR/.env"
BACKUPS="${INVOICEPAY_BACKUPS:-$ROOT/backups}"
work=""  # the temporary folder of a backup or restore, removed when the script ends
trap '[ -z "$work" ] || rm -rf "$work"' EXIT
compose() { docker compose --project-directory "$DIR" -f "$DIR/compose.yaml" --env-file "$ENV_FILE" "$@"; }
say() { printf '%s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
secret() { python3 -c "import secrets; print(secrets.token_urlsafe($1))"; }
value() { grep "^$1=" "$ENV_FILE" | cut -d= -f2-; }
sums() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }

need_docker() {
  command -v docker >/dev/null || die "Docker is not installed. Install Docker Desktop (or Docker Engine) first."
  docker info >/dev/null 2>&1 || die "Docker is not running. Start Docker and try again."
  docker compose version >/dev/null 2>&1 || die "Docker Compose v2 is needed (docker compose)."
}
need_install() { need_docker; [ -f "$ENV_FILE" ] || die "Not installed yet."; }

write_env() {
  [ -f "$ENV_FILE" ] && return 0
  (umask 077; cat > "$ENV_FILE" <<ENV
# Secrets of your Invoicing & Payroll app. Keep this file; backups contain a copy. Never share it.
DJANGO_SECRET_KEY=$(secret 50)
POSTGRES_PASSWORD=$(secret 24)
POSTGRES_OWNER_PASSWORD=$(secret 24)
POSTGRES_APP_PASSWORD=$(secret 24)
KEYCLOAK_DB_PASSWORD=$(secret 24)
KEYCLOAK_ADMIN_PASSWORD=$(secret 24)
OIDC_CLIENT_SECRET=$(secret 32)
ENV
  )
  say "Secrets written to deploy/invoicepay/.env (readable by you only)."
}

build() {
  local flags=()
  if [ -n "${BUILD_CA:-}" ]; then  # behind a TLS-inspecting proxy, as in `make images`
    flags=(--network host --secret "id=extra_ca,src=$BUILD_CA" --build-arg HTTPS_PROXY --build-arg https_proxy)
  fi
  say "Building the app (a few minutes the first time)..."
  # ${flags[@]+...}: an empty list is an error under `set -u` in macOS's bash 3.2.
  docker build ${flags[@]+"${flags[@]}"} -q -t invoicepay-backend:local "$ROOT/backend" >/dev/null
  docker build ${flags[@]+"${flags[@]}"} -q --build-arg APP=invoicepay -t invoicepay-web:local "$ROOT/frontend" >/dev/null
}

wait_database() {
  for _ in $(seq 1 60); do
    compose exec -T postgres pg_isready -h 127.0.0.1 -U postgres -d invoicepay >/dev/null 2>&1 && return 0
    sleep 2
  done
  die "The database did not start in time."
}

wait_ready() {
  say "Waiting for the app to start..."
  for _ in $(seq 1 120); do
    # The API answers 401 to an anonymous /api/me once it is up behind the web server.
    if [ "$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8090/api/me)" = "401" ] \
       && curl -fs http://localhost:8081/realms/fcp/.well-known/openid-configuration >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  compose ps
  die "The app did not start in time. See: scripts/local/invoicepay.sh logs"
}

kcadm() { compose exec -T keycloak /opt/keycloak/bin/kcadm.sh "$@"; }

create_owner() {
  local email="$1" password
  password="$(secret 12)Aa1"
  kcadm config credentials --server http://localhost:8080 --realm master --user admin \
    --password "$(value KEYCLOAK_ADMIN_PASSWORD)" >/dev/null 2>&1
  if kcadm get users -r fcp -q "email=$email" --fields id | grep -q '"id"'; then
    say "A sign-in for $email already exists."
    return 0
  fi
  kcadm create users -r fcp -s "username=$email" -s "email=$email" -s enabled=true \
    -s emailVerified=true -s 'requiredActions=["CONFIGURE_TOTP","UPDATE_PASSWORD"]' >/dev/null 2>&1
  kcadm set-password -r fcp --username "$email" --new-password "$password" --temporary >/dev/null 2>&1
  say ""
  say "Your sign-in:   $email"
  say "First password: $password   (shown once; you choose a new one at first sign-in)"
  say "At first sign-in you also set up an authenticator app (one-time codes)."
}

cmd_install() {
  [ "${1:-}" = "--email" ] && [ -n "${2:-}" ] \
    || die "Give your email address: scripts/local/invoicepay.sh install --email you@example.com"
  need_docker
  write_env
  build
  compose up -d
  wait_ready
  create_owner "$2"
  say ""
  say "Ready. Open http://localhost:8090 and sign in."
  say "Make a backup now and then: scripts/local/invoicepay.sh backup"
}

cmd_backup() {
  need_install
  local stamp out
  stamp="$(date -u +%Y%m%d-%H%M%S)"
  mkdir -p "$BACKUPS"
  work="$(mktemp -d)"
  say "Backing up the database and the sign-in data..."
  compose exec -T postgres pg_dump -U postgres -Fc invoicepay > "$work/invoicepay.dump"
  compose exec -T postgres pg_dump -U postgres -Fc keycloak > "$work/keycloak.dump"
  cp "$ENV_FILE" "$work/env"
  printf 'created=%s\n' "$stamp" > "$work/manifest"
  (cd "$work" && sums invoicepay.dump keycloak.dump env manifest > SHA256SUMS)
  out="$BACKUPS/invoicepay-$stamp.tar.gz"
  (umask 077; tar -C "$work" -czf "$out" .)
  rm -rf "$work"; work=""
  say "Backup written: $out"
  say "It holds salaries and your secrets: keep it somewhere safe (an encrypted disk)."
}

cmd_restore() {
  local file="${1:-}" answer
  [ -f "$file" ] || die "Give a backup file: scripts/local/invoicepay.sh restore backups/invoicepay-....tar.gz"
  need_docker
  work="$(mktemp -d)"
  tar -C "$work" -xzf "$file"
  [ -f "$work/invoicepay.dump" ] || die "This is not a backup of the Invoicing & Payroll app."
  (cd "$work" && sums -c --status SHA256SUMS) || die "The backup is damaged (checksums do not match)."
  say "This replaces everything in your Invoicing & Payroll app with the backup of $(cut -d= -f2 "$work/manifest")."
  if [ "${INVOICEPAY_YES:-}" != "1" ]; then
    read -r -p "Type RESTORE to continue: " answer
    [ "$answer" = "RESTORE" ] || die "Cancelled."
  fi
  (umask 077; cp "$work/env" "$ENV_FILE")
  compose down >/dev/null 2>&1 || true
  docker volume rm invoicepay_pgdata >/dev/null 2>&1 || true
  compose up -d postgres
  wait_database
  # As the superuser, keeping every object's owner (see scripts/local/fcp.sh).
  compose exec -T postgres pg_restore -U postgres -d invoicepay --exit-on-error < "$work/invoicepay.dump"
  compose exec -T postgres pg_restore -U postgres -d keycloak --exit-on-error < "$work/keycloak.dump"
  compose up -d
  wait_ready
  cmd_verify
  say "Restored."
}

cmd_verify() {
  need_install
  say "Checking the audit chain and the ledger..."
  compose exec -T -e DB_ROLE=owner -e POSTGRES_OWNER_USER=fcp_owner \
    -e "POSTGRES_OWNER_PASSWORD=$(value POSTGRES_OWNER_PASSWORD)" api \
    sh -c 'python manage.py audit_verify && python manage.py ledger_integrity_check'
}

cmd_upgrade() {
  need_install
  compose up -d postgres
  wait_database
  cmd_backup
  build
  compose up -d   # the migrate service runs first; the API waits for it
  compose restart web >/dev/null  # it resolves the API's address when it starts
  wait_ready
  cmd_verify
  say "Upgraded."
}

command="${1:-}"
[ $# -eq 0 ] || shift
case "$command" in
  install) cmd_install "$@" ;;
  start) need_install; compose up -d; wait_ready; say "Running: http://localhost:8090" ;;
  stop) need_install; compose stop; say "Stopped. Your data is kept." ;;
  status) need_install; compose ps ;;
  logs) need_install; compose logs --tail 200 "$@" ;;
  backup) cmd_backup ;;
  restore) cmd_restore "$@" ;;
  upgrade) cmd_upgrade ;;
  verify) cmd_verify ;;
  *) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
