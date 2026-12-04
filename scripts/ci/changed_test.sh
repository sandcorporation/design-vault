#!/usr/bin/env bash
# scripts/ci/changed.sh 시험 — 임시 로컬 저장소. 네트워크 없음.
#   bash scripts/ci/changed_test.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
changed="$here/changed.sh"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export GIT_CONFIG_GLOBAL=/dev/null
git init -q -b main "$tmp"
cd "$tmp"
mkdir vault
echo code >vault/app.py
git add -A
git commit -q -m base
base=$(git rev-parse HEAD)

pass=0 fail=0
check() {  # 이름, 기대 출력
  local name="$1" want="docs_only=$2" got
  got="$(bash "$changed" "$base" HEAD | grep '^docs_only=')"
  if [ "$got" = "$want" ]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    echo "실패: $name ($got, 기대 $want)"
  fi
}
case_of() {  # 이름, 기대, 바꿀 파일...
  local name="$1" want="$2" file; shift 2
  git checkout -q --detach "$base"
  for file in "$@"; do
    mkdir -p "$(dirname "$file")"
    echo changed >>"$file"
  done
  git add -A
  git commit -q -m "$name"
  check "$name" "$want"
}

check '빈 목록' false
case_of '문서만' true README.md CLAUDE.md docs/guide.md docs/images/a.png
case_of '한글 이름 문서' true docs/안내.md
case_of '문서+코드' false README.md vault/app.py
case_of '시험이 읽는 문서' false docs/operations.md
case_of 'tests 아래 md' false tests/snapshots/design.md
case_of '이미지에 들어가는 spec' false spec/notes.md
case_of '이미지에 들어가는 vault' false vault/notes.md
case_of 'workflow' false .github/workflows/pr-check.yml

git checkout -q --detach "$base"
mkdir docs
git mv vault/app.py docs/app.py
git commit -q -m move
check '코드를 docs/ 로 옮김' false

# 초안 PR 이 돌릴 시험
light() {  # 이름, 기대, 바꿀 파일...
  local name="$1" want="tests=$2" file got; shift 2
  git checkout -q --detach "$base"
  for file in "$@"; do
    mkdir -p "$(dirname "$file")"
    echo changed >>"$file"
  done
  git add -A
  git commit -q -m "$name"
  got="$(bash "$changed" "$base" HEAD | grep '^tests=')"
  if [ "$got" = "$want" ]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
    echo "실패: $name ($got, 기대 $want)"
  fi
}
light '문서만' none README.md
light 'CI 만' none .github/workflows/pr-check.yml scripts/ci/x.sh
light '시험 파일' tests/test_a.py tests/test_a.py
light '시험이 읽는 문서' 'tests/test_body_limit.py tests/test_deploy.py' docs/operations.md
light '짝 시험이 있는 모듈' tests/test_claims.py vault/claims.py tests/test_claims.py
light '짝 없는 모듈' all vault/app.py tests/test_a.py
light '공용 시험 도우미' all tests/conftest.py
light '의존성' all uv.lock
light '이상한 이름' all 'tests/test_a b.py'

# base 가 앞서 나가도 PR 이 바꾼 것만 본다.
git checkout -q --detach "$base"
echo changed >>vault/app.py
git commit -q -am ahead
ahead=$(git rev-parse HEAD)
git checkout -q --detach "$base"
echo doc >README.md
git add -A
git commit -q -m doc
base="$ahead" check '앞선 base' true

if bash "$changed" 0000000000000000000000000000000000000000 HEAD >/dev/null 2>&1; then
  fail=$((fail + 1)); echo '실패: 없는 base 는 실패해야 한다'
else
  pass=$((pass + 1))
fi

echo "changed.sh 시험: 통과 $pass, 실패 $fail"
[ "$fail" = 0 ]
