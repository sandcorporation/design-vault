#!/usr/bin/env bash
# PR 이 문서만 바꿨나 — base…head 의 바뀐 파일을 본다. 「문서」의 정의는 이 파일에만 둔다.
#   bash scripts/ci/changed.sh <base> <head>   →  docs_only=true|false
# 바뀐 파일이 없으면 false(전체). git 이 실패하면 종료코드가 0 이 아니다.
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
