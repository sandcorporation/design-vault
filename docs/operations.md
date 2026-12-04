# 운영

## 프로세스

| 프로세스 | 명령 |
|---|---|
| web | 이미지 기본 명령(gunicorn, 8000) |
| worker | `python manage.py kit_worker` |

배포 때 `python manage.py migrate --noinput`, 이어서 `python manage.py kit_check --deploy` 를 돌리고 그 뒤에 프로세스를 바꾼다. 상태 확인은 `/healthz`(살아 있음)·`/readyz`(DB·워커).

worker 는 매시 30분에 청소를 돈다. 마지막 claim 이 만료되고 60분 넘게 아무도 다시 집지 않은 진행 요청은 실패(「처리 시간 초과」)로 닫고, 제출하지 않은 스크린샷(완료하지 않은 것 포함)의 행과 객체를 지운다. 서명 PUT 이 만료되기 전(올리기 시작 뒤 5분)의 것은 다음 청소로 미룬다.

## 환경 변수

키 목록은 `.env.example`. `DJANGO_DEBUG` 는 `1` 일 때만 켜진다.

`BACKUP_STATUS_FILE`·`BACKUP_DESTINATION` 이 비어 있으면 `kit_check --deploy` 가 실패한다. `SECURE_HSTS_SECONDS` 는 비우면 0 이고 경고가 난다.

`STORAGE_BACKEND=local` 이면 `STORAGE_LOCAL_ROOT` 를 web·worker 가 함께 쓰는 영구 볼륨에 둔다. `s3` 면 `S3_*`.

`local` 저장소의 서명 업로드 주소(`upload_screenshot` 의 PUT 주소)는 `MCP_RESOURCE_URL` 이 https 면 그 origin 의 절대 주소이고, 아니면 상대 주소다.

## 사람 접근

- 로그인은 `OIDC_ISSUER` 의 OIDC(authorization code, 스코프 `openid`) 하나다. 인증 서버에 기밀 클라이언트를 만들고 콜백 주소 `https://vault.example.com/kit/auth/social/sandcorp/callback/` 를 등록한 뒤 `OIDC_CLIENT_ID`·`OIDC_CLIENT_SECRET`·`OIDC_REDIRECT_URI` 를 채운다. 경로의 `sandcorp` 는 `DESIGN_VAULT_LOGIN_PROVIDER` 값이다. 토큰 끝점 인증은 `client_secret_post`, PKCE `S256`. ID 토큰 서명 방식은 `OIDC_ID_TOKEN_ALG`(`EdDSA`·`RS256`, 비우면 `EdDSA`)이고, 발급자 발견 문서의 `id_token_signing_alg_values_supported` 에서 고른다. 인증 서버가 사설 주소면 그 출처를 `OUTBOUND_ALLOW` 에 넣는다.
- `DESIGN_VAULT_ALLOWED_SUBS` 에 있는 `sub` 만 들어온다. 비어 있으면 아무도 못 들어간다. 목록 밖 계정은 로그인 때 거부되고(세션·계정이 생기지 않음), 목록에서 뺀 계정의 남은 세션은 403 이다.
- 계정은 허용된 `sub` 의 첫 로그인 때 비밀번호 없이 만들어진다.
- 계정은 제공자 이름(`DESIGN_VAULT_LOGIN_PROVIDER`)·`sub` 로 연결되고 발급자(`OIDC_ISSUER`)를 함께 기억한다. 옛 계정의 남은 세션은 둘 중 무엇을 바꿔도 403 이다.
  - 제공자 이름을 바꾸면 다음 로그인 때 **새 계정**이 생기고 옛 계정은 고아로 남는다(옮기거나 합치지 않는다). 콜백 주소도 새 이름으로 바뀐다.
  - 발급자만 바꾸면 새 발급자의 `sub` 가 옛것과 같을 때는 로그인이 거부되고(`issuer_changed`), 다를 때는 새 계정이 생겨 옛 계정이 고아로 남는다.
  - 바꾸기 전 확인: 새 발급자가 줄 `sub` 를 `DESIGN_VAULT_ALLOWED_SUBS` 에 넣었는지, 옛 계정 이름이 남은 기록(요청자·감사)을 그대로 두어도 되는지, 디자인 봇을 새 발급자로 다시 등록할지.

## 디자인 봇

봇은 `OIDC_ISSUER` 의 client_credentials 토큰(`aud` = `MCP_RESOURCE_URL`, 스코프 `design:read design:write`)으로 `/mcp` 를 부른다.

처리할 것은 `list_requests(status="claimable")` 로 훑는다(대기 + claim 이 만료된 진행). `queued` 만 보면 처리 중에 멈춘 요청을 다시 집지 못한다.

제출 본문 상한: 원문 파일 `content` 합 + `example_html` 은 UTF-8 JSON 문자열로 819200 바이트까지(파일 하나는 200KB). 봇은 JSON 을 UTF-8 그대로 보낸다 — 한글을 `\uXXXX` 로 바꿔 보내면 `/mcp` 본문 상한 1MB 를 넘을 수 있다.

`source.value` 는 요청한 원천과 같아야 하고 `source.pages` 는 같은 도메인(GitHub 는 같은 저장소)만 받는다.

### 등록·끄기

`/mcp` 의 기계 토큰은 등록한 클라이언트의 것만 받는다(사람 토큰은 아래 「사람 토큰」). `<iss>` 는 `OIDC_ISSUER` 값 그대로, `<client_id>` 는 토큰의 `client_id` 클레임에서 **접두어 없는** 값이다. 토큰의 `sub` 는 `client:<client_id>` 또는 `<client_id>` 여야 한다. `OIDC_ISSUER`·`OIDC_JWKS_URI` 가 설정돼 있어야 등록된다.

`client:` 를 붙여 등록한 행은 맞지 않아 401(`invalid_token`, 보안 기록 사유 `unknown_client`)이 난다. 그 행은 끄고 접두어 없이 다시 등록한다.

토큰 헤더 `typ` 은 `at+jwt` 또는 `JWT`. 기계 토큰의 테넌트는 `X-Tenant` 헤더로 고르는 것이 키트 규약이지만, 이 앱은 단일 테넌트라 헤더 없이도 기본 테넌트로 처리한다.

```sh
# 디자인 봇: design:read design:write
python manage.py kit_clients federated add <iss> <client_id> design_bot --name <표시 이름>
# 읽기 클라이언트: design:read
python manage.py kit_clients federated add <iss> <client_id> design_reader --name <표시 이름>

# 끄기 — 다음 요청부터 401. 다시 켜기는 enable
python manage.py kit_clients federated disable <iss> <client_id>
# 역할만 빼기
python manage.py kit_clients federated remove-role <iss> <client_id> <역할>
python manage.py kit_clients federated list
```

쓸 수 있는 스코프는 토큰의 스코프(`design:read`·`design:write`)와 배정한 역할이 함께 허락한 것이다.

### 사람 토큰

`/mcp` 는 `OIDC_ISSUER` 의 사람 토큰(`aud` = `MCP_RESOURCE_URL`)도 받는다. `sub` 가 `DESIGN_VAULT_ALLOWED_SUBS`(화면 로그인과 같은 목록)에 있고, `acct` 클레임이 없고, `design:read`·`design:write` 중 하나는 가져야 한다. 요청마다 본다.

- 목록 밖 `sub`·회원 토큰(`acct`)·design 스코프 없는 토큰은 403 이고 계정이 생기지 않는다. 없거나 틀리거나 `aud` 가 다른 토큰은 401 이다. 목록이 비면 사람 토큰은 하나도 받지 않는다.
- 읽기·쓰기는 토큰 스코프(`design:read`·`design:write`)가 가른다. 첫 호출 때 계정·멤버십·`design_human` 역할이 만들어진다.
- 목록에서 빼면 다음 호출부터 403 이다. 감사의 행위자는 토큰의 `sub` 다.
- 사람 토큰 거부는 보안 감사 `auth.federated.refused`(`meta.reason` = `not_allowed`)로 남는다.
- 목록 밖·회원 토큰·design 스코프 없음은 감사에서 가를 수 없다(키트 훅이 참·거짓만 받는다).

## 배포

main → `release`(검사 ∥ 이미지) → `production` → 배포.

PR 검사는 초안이면 lint·타입·바뀐 부분의 시험만(`scripts/ci/changed.sh`), 초안을 풀면 전체를 돌린다. PR 에서 `lint`·`test` 중 하나가 실패하면 실행을 취소한다. 실패한 시험 잡은 junit·브라우저 추적을 `test-failure` artifact 로 7일 남긴다. `exp/` 갈래의 PR 은 검사에서 실패시킨다. `release` 의 검사는 병합 커밋의 트리가 PR 검사를 통과한 트리와 같으면 건너뛴다(통과 증거 artifact, `scripts/ci/tested.sh` — 판정이 안 되면 돌린다). 캐시(uv·mypy·템플릿 DB)는 `release` 의 `cache` 잡만 저장한다.

`main` 에 병합되면 Actions `release` 가 검사를 돌리고 이미지를 ghcr 에 올린 뒤(이미지 입력이 앞 판과 같으면 다시 굽지 않고 태그만 단다 — 베이스 이미지는 digest 를 올리는 병합에서만 바뀐다), 둘 다 통과하면 그 커밋을 `production` 브랜치로 fast-forward push 한다(`scripts/ci/promote.sh`, 브랜치가 없으면 만든다). 갈라졌으면 실패하고, `production` 이 이미 더 새 커밋이면 건너뛴다.

배포 잡은 `production` push 로만 돌게 설정한다(브랜치 지정 `*/production`). `Jenkinsfile` 은 공용 라이브러리의 `sandcorpDeploy` 를 부른다. 라이브러리가 그 커밋 SHA 태그의 이미지를 확인한 뒤 `deploy/deploy.sh` 를 돌리고, 결과를 배포 커밋의 상태 `sandcorp/deploy` 로 남긴다. 실패하면 병합된 PR 에 로그 끝부분이 댓글로 달린다.

`deploy/deploy.sh` 순서: 이미지 pull → `python manage.py migrate --noinput` → `python manage.py kit_check --deploy` → `web`·`worker` 교체. 자동 롤백은 없다.

되돌리기는 `main` 에 revert PR, 급하면 `ROLLBACK_SHA` 에 이전 커밋 SHA 40자를 넣는다. 이미 배포에 성공한 커밋을 다시 올리려면 잡을 직접 실행한다.

Jenkins 설정의 `DEPLOY_AGENT`(전역 또는 폴더 환경 변수)·`DEPLOY_DIR` 를 읽는다. `DEPLOY_DIR` 에는 `web`·`worker` 서비스(이미지 `${APP_IMAGE}`)가 있는 compose 파일과 환경 파일을 둔다.

### 베이스 이미지

`Dockerfile`·`compose.yaml`·`scripts/ci/db.sh` 의 바깥 이미지는 `이름:태그@sha256:…` 로 고정한다. 보안 갱신이 필요하거나 한 달에 한 번, `docker buildx imagetools inspect <이름:태그>` 의 목록 digest(amd64·arm64 포함)로 올리는 PR 을 낸다. postgres 는 `compose.yaml` 과 `db.sh` 를 함께 올린다. `release.yml` 의 buildkit 이미지와, SHA 로 고정한 Actions(`uses: …@<sha> # 판`)도 같은 주기로 올린다.
