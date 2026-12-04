#!/usr/bin/env bash
# PR 이 문서만 바꿨나 — base…head 의 바뀐 파일을 본다. 「문서」의 정의는 이 파일에만 둔다.
#   bash scripts/ci/changed.sh <base> <head>   →  docs_only=true|false
#                                                 tests=all|none|<시험 파일 …>   (초안 PR 이 돌릴 시험)
# 바뀐 파일이 없으면 false(전체). git 이 실패하면 종료코드가 0 이 아니다. head 가 체크아웃돼 있어야 한다.
set -euo pipefail
[ "$#" = 2 ] || { echo "쓰는 법: changed.sh <base> <head>" >&2; exit 2; }

is_doc() {
  case "$1" in
    # 시험이 읽는 문서
    docs/operations.md) return 1 ;;
    # 시험 자료, 이미지에 들어가는 폴더(Dockerfile)
    tests/* | config/* | vault/* | spec/*) return 1 ;;
    *.md | docs/*) return 0 ;;
    *) return 1 ;;
  esac
}

# 파일 하나가 부르는 시험. 짝을 모르면 all.
tests_of() {
  local test
  # 셸에 낱말 하나로 넘기지 못할 이름은 all.
  [[ "$1" =~ ^[A-Za-z0-9_./-]+$ ]] || { echo all; return; }
  case "$1" in
    docs/operations.md) echo tests/test_body_limit.py tests/test_deploy.py ;;
    # 워크플로·CI 스크립트는 lint 잡의 셸 시험이 본다.
    .github/* | scripts/ci/*) ;;
    tests/test_*.py) [ ! -f "$1" ] || echo "$1" ;;
    vault/*.py)
      test="tests/test_$(basename "$1")"
      if [ -f "$test" ]; then echo "$test"; else echo all; fi
      ;;
    *) is_doc "$1" || echo all ;;
  esac
}

# --no-renames: 코드를 docs/ 로 옮긴 것은 지운 쪽 경로도 봐야 한다.
files="$(git -c core.quotepath=false diff --no-renames --name-only "$1...$2")"
docs_only=false
if [ -n "$files" ]; then
  docs_only=true
  while IFS= read -r file; do
    is_doc "$file" || docs_only=false
  done <<<"$files"
fi
echo "docs_only=$docs_only"

tests=all
if [ -n "$files" ]; then
  picked="$(while IFS= read -r file; do tests_of "$file"; done <<<"$files" | tr ' ' '\n' | sed '/^$/d' | sort -u)"
  case $'\n'"$picked"$'\n' in
    *$'\n'all$'\n'*) ;;
    $'\n\n') tests=none ;;
    *) tests="${picked//$'\n'/ }" ;;
  esac
fi
echo "tests=$tests"
