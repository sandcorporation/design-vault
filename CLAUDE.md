# design-vault

디자인 저장소. Django + PostgreSQL + `sandcorp-kit`(`core`·`auth`·`mcp`·`audit`·`storage`·`jobs`).

## 명령

- `make check` — lint·typecheck·시험 전체라 CI용이다(PR 검사와 같은 묶음). 로컬은 아래 파일 지정. `make db` 로 로컬 PostgreSQL 을 띄우고 `make down` 으로 내린다.
- `uv run pytest -q tests/<파일>` — 바꾼 부분만(DB 가 떠 있어야 한다: `DB_PORT=45432 DB_PASSWORD=local-only`).

## 시험

- 시험 하나의 본문 CPU 한도 `TEST_CPU_LIMIT`(기본 1.0초, CI 1.5). 넘으면 한도를 올리지 않고 원인을 줄인다.
- 고정 대기 금지 — 시각은 `FixedClock`, 바깥은 가짜 네트워크.
- `tests/test_browser.py` 는 설치된 Chrome 을 쓴다(`channel="chrome"`, 브라우저를 내려받지 않는다).
- PR 검사 작업은 `timeout-minutes: 10`(멈춘 잡만 끊는 안전선). matrix·샤드·xdist 로 맞추지 않는다.
- 새 시험은 test-speed-budget 스킬 「시험 짜는 법」을 따른다: 단위는 DB·네트워크·sleep 없이, DB 는 꼭 필요한 시험만, 공용 데이터는 한 번만 만든다, e2e 는 핵심 흐름만.

## 규칙

- 공개 저장소다. 실제 도메인·호스트·IP·내부 이름·비밀값을 넣지 않는다. 예시는 `example.com`·`example.test`.
- 키트에 있는 것을 앱에서 다시 짜지 않는다. 버그·빈 곳은 키트 저장소에 이슈를 낸다.
- 보안 규칙(접근·입력 검사·claim fencing·업로드 검사)은 각각 한 함수에 두고 모든 입구가 그 함수를 거친다.
- 화면에 자기 설명 문구를 넣지 않는다. 제목·라벨·값, 빈 상태·오류만.

## git

- 이슈·명세·브랜치·커밋·PR 규칙은 project-bootstrap references/6-git-conventions.md 를 따른다
- 예외: staging 을 쓰지 않는다. PR 은 `main` 에 병합하고, Actions `release` 가 `production` 브랜치를 fast-forward 한다(main → release → production).
