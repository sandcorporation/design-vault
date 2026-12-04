#!/usr/bin/env bash
# main 의 커밋이 PR 검사에서 이미 전체 시험을 통과한 내용인가 — release 가 다시 돌리지 않으려고 본다.
#   bash scripts/ci/tested.sh <sha>   →  tested=true|false
# 아래가 모두 맞아야 true. 하나라도 아니거나 조회가 실패하면 false(시험을 돌린다).
#   1. 이 저장소 브랜치에서 main 으로 병합된 PR 의 병합 커밋이다.
#   2. 그 커밋과 PR head 의 트리가 같고, 그 커밋의 첫 부모가 head 의 조상이다
#      (PR 검사는 base 와 head 를 합친 트리를 돌린다 — base 가 head 안이면 그 트리가 head 의 트리다).
#   3. head 의 마지막 PR 검사 실행이 success 이고 「전체 시험」 단계가 돌아 통과했다.
# 환경변수: GH_REPO(owner/name), GH_TOKEN(actions·contents·pull-requests 읽기). 시험: scripts/ci/tested_test.sh
set -euo pipefail
[ "$#" = 1 ] || { echo "쓰는 법: tested.sh <커밋 sha>" >&2; exit 2; }
sha="$1"
repo="${GH_REPO:?}"

no() { echo "다시 시험한다: $1" >&2; echo "tested=false"; exit 0; }
api() { gh api "repos/$repo/$1" --jq "$2"; }

head="$(api "commits/$sha/pulls" "[.[] | select(.merge_commit_sha == \"$sha\" and .merged_at != null
  and .base.ref == \"main\" and .head.repo.full_name == \"$repo\")] | .[0].head.sha // empty")" || no "PR 조회 실패"
[ -n "$head" ] || no "병합된 PR 이 없다"

commit="$(api "git/commits/$sha" '.tree.sha + " " + .parents[0].sha')" || no "커밋 조회 실패"
read -r tree parent <<<"$commit"
head_tree="$(api "git/commits/$head" .tree.sha)" || no "head 조회 실패"
[ -n "$tree" ] && [ "$tree" = "$head_tree" ] || no "트리가 PR head($head)와 다르다"

status="$(api "compare/$parent...$head" .status)" || no "비교 실패"
case "$status" in ahead | identical) ;; *) no "PR head 가 병합 직전 main 을 품지 않는다($status)" ;; esac

run="$(api "actions/workflows/pr-check.yml/runs?head_sha=$head&event=pull_request&per_page=1" \
  '.workflow_runs[0] | select(.status == "completed" and .conclusion == "success") | .id')" || no "실행 조회 실패"
[ -n "$run" ] || no "head 의 마지막 PR 검사가 success 가 아니다"

full="$(api "actions/runs/$run/jobs" '[.jobs[] | select(.name == "test" and .conclusion == "success")
  | .steps[] | select(.name == "전체 시험" and .conclusion == "success")] | length')" || no "잡 조회 실패"
[ "$full" = 1 ] || no "PR 검사 $run 은 전체 시험을 돌리지 않았다"

echo "PR 검사 $run 이 같은 트리($tree)의 전체 시험을 통과했다" >&2
echo "tested=true"
