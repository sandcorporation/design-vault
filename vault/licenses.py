"""원문 파일을 내려줘도 되는 라이선스. 화면의 내려받기 칸과 응답이 같은 함수를 쓴다."""

# 재배포를 허락하는 SPDX 식별자만 적는다. 여기 없으면(비었거나 모르면) 내려주지 않는다.
_REDISTRIBUTABLE = frozenset(
    name.lower()
    for name in (
        "0BSD",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "BSL-1.0",
        "CC-BY-4.0",
        "CC-BY-SA-4.0",
        "CC0-1.0",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "ISC",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "MIT",
        "MIT-0",
        "MPL-2.0",
        "OFL-1.1",
        "Unlicense",
        "Zlib",
    )
)


def redistributable(license_name: object) -> bool:
    return isinstance(license_name, str) and license_name.strip().lower() in _REDISTRIBUTABLE
