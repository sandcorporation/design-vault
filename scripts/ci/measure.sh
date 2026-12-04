#!/usr/bin/env bash
# 임시 측정(#40) — 병합 전에 지운다.
set -euo pipefail
export DB_HOST=127.0.0.1 DB_NAME=design_vault DB_USER=design_vault TEST_DEADLINE=0
now() { date +%s.%N; }
since() { echo "$(now) - $1" | bc; }

t=$(now)
timeout 40 google-chrome --headless=new --disable-gpu --dump-dom about:blank >/dev/null 2>&1 || echo "M prewarm failed"
echo "M chrome-prewarm $(since "$t")"
t=$(now)
out=$(uv run --locked pytest -q --assert=plain --durations=0 tests/test_browser.py 2>&1) || true
echo "M browser-after-prewarm wall=$(since "$t") :: $(tail -1 <<<"$out")"
grep -E 's (setup|call) ' <<<"$out" | head -3 | sed 's/^/M   warm /'

git fetch -q --depth=1 origin 4127de0893fa2ee86ac69f82f28e4a8f3224c9c2 2>/dev/null ||
  git fetch -q --depth=50 origin main
git worktree add -q --detach "$RUNNER_TEMP/old" 4127de0
(cd "$RUNNER_TEMP/old" && uv sync -q --locked && uv run --locked pytest -q --collect-only >/dev/null)
uv run --locked pytest -q --assert=plain --collect-only >/dev/null

run() { # 이름, 폴더, pytest 인자…
  local name=$1 dir=$2 t out
  shift 2
  t=$(now)
  out=$(cd "$dir" && uv run --locked pytest -q --durations=3 "$@" 2>&1) || { echo "$out" | tail -30; exit 1; }
  echo "M $name wall=$(since "$t") :: $(tail -1 <<<"$out")"
  grep -E '^[0-9.]+s (setup|call) ' <<<"$out" | sed 's/^/M     /'
}
for i in 1 2; do
  run "pre39#$i" "$RUNNER_TEMP/old"
  run "now#$i(no-template)" . --assert=plain --random-order --junitxml=junit.xml
done

uv run --locked python manage.py migrate --noinput --settings=tests.settings >/dev/null 2>&1
bash scripts/ci/db.sh dump .ci-cache/pgtpl.sql
