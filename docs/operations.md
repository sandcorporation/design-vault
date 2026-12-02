# 운영

## 프로세스

| 프로세스 | 명령 |
|---|---|
| web | 이미지 기본 명령(gunicorn, 8000) |
| worker | `python manage.py kit_worker` |

배포 때 `python manage.py migrate --noinput` 을 먼저 돌린다. 상태 확인은 `/healthz`(살아 있음)·`/readyz`(DB·워커).

## 환경 변수

키 목록은 `.env.example`. `DJANGO_DEBUG` 는 `1` 일 때만 켜진다.

`STORAGE_BACKEND=local` 이면 `STORAGE_LOCAL_ROOT` 를 web·worker 가 함께 쓰는 영구 볼륨에 둔다. `s3` 면 `S3_*`.

## 사람 접근

- `DESIGN_VAULT_ALLOWED_SUBS` 에 있는 `sub` 의 계정만 들어온다. 비어 있으면 아무도 못 들어간다.
- 계정의 `sub` 는 키트 외부 신원(`ExternalIdentity`, 제공자 `DESIGN_VAULT_LOGIN_PROVIDER`)에서 읽는다.
- 인증 서버로 하는 브라우저 로그인은 [sandcorp-kit#165](https://github.com/sandcorporation/sandcorp-kit/issues/165) 가 반영된 키트 판이 있어야 열린다. 그 전에는 운영에서 로그인할 수 없다.

## 디자인 봇

봇은 `OIDC_ISSUER` 의 client_credentials 토큰(`aud` = `MCP_RESOURCE_URL`, 스코프 `design:read design:write`)으로 `/mcp` 를 부른다.

클라이언트 등록(`design_bot` 역할 배정)·끄기는 [sandcorp-kit#175](https://github.com/sandcorporation/sandcorp-kit/issues/175) 가 반영된 키트 판이 있어야 한다. 그 전에는 봇이 `/mcp` 를 쓸 수 없다.

## 배포

`main` 에 병합되면 Actions `release` 가 이미지를 ghcr 에 올린다. `Jenkinsfile` 의 `production` 단계는 Jenkins 설정의 `DEPLOY_AGENT`·`DEPLOY_DIR`·`IMAGE` 를 읽는다. `DEPLOY_DIR` 에는 `web`·`worker` 서비스(이미지 `${APP_IMAGE}`)가 있는 compose 파일과 환경 파일을 둔다.
