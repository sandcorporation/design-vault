#!/usr/bin/env bash
# Jenkinsfile(sandcorpDeploy)이 배포 에이전트에서 부른다.
# 입력: APP_IMAGE(올릴 이미지:커밋 SHA), DEPLOY_DIR(compose 파일과 환경 파일이 있는 폴더, Jenkins 설정).
# 종료 코드: 1 교체 전에 실패(살아 있는 서비스는 그대로), 2 교체 중·뒤 실패.
# 실패 출력은 공개 PR 댓글에 실릴 수 있다 — 경로·주소·환경 값을 찍지 않는다.
set -euo pipefail

[ -n "${APP_IMAGE:-}" ] || { echo "APP_IMAGE 가 없다" >&2; exit 1; }
[ -n "${DEPLOY_DIR:-}" ] || { echo "Jenkins 설정에 DEPLOY_DIR 가 없다" >&2; exit 1; }
cd "$DEPLOY_DIR" 2>/dev/null || { echo "DEPLOY_DIR 에 들어갈 수 없다" >&2; exit 1; }

# 라이브러리가 주는 값을 지운다 — 프로젝트 이름·파일이 바뀌면 떠 있는 서비스와 다른 묶음이 생긴다.
unset COMPOSE_PROJECT_NAME COMPOSE_FILE

docker compose pull web worker || exit 1
docker compose run --rm web python manage.py migrate --noinput || exit 1
docker compose run --rm web python manage.py kit_check --deploy || exit 1
docker compose up -d --wait web worker || exit 2
