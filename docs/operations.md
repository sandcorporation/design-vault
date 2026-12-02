# 운영

## 프로세스

| 프로세스 | 명령 |
|---|---|
| web | 이미지 기본 명령(gunicorn, 8000) |
| worker | `python manage.py kit_worker` |

배포 때 `python manage.py migrate --noinput`, 이어서 `python manage.py kit_check --deploy` 를 돌리고 그 뒤에 프로세스를 바꾼다. 상태 확인은 `/healthz`(살아 있음)·`/readyz`(DB·워커).

worker 는 매시 30분에 청소를 돈다. 마지막 claim 이 만료되고 60분 넘게 아무도 다시 집지 않은 진행 요청은 실패(「처리 시간 초과」)로 닫고, 제출하지 않은 스크린샷을 지운다.

## 환경 변수

키 목록은 `.env.example`. `DJANGO_DEBUG` 는 `1` 일 때만 켜진다.

`BACKUP_STATUS_FILE`·`BACKUP_DESTINATION` 이 비어 있으면 `kit_check --deploy` 가 실패한다. `SECURE_HSTS_SECONDS` 는 비우면 0 이고 경고가 난다.

`STORAGE_BACKEND=local` 이면 `STORAGE_LOCAL_ROOT` 를 web·worker 가 함께 쓰는 영구 볼륨에 둔다. `s3` 면 `S3_*`.

## 사람 접근

- `DESIGN_VAULT_ALLOWED_SUBS` 에 있는 `sub` 의 계정만 들어온다. 비어 있으면 아무도 못 들어간다.
- 계정의 `sub` 는 키트 외부 신원(`ExternalIdentity`, 제공자 `DESIGN_VAULT_LOGIN_PROVIDER`)에서 읽는다.
- 인증 서버로 하는 브라우저 로그인은 [sandcorp-kit#165](https://github.com/sandcorporation/sandcorp-kit/issues/165) 가 반영된 키트 판이 있어야 열린다. 그 전에는 운영에서 로그인할 수 없다.

## 디자인 봇

봇은 `OIDC_ISSUER` 의 client_credentials 토큰(`aud` = `MCP_RESOURCE_URL`, 스코프 `design:read design:write`)으로 `/mcp` 를 부른다.

처리할 것은 `list_requests(status="claimable")` 로 훑는다(대기 + claim 이 만료된 진행). `queued` 만 보면 처리 중에 멈춘 요청을 다시 집지 못한다.

제출 본문 상한: 원문 파일 `content` 합 + `example_html` 은 UTF-8 JSON 문자열로 819200 바이트까지(파일 하나는 200KB). 봇은 JSON 을 UTF-8 그대로 보낸다 — 한글을 `\uXXXX` 로 바꿔 보내면 `/mcp` 본문 상한 1MB 를 넘을 수 있다.

`source.value` 는 요청한 원천과 같아야 하고 `source.pages` 는 같은 도메인(GitHub 는 같은 저장소)만 받는다.

클라이언트 등록(`design_bot` 역할 배정)·끄기는 [sandcorp-kit#175](https://github.com/sandcorporation/sandcorp-kit/issues/175) 가 반영된 키트 판이 있어야 한다. 그 전에는 봇이 `/mcp` 를 쓸 수 없다.

## 배포

`main` 에 병합되면 Actions `release` 가 이미지를 ghcr 에 올린다. `Jenkinsfile` 의 `production` 단계는 Jenkins 설정의 `DEPLOY_AGENT`·`DEPLOY_DIR`·`IMAGE` 를 읽는다. `DEPLOY_DIR` 에는 `web`·`worker` 서비스(이미지 `${APP_IMAGE}`)가 있는 compose 파일과 환경 파일을 둔다.
