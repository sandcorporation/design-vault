#!/usr/bin/env bash
# scripts/ci/tested.sh 시험 — 가짜 gh 가 응답 파일에 --jq 를 건다. 네트워크 없음.
#   bash scripts/ci/tested_test.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cat >"$tmp/gh" <<'SH'
#!/usr/bin/env bash
# gh api <경로> --jq <식>
case "$2" in
  */pulls) file=pulls ;;
  */git/commits/main1) file=merged ;;
  */git/commits/head1) file=head ;;
  */compare/parent1...head1) file=compare ;;
  */runs\?head_sha=head1*) file=runs ;;
  */runs/7/jobs) file=jobs ;;
  *) exit 1 ;;
esac
jq -r "$4" "$FIXTURES/$file"
SH
chmod +x "$tmp/gh"
export PATH="$tmp:$PATH" FIXTURES="$tmp" GH_REPO=owner/name

reset() {
  cat >"$tmp/pulls" <<'J'
[{"merge_commit_sha":"main1","merged_at":"2000-01-01T00:00:00Z","base":{"ref":"main"},"head":{"sha":"head1","repo":{"full_name":"owner/name"}}}]
J
  echo '{"tree":{"sha":"t1"},"parents":[{"sha":"parent1"}]}' >"$tmp/merged"
  echo '{"tree":{"sha":"t1"}}' >"$tmp/head"
  echo '{"status":"ahead"}' >"$tmp/compare"
  echo '{"workflow_runs":[{"id":7,"status":"completed","conclusion":"success"}]}' >"$tmp/runs"
  echo '{"jobs":[{"name":"test","conclusion":"success","steps":[{"name":"전체 시험","conclusion":"success"}]}]}' >"$tmp/jobs"
}

pass=0 fail=0
check() {  # 이름, 기대
  local got
  got="$(bash "$here/tested.sh" main1 2>/dev/null)"
  if [ "$got" = "tested=$2" ]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    echo "실패: $1 ($got, 기대 $2)"
  fi
}
broken() {  # 이름, 응답 파일, sed 식
  reset
  sed -i "$3" "$tmp/$2"
  check "$1" false
}

reset
check '같은 트리를 전체 시험' true
broken 'PR 없는 push' pulls 's/main1/other/'
broken '포크 PR' pulls 's#owner/name#fork/name#'
broken '트리가 다름' head 's/t1/t2/'
broken '뒤처진 head' compare 's/ahead/diverged/'
broken '검사 실패' runs 's/"success"/"failure"/'
broken '초안의 가벼운 시험' jobs 's/전체 시험/바뀐 시험/'
broken '시험 건너뜀' jobs 's/"success"}]}]}/"skipped"}]}]}/'
reset
rm "$tmp/runs"
check '조회 실패' false

echo "tested.sh 시험: 통과 $pass, 실패 $fail"
[ "$fail" = 0 ]
