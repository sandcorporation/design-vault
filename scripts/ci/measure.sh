#!/usr/bin/env bash
# 임시 측정(#40) — 병합 전에 지운다.
set -euo pipefail
export DB_HOST=127.0.0.1 DB_NAME=design_vault DB_USER=design_vault TEST_DEADLINE=0
now() { date +%s.%N; }
t=$(now)
uv run --locked python manage.py migrate --noinput --settings=tests.settings >/dev/null
bash scripts/ci/db.sh dump .ci-cache/m.sql
bash scripts/ci/db.sh restore .ci-cache/m.sql
export TEST_DB_TEMPLATE=design_vault_template
echo "M template $(echo "$(now) - $t" | bc)"
uv run --locked pytest -q --assert=plain --collect-only >/dev/null # pyc 데우기
t=$(now)
out=$(uv run --locked pytest -q --assert=plain --durations=0 tests/test_browser.py 2>&1) || true # 첫 Chrome 기동 데우기
echo "M cold-browser wall=$(echo "$(now) - $t" | bc) :: $(tail -1 <<<"$out")"
grep -E 's (setup|call|teardown) ' <<<"$out" | head -4 | sed 's/^/M   cold /'

run() { # 이름, pytest 인자…
  local name=$1 t out
  shift
  t=$(now)
  out=$(uv run --locked pytest -q --assert=plain "$@" 2>&1) || { echo "$out" | tail -30; exit 1; }
  echo "M $name wall=$(echo "$(now) - $t" | bc) :: $(tail -1 <<<"$out")"
  if [[ "$*" == *--durations=0* ]]; then
    awk '/s (setup|call|teardown) /{split($3,a,"::"); sum[$2]+=$1; f[a[1]" "$2]+=$1}
      END{for(k in sum) print "M   phase", k, sum[k]; for(k in f) if (f[k]>0.8) print "M   file", k, f[k]}' <<<"$out"
  fi
}
for i in 1 2; do
  run "browser trace=on#$i" tests/test_browser.py --durations=0
  M_NO_TRACE=1 run "browser trace=off#$i" tests/test_browser.py --durations=0
done
tx="tests/test_browser.py tests/test_claims.py tests/test_models.py"
run "tx fast_flush" $tx --durations=0
M_FULL_FLUSH=1 run "tx full_flush" $tx --durations=0
run "full all-on" --random-order --durations=0 --junitxml=junit.xml
run "full no-random" --durations=0 --junitxml=junit.xml
run "full no-random,no-junit,no-timeout" -o timeout=0
M_NO_PRELOAD=1 run "full no-preload" --random-order --durations=0
