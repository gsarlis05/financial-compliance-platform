#!/usr/bin/env bash
# Prove that each custom CI gate actually fails on a deliberate violation (AC-M0-2).
# Violations are generated in temporary directories at run time and never committed.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
GITLEAKS_IMAGE="${GITLEAKS_IMAGE:-zricethezav/gitleaks:v8.30.1}"
SEMGREP_IMAGE="${SEMGREP_IMAGE:-semgrep/semgrep:1.183.0}"
failures=0

expect_failure() {
  local name="$1"; shift
  if "$@" >"$WORK/out.log" 2>&1; then
    echo "GATE NOT PROVEN: '$name' passed on a deliberate violation"; cat "$WORK/out.log"
    failures=$((failures + 1))
  else
    echo "ok: '$name' rejects a deliberate violation"
  fi
}

# 1. Secret scanning: a fake AWS access key generated now.
mkdir -p "$WORK/secrets"
key="AKIA$(python3 -c 'import secrets; print("".join(secrets.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567") for _ in range(16)))')"
printf 'aws_access_key_id = %s\n' "$key" >"$WORK/secrets/config.ini"
expect_failure "gitleaks" docker run --rm -v "$WORK/secrets:/scan:ro" "$GITLEAKS_IMAGE" dir /scan --no-banner

# 2. Module boundaries: tax imports ledger internals instead of ledger.api.
cp -r "$ROOT/backend/src" "$ROOT/backend/tools" "$ROOT/backend/pyproject.toml" "$WORK/"
mkdir -p "$WORK/src/fcp/modules/ledger"
printf '"""Fixture."""\n' >"$WORK/src/fcp/modules/ledger/models.py"
printf 'from fcp.modules.ledger import models  # noqa\n' >>"$WORK/src/fcp/modules/tax/api.py"
expect_failure "import-linter" env -C "$WORK" PYTHONPATH="$WORK/src:$WORK" \
  uv run --project "$ROOT/backend" --no-sync lint-imports --no-cache

# 3. No floating point in domain code.
printf 'RATE = 0.15\n' >"$WORK/float_fixture.py"
expect_failure "no-float" env -C "$ROOT/backend" \
  uv run --no-sync python -m tools.fcp_lint.no_float "$WORK/float_fixture.py"

# 4. Semgrep rules: annotated fixtures must match exactly (ruleid/ok comments).
if docker run --rm -v "$ROOT:/src" -w /src "$SEMGREP_IMAGE" semgrep --test --metrics=off \
  --config .semgrep/python.yaml .semgrep/python.py >"$WORK/out.log" 2>&1 \
  && grep -q "All tests passed" "$WORK/out.log"; then
  echo "ok: 'semgrep' rule fixtures match"
else
  echo "GATE NOT PROVEN: semgrep rule tests failed"; cat "$WORK/out.log"; failures=$((failures + 1))
fi

# 5. Rule test cases (AC-R3): the employee's Social Insurance rate of 2026 changed in a copy.
cp -r "$ROOT/backend/src" "$WORK/rules-src"
python3 - "$WORK/rules-src/fcp/modules/taxrules/data/cy_payroll.json" <<'PY'
import json, sys
path = sys.argv[1]
data = json.load(open(path, encoding="utf-8"))
[rule] = [r for r in data["rule_sets"] if r["id"] == "CY:PAY:2026"]
for c in rule["contributions"]:
    if (c["code"], c["payer"]) == ("SI", "EMPLOYEE"):
        c["rate"] = "0.089"
json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
PY
expect_failure "rule-cases" env -C "$ROOT/backend" PYTHONPATH="$WORK/rules-src" \
  DJANGO_SETTINGS_MODULE=fcp.settings.test uv run --no-sync python manage.py run_rule_cases

if [ "$failures" -gt 0 ]; then
  echo "$failures gate(s) not proven"; exit 1
fi
echo "All gates proven."
